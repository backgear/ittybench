#include "fixture.h"
#include <math.h>
#include <string.h>
extern "C" void semi_puts(const char *);
extern "C" __attribute__((noinline)) void mark_begin() { asm volatile("" ::: "memory"); }
extern "C" __attribute__((noinline)) void mark_end() { asm volatile("" ::: "memory"); }
static Runtime state;
Runtime *mr = &state;
static double max_error;
static unsigned checked;
static unsigned nonfinite;
static volatile uint32_t checksum;
static const char *names[] = {"accelerate", "decelerate", "constant", "small-delta"};

static void number(unsigned n) {
    char b[12], *p = b + sizeof b;
    *--p = 0;
    do { *--p = char('0' + n % 10); n /= 10; } while (n);
    semi_puts(p);
}
static void group(const char *phase, unsigned scenario, unsigned count) {
    semi_puts(phase); semi_puts("-"); semi_puts(names[scenario]);
    semi_puts(" "); number(count); semi_puts("\n");
}
static Input load(unsigned s, unsigned i) {
    // Volatile reads, outside markers; the kernel never sees the input table.
    return {inputs[s][i].v0, inputs[s][i].v1, inputs[s][i].segments};
}
static double reference(const Input &in, unsigned index) {
    const double t = double(index) / double(in.segments);
    const double blend = t*t*t * (10.0 + t * (-15.0 + 6.0*t));
    return double(in.v0) + (double(in.v1) - double(in.v0)) * blend;
}
static bool audit(const Input &in, unsigned index) {
    const float fields[] = {state.segment_velocity, state.target_velocity,
        state.forward_diff_1, state.forward_diff_2, state.forward_diff_3,
        state.forward_diff_4, state.forward_diff_5};
    for (float f : fields) {
        if (!isfinite(f)) { ++nonfinite; return false; }
        uint32_t bits;
        memcpy(&bits, &f, sizeof bits);
        checksum = (checksum << 1) ^ bits;
    }
    const double scale = fmax(1.0, fmax(fabs(double(in.v0)), fabs(double(in.v1))));
    const double e0 = fabs(double(state.segment_velocity) - reference(in, index)) / scale;
    const double e1 = fabs(double(state.target_velocity) - reference(in, index + 1)) / scale;
    const double error = fmax(e0, e1);
    if (error > max_error) max_error = error;
    ++checked;
    // Bound roundoff over 2..128 segments; report the observed error separately.
    return error <= 0.0002;
}
static void reset(const Input &in) {
    memset(&state, 0, sizeof state);
    state.segments = in.segments;
}
extern "C" int stress_main() {
    // Extra trajectories are unmeasured. Report failures rather than hiding them
    // behind the short benchmark's 200 ppm pass/fail result.
    const float endpoints[][2] = {
        {0.0f, 0.000001f}, {0.000001f, 0.0f},
        {1.0f, 1000000.0f}, {1000000.0f, 1.0f},
        {1000000.0f, 1000000.125f}, {1000000.125f, 1000000.0f},
        {0.000001f, 0.000002f}, {100.0f, 100.001f}
    };
    const unsigned counts[] = {128, 1024, 4096};
    for (unsigned k = 0; k < 8; ++k) {
        for (unsigned n : counts) {
            // Read through volatile objects so the separate kernel still cannot
            // specialize for these audit-only inputs.
            volatile Input supplied = {endpoints[k][0], endpoints[k][1], float(n)};
            const Input in = {supplied.v0, supplied.v1, supplied.segments};
            reset(in);
            max_error = 0;
            checked = 0;
            nonfinite = 0;
            unsigned failures = 0;
            bezier_init(in.v0, in.v1);
            if (!audit(in, 0)) ++failures;
            bezier_prime();
            for (unsigned j = 1; j + 1 < n; ++j) {
                bezier_step();
                if (!audit(in, j)) ++failures;
            }
            bezier_final();
            if (!audit(in, n - 1)) ++failures;
            semi_puts("# stress case="); number(k);
            semi_puts(" segments="); number(n);
            semi_puts(" checked="); number(checked);
            semi_puts(" max-error-ppb-ceiling="); number(unsigned(ceil(max_error * 1000000000.0)));
            semi_puts(" over-tolerance="); number(failures);
            semi_puts(" nonfinite="); number(nonfinite);
            semi_puts("\n");
        }
    }
    return 0;
}
int main() {
    prepare_inputs();
    for (unsigned s = 0; s < 4; ++s) {
        group("init", s, 16);
        for (unsigned i = 0; i < 16; ++i) {
            const Input in = load(s, i);
            reset(in);
            mark_begin(); bezier_init(in.v0, in.v1); mark_end();
            if (!audit(in, 0)) { semi_puts("# init audit FAILED\n"); return 1; }
        }
        unsigned count = 0;
        for (unsigned i = 0; i < 16; ++i) count += unsigned(inputs[s][i].segments) - 2;
        group("step", s, count);
        for (unsigned i = 0; i < 16; ++i) {
            const Input in = load(s, i);
            reset(in);
            bezier_init(in.v0, in.v1);
            // First segment executes at (0,h), then its differences advance.
            bezier_prime();
            for (unsigned j = 1; j + 1 < unsigned(in.segments); ++j) {
                mark_begin(); bezier_step(); mark_end();
                if (!audit(in, j)) { semi_puts("# step audit FAILED\n"); return 2; }
            }
            // The real last segment advances velocity but does not advance diffs.
            bezier_final();
            if (!audit(in, unsigned(in.segments) - 1)) {
                semi_puts("# endpoint audit FAILED\n"); return 3;
            }
        }
    }
    semi_puts("# Bezier audits passed: polynomial/finite/endpoints; checked=");
    number(checked);
    semi_puts(" max-normalized-error-ppb-ceiling=");
    number(unsigned(ceil(max_error * 1000000000.0)));
    semi_puts("\n");
    return 0;
}
