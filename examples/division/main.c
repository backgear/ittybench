/* Keep the operands runtime-dependent and the result observable. */
#include <stdint.h>
#include "../../harness/device/markers.h"

extern void semi_puts(const char *);
extern void semi_exit(int) __attribute__((noreturn));

#define CHECK(test) do { if (!(test)) { \
    semi_puts("# FAIL: " #test "\n"); semi_exit(1); \
} } while (0)

static volatile uint32_t numerators[] = {1, 255, 65535, 0xffffffffu};
static volatile uint32_t denominators[] = {1, 3, 7, 3};
static const uint32_t expected[] = {1, 85, 9362, 1431655765};
static volatile uint32_t result;
static volatile uint32_t repeat_counts[] = {0, 1, 4};
static const char *repeat_groups[] = {
    "division-repeat-0 4\n", "division-repeat-1 4\n", "division-repeat-4 4\n"
};

__attribute__((noinline)) void mark_begin(void) { ITTY_BEGIN(); }
__attribute__((noinline)) void mark_end(void) { ITTY_END(); }

/* A named, non-inlined function gives the debugger an entry to break on and
   keeps the call overhead visible when you monitor it. */
__attribute__((noinline)) uint32_t divide(uint32_t numerator, uint32_t denominator) {
    return numerator / denominator;
}

int main(void) {
    semi_puts("division 4\n");
    for (unsigned i = 0; i < 4; ++i) {
        uint32_t numerator = numerators[i];
        uint32_t denominator = denominators[i];
        mark_begin();
        result = divide(numerator, denominator);
        mark_end();
        CHECK(result == expected[i]); /* Check outside the marked region. */
    }
    for (unsigned i = 0; i < 3; ++i) {
        semi_puts(repeat_groups[i]);
        uint32_t repeats = repeat_counts[i];
        for (unsigned pair = 0; pair < 4; ++pair) {
            mark_begin();
            for (uint32_t j = 0; j < repeats; ++j) {
                /* Reload volatile operands so every iteration really divides. */
                result = divide(numerators[pair], denominators[pair]);
            }
            mark_end();
            CHECK(!repeats || result == expected[pair]); /* Outside the markers. */
        }
    }
    semi_puts("# division audits passed\n");
    return 0;
}
