// Run g2core's motion planner over two paths and count what it executes.
//
// The planner (planner, plan_line, plan_zoid, plan_exec, util) is compiled from a live g2 checkout;
// this file plays the layers above and below it. Above: the canonical machine's axis settings and
// mp_aline() calls, as the G-code layer would make them. Below: st_prep_line(), which receives each
// segment and only accumulates its time and steps; real firmware does DDA setup here.
//
// Groups, one region each, all in one ELF (run.sh builds HEAD and HEAD + guard.patch):
//   square-edge, square-fixed           20 mm square, four corners (bug 1, the junction cache)
//   serpentine-edge, serpentine-fixed   straights + tessellated half-circles into a stop (bug 2)
// "edge" fills max_junction_accel the way HEAD's canonical_machine.cpp does (jerk included, so the
// corner formula sees J²); "fixed" leaves jerk out. canonical_machine.cpp is not compiled, so the
// fix is just this cached value.
//
// A region spans the whole path: queueing (mp_aline, back-planning), forward planning and segment
// execution, as interleaved by a streaming host. Audits run after each region: the planned time must
// match the value the QEMU demo and the host simulator report for the same settings.
#include "hal.h"
#include "profile.h"   // generated from the g2 settings file by profile.py

extern "C" void semi_puts(const char *);
extern "C" __attribute__((noreturn)) void semi_exit(int);
extern "C" __attribute__((noinline)) void mark_begin() { __asm__ volatile("" ::: "memory"); }
extern "C" __attribute__((noinline)) void mark_end() { __asm__ volatile("" ::: "memory"); }

static const float SPM = 200 * PROFILE_MICROSTEPS / PROFILE_TRAVEL;   // steps per mm

uint32_t Motate::host_ms = 0;
stat_t status_code;
HostPrep st_pre{};
cmMachine_t machine{};
cmMachine_t *cm = &machine;

// ---- output without printf: integers only ----
static void put(const char *s) { semi_puts(s); }
static void put_int(long long v) {
    char b[24], *p = b + sizeof b;
    *--p = 0;
    bool neg = v < 0;
    unsigned long long u = neg ? -v : v;
    do { *--p = char('0' + u % 10); u /= 10; } while (u);
    if (neg) *--p = '-';
    semi_puts(p);
}

// ---- kinematics: Cartesian, X and Y ----
template<> void KinematicsBase<AXES,MOTORS>::configure(const float*, const int8_t*) {}
template<> void KinematicsBase<AXES,MOTORS>::forward_kinematics(const float*, float*) {}
template<> void KinematicsBase<AXES,MOTORS>::get_position(float*) {}
template<> void KinematicsBase<AXES,MOTORS>::sync_encoders(const float*, const float*) {}
struct Cartesian : KinematicsBase<AXES,MOTORS> {
    void inverse_kinematics(const GCodeState_t&, const float *t, const float*, float, float, float, float *s) override {
        for (int m = 0; m < MOTORS; ++m) s[m] = t[m] * SPM; }
} cartesian;
KinematicsBase<AXES,MOTORS> *kn = &cartesian;

// ---- stepper side and the rest of the firmware ----
static float commanded[MOTORS]{};   // the fake encoders; g2 keeps these as float too
static double planned_min = 0;
static long segments = 0;
stat_t cm_panic(stat_t s, const char *msg) { put("# panic "); put_int(s); put(": "); put(msg); put("\n"); semi_exit(1); }
cmMachineState cm_get_machine_state() { return cm->machine_state; }
void cm_set_motion_state(cmMotionState s) { cm->motion_state = s; }
void cm_cycle_end(bool) { cm->machine_state = MACHINE_READY; }
void sr_request_status_report(int) {}
void qr_request_queue_report(int) {}
void rpt_exception(stat_t s, const char *msg) { cm_panic(s, msg); }
void st_request_forward_plan() {}
bool st_runtime_isbusy() { return false; }
void stepper_reset() { cm_panic(STAT_INTERNAL_ERROR, "stepper reset"); }
void st_prep_null() {}
void st_prep_command(mpBuf_t*) { cm_panic(STAT_INTERNAL_ERROR, "commands unsupported"); }
void st_prep_dwell(float) { cm_panic(STAT_INTERNAL_ERROR, "dwells unsupported"); }
void xio_writeline(const char *s) { put("# "); put(s); }
float en_read_encoder(uint8_t m) { return commanded[m]; }
void en_set_encoder_steps(uint8_t m, float s) { commanded[m] = s; }
stat_t st_prep_line(float, float, float *steps, float*, float minutes) {
    planned_min += minutes;
    ++segments;
    for (int m = 0; m < MOTORS; ++m) commanded[m] += steps[m];
    return STAT_OK;
}
stat_t st_prep_line(const float*, const float*, float*, float*, float) {
    return cm_panic(STAT_INTERNAL_ERROR, "per-motor velocity");
}

