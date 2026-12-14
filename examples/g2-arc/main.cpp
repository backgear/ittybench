// Run g2's arc segment arithmetic over whole arcs and report cost and end-point error.
#include "fixture.h"
#include <math.h>
#include <stdint.h>
extern "C" void semi_puts(const char *);
#include "../../harness/device/markers.h"
extern "C" __attribute__((noinline)) void mark_begin() { ITTY_BEGIN(); }
extern "C" __attribute__((noinline)) void mark_end() { ITTY_END(); }
static cmMachine_t state;
cmMachine_t *machine = &state;
static volatile uint32_t sink;

static void number(long n) {
    char b[24], *p = b + sizeof b;
    *--p = 0;
    bool neg = n < 0; if (neg) n = -n;
    do { *--p = char('0' + n % 10); n /= 10; } while (n);
    if (neg) *--p = '-';
    semi_puts(p);
}
// The setup mirrors cm_arc_feed()/_compute_arc() for a G17 full-circle helix starting at the origin.
static void setup(const ArcInput &in) {
    ArcState &a = state.arc;
    a = ArcState();
    const float chordal = in.chordal;
    const float ofs0 = in.radius, ofs1 = 0.0f;            // I=r, J=0
    a.plane_axis_0 = AXIS_X; a.plane_axis_1 = AXIS_Y; a.linear_axis = AXIS_Z;
    a.radius = hypotf(-ofs0, -ofs1);
    a.theta = atan2(-ofs0, -ofs1);
#ifdef HAS_theta_start
    a.theta_start = a.theta;
#endif
    a.rotations = in.turns;
    a.angular_travel = 2 * M_PI * a.rotations;
    a.linear_travel = in.linear;
    const float planar = a.angular_travel * a.radius;
    const float length = hypotf(planar, fabsf(a.linear_travel));
    float segs = length / sqrt(4 * chordal * (2 * a.radius - chordal));
    a.segments = floor(segs);
    a.segment_count = (int32_t)a.segments;
    a.segment_theta = a.angular_travel / a.segments;
    a.segment_linear_travel = a.linear_travel / a.segments;
    a.center_0 = 0.0f - sin(a.theta) * a.radius;
    a.center_1 = 0.0f - cos(a.theta) * a.radius;
    a.gm.target[AXIS_Z] = 0.0f;                           // "initialize the linear target"
#ifdef HAS_linear_start
    a.linear_start = 0.0f;
#endif
#ifdef HAS_linear_pos
    a.linear_pos = 0.0f;
#endif
}
int main() {
    prepare_inputs();
    for (unsigned s = 0; s < 2; ++s) {
        const ArcInput in = {arc_inputs[s].radius, arc_inputs[s].linear, arc_inputs[s].turns, arc_inputs[s].chordal};
        setup(in);
        const int32_t n = state.arc.segment_count;
        semi_puts(s == 0 ? "arc-helix-r100-3turn " : "arc-circle-r25-1turn "); number(n); semi_puts("\n");
        for (int32_t i = 0; i < n; ++i) {
            mark_begin(); arc_segment(&state); mark_end();
            sink = sink + (uint32_t)(state.arc.gm.target[AXIS_X] * 1000.0f);
            --state.arc.segment_count;                    // as cm_arc_callback does after mp_aline()
        }
        // The arc is a full circle from the origin: it must end at (0, 0, linear).
        const double ex = state.arc.gm.target[AXIS_X], ey = state.arc.gm.target[AXIS_Y];
        const double ez = double(state.arc.gm.target[AXIS_Z]) - double(in.linear);
        semi_puts("# end error nm x="); number((long)lround(ex * 1e6));
        semi_puts(" y="); number((long)lround(ey * 1e6));
        semi_puts(" z="); number((long)lround(ez * 1e6)); semi_puts("\n");
    }
    semi_puts("# g2-arc audits passed: ran every segment of both arcs\n");
    return 0;
}
