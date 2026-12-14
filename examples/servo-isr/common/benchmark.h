/* Same inputs and untimed audits for both examples. Only planning is timed. */
#include "MotionBenchCases.h"
#include <string.h>
void semi_puts(const char *);
#include "../../../harness/device/markers.h"
__attribute__((noinline)) void mark_begin(void) { ITTY_BEGIN(); }
__attribute__((noinline)) void mark_end(void) { ITTY_END(); }
static Motion motion;
static void PutUnsigned(uint32_t value) {
    char text[11];
    unsigned i = sizeof(text)-1;
    text[i] = 0;
    do { text[--i] = '0'+value%10; value /= 10; } while (value);
    semi_puts(&text[i]);
}
int main(void) {
    const MotionBenchCase *c = NULL;
    for (unsigned i = 0; i < MOTION_BENCH_CASE_COUNT; ++i)
        if (!strcmp(motionBenchCases[i].name, "random-short-retarget")) c = &motionBenchCases[i];
    if (!c) return 3;
    semi_puts("random-short-retarget-" ITTY_VARIANT " ");
    PutUnsigned(MOTION_BENCH_SAMPLES);
    semi_puts("\n");
    uint32_t digest = 2166136261U;
    for (unsigned n = 0; n < MOTION_BENCH_SAMPLES; ++n) {
        MotionBenchInit(&motion, c, n);
        mark_begin();
        int ok = MotionPrepare(&motion);
        mark_end();
        if (!ok || MotionBenchAudit(&motion, &digest)) return 2;
    }
    semi_puts("# digest "); PutUnsigned(digest); semi_puts("\n");
    return 0;
}