// ---- workload ----
static GCodeState_t gm;
static long blocks = 0;

static void service() { mp_planner_callback(); mp_forward_plan(); mp_exec_move(); }

static void go(float x, float y) {
    // Stream like a host: when the queue is nearly full, let the planner run and execute.
    if (mp_get_planner_buffers(mp) < 4) {
        Motate::host_ms = 1000;                 // expire the planner's collection timer, as time passing would
        while (mp_get_planner_buffers(mp) < 4) service();
    }
    gm.target[0] = x; gm.target[1] = y;
    if (mp_aline(&gm) != STAT_OK) cm_panic(STAT_INTERNAL_ERROR, "queue line");
    ++blocks;
}

static void drain() {
    Motate::host_ms = 1000;
    for (long guard = 0; guard < 10000000; ++guard) {
        service();
        if (mp->q.buffers_available == mp->q.queue_size) return;
    }
    cm_panic(STAT_INTERNAL_ERROR, "planner did not drain");
}

#include "../../workloads/motion_paths.h"
static void square() {
    motion_paths::square(go);
    drain();
}

// Straight runs joined by half-circles of short chords (no corners), stepping down in Y, then a short
// straight into the stop: the case where the PERFECT_DECELERATION hint misleads forward planning.
static void serpentine() {
    motion_paths::serpentine(go);
    drain();
}

static void setup(float jt, bool jerk_in_cache) {
    machine = cmMachine_t{};
    mp = &mp1; mr = &mr1;
    planner_init(mp, mr, mp1_queue, PLANNER_QUEUE_SIZE);
    cm->cycle_type = CYCLE_MACHINING;
    cm->machine_state = MACHINE_CYCLE;
    cm->junction_integration_time = jt;
    for (int a = 0; a < AXES; ++a) {
        cm->a[a].velocity_max = cm->a[a].feedrate_max = PROFILE_VMAX;
        cm->a[a].jerk_max = PROFILE_XJM;
        cm->a[a].jerk_high = 2 * PROFILE_XJM;
        // canonical_machine.cpp::_cm_recalc_junction_accel(), HEAD (edge) or with the junction fix.
        const double T = jt / 1000.0;
        cm->a[a].max_junction_accel = sqrt(3.0) / 10 * T * T * JERK_MULTIPLIER;
        if (jerk_in_cache) cm->a[a].max_junction_accel *= cm->a[a].jerk_max;
        if (a < 3) cm->rotation_matrix[a][a] = 1;
    }
    for (auto &c : commanded) c = 0;
    planned_min = 0; segments = 0; blocks = 0;
    gm = GCodeState_t{};
    gm.feed_rate = PROFILE_FEED; gm.feed_rate_mode = UNITS_PER_MINUTE_MODE;
    gm.motion_mode = MOTION_MODE_STRAIGHT_FEED; gm.path_control = PATH_CONTINUOUS;
    gm.motion_profile = PROFILE_NORMAL;
    cm->gmx.mfo_enable = false;
    cm->gmx.mfo_factor = 1;
    Motate::host_ms = 0;
}

struct Case { const char *name; void (*path)(); float jt; bool jerk_in_cache; long expect_ms; };
// Expected planned times (ms) for Othermill at F800: bug1/ and bug2/ of the QEMU demo, and sim/.
static const Case cases[] = {
    {"square-edge", square, PROFILE_JT, true, 6352},
    {"square-fixed", square, PROFILE_JT, false, 6729},
    {"serpentine-edge", serpentine, 2.5f, true, GUARDED ? 5214 : 5348},
    {"serpentine-fixed", serpentine, 2.5f, false, GUARDED ? 5214 : 5348},
};

extern "C" void (*__init_array_start[])(), (*__init_array_end[])();

int main() {
    for (auto f = __init_array_start; f != __init_array_end; ++f) (*f)();
    int failed = 0;
    for (const Case &c : cases) {
        setup(c.jt, c.jerk_in_cache);
        put(c.name); put(" 1\n");
        mark_begin();
        c.path();
        mark_end();
        const long ms = (long)(planned_min * 60000 + 0.5);
        const double dx = commanded[0] / SPM, dy = commanded[1] / SPM;   // must return to the path's end
        put("# "); put(c.name); put(": blocks "); put_int(blocks); put(", segments "); put_int(segments);
        put(", planned_ms "); put_int(ms); put(", expected_ms "); put_int(c.expect_ms);
        put(", end_um "); put_int((long long)(dx * 1000)); put(","); put_int((long long)(dy * 1000)); put("\n");
        if (ms < c.expect_ms - 2 || ms > c.expect_ms + 2) { put("# AUDIT FAILED: planned time\n"); failed = 1; }
    }
    if (!failed) put("# g2-planner audits passed\n");
    return failed;
}
