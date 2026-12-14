#include "fixture.h"
#include <string.h>
#include <new>
extern "C" void semi_puts(const char *);
#include "../../harness/device/markers.h"
extern "C" __attribute__((noinline)) void mark_begin() { ITTY_BEGIN(); }
extern "C" __attribute__((noinline)) void mark_end() { ITTY_END(); }
stRunSingleton_t st_run;
enEncoders_t en;
volatile uint32_t step_set[MOTORS], step_clear[MOTORS], timer_ack;
uint32_t loads;
Driver<0> motor_1;
Driver<1> motor_2;
Driver<2> motor_3;
Driver<3> motor_4;
Driver<4> motor_5;
Driver<5> motor_6;
Motor *Motors[MOTORS] = {&motor_1, &motor_2, &motor_3, &motor_4, &motor_5, &motor_6};
Timer dda_timer;
__attribute__((noinline)) void _load_move() { ++loads; }

static const char *groups[2][6] = {
    {"unrolled-idle 64\n", "unrolled-no-step 64\n", "unrolled-all-step 64\n",
     "unrolled-mixed 64\n", "unrolled-accelerating 64\n", "unrolled-segment-end 64\n"},
    {"loop-idle 64\n", "loop-no-step 64\n", "loop-all-step 64\n",
     "loop-mixed 64\n", "loop-accelerating 64\n", "loop-segment-end 64\n"}
};

static int trial(unsigned variant, unsigned scenario, unsigned sample) {
    memset(&st_run, 0, sizeof st_run);
    memset(&en, 0, sizeof en);
    loads = 0;
    st_run.dda_ticks_downcount = scenario == 0 ? 0 : scenario == 5 ? 1 : 100;
    const int64_t unit = DDA_SUBSTEPS / 1024;
    for (unsigned m = 0; m < MOTORS; ++m) {
        auto &r = st_run.mot[m];
        r.substep_accumulator = -unit * (64 + (sample * 17 + m * 31) % 128);
        r.substep_increment = unit * (scenario == 1 ? 0 : scenario == 2 ? 256 : 128);
        r.substep_increment_increment = scenario == 4 ? (m & 1 ? -unit : unit) : 0;
        en.en[m].step_sign = (sample + m) & 1 ? -1 : 1;
        en.en[m].steps_run = int(sample) - 32;
        step_set[m] = step_clear[m] = 0;
    }
    // Include the strict > 0 boundary, not just obviously positive/negative sums.
    if (scenario == 3 && sample % 8 == 0)
        st_run.mot[0].substep_accumulator = -st_run.mot[0].substep_increment;
    auto expected = st_run;
    auto expected_en = en;
    uint32_t expected_set[MOTORS] = {};
    if (expected.dda_ticks_downcount) {
        for (unsigned m = 0; m < MOTORS; ++m) {
            auto &r = expected.mot[m];
            const int64_t next = r.substep_accumulator + r.substep_increment;
            const bool step = next > 0;
            r.substep_accumulator = step ? next - DDA_SUBSTEPS : next;
            r.substep_increment += r.substep_increment_increment;
            if (step) {
                expected_set[m] = 1u << m;
                expected_en.en[m].steps_run += expected_en.en[m].step_sign;
            }
        }
        --expected.dda_ticks_downcount;
    }
    if (variant == 0) {
        mark_begin(); dda_unrolled(); mark_end();
    } else {
        mark_begin(); dda_loop(); mark_end();
    }
    if (memcmp(&expected, &st_run, sizeof expected) || memcmp(&expected_en, &en, sizeof en))
        return 1;
    if (loads != (scenario == 5 ? 1u : 0u)) return 2;
    for (unsigned m = 0; m < MOTORS; ++m)
        if (step_set[m] != expected_set[m] || step_clear[m] != (1u << m)) return 3;
    return 0;
}
int main() {
    // The minimal harness has no C++ init-array runner. Initialize vptrs explicitly.
    new (&motor_1) Driver<0>;
    new (&motor_2) Driver<1>;
    new (&motor_3) Driver<2>;
    new (&motor_4) Driver<3>;
    new (&motor_5) Driver<4>;
    new (&motor_6) Driver<5>;
    for (unsigned v = 0; v < 2; ++v)
        for (unsigned s = 0; s < 6; ++s) {
            semi_puts(groups[v][s]);
            for (unsigned n = 0; n < 64; ++n)
                if (trial(v, s, n)) { semi_puts("# DDA audit FAILED\n"); return 1; }
        }
    semi_puts("# DDA audits passed: 768 ticks, runtime/encoder/GPIO/loader\n");
    return 0;
}
