/* Compare matching flash/SRAM kernels, including an explicit zero-work case. */
#include <stdint.h>
#include "../../harness/device/markers.h"
extern void semi_puts(const char *);
extern void semi_exit(int) __attribute__((noreturn));
#define CHECK(test) do { if (!(test)) { \
    semi_puts("# FAIL: " #test "\n"); semi_exit(1); \
} } while (0)

typedef uint32_t (*kernel_t)(uint32_t, uint32_t, uint32_t);
#define DECLARE(place) \
    extern uint32_t place##_divide(uint32_t, uint32_t, uint32_t); \
    extern uint32_t place##_alu16(uint32_t, uint32_t, uint32_t); \
    extern uint32_t place##_alu32(uint32_t, uint32_t, uint32_t); \
    extern uint32_t place##_branch(uint32_t, uint32_t, uint32_t); \
    extern uint32_t place##_literal(uint32_t, uint32_t, uint32_t)
DECLARE(place_flash);
DECLARE(place_ram);
static kernel_t volatile kernels[] = {
    place_flash_divide, place_ram_divide,
    place_flash_alu16, place_ram_alu16,
    place_flash_alu32, place_ram_alu32,
    place_flash_branch, place_ram_branch,
    place_flash_literal, place_ram_literal
};
static const char *groups[] = {
    "flash-divide 12\n", "sram-divide 12\n",
    "flash-alu16 12\n", "sram-alu16 12\n",
    "flash-alu32 12\n", "sram-alu32 12\n",
    "flash-branch 12\n", "sram-branch 12\n",
    "flash-literal 12\n", "sram-literal 12\n"
};
static volatile uint32_t numerators[] = {1, 255, 65535, 0xffffffffu};
static volatile uint32_t denominators[] = {1, 3, 7, 3};
static const uint32_t expected[] = {1, 85, 9362, 1431655765};
static volatile uint32_t repeat_counts[] = {0, 1, 4};
static volatile uint32_t result;
__attribute__((noinline)) void mark_begin(void) { ITTY_BEGIN(); }
__attribute__((noinline)) void mark_end(void) { ITTY_END(); }

int main(void) {
    for (unsigned k = 0; k < 10; ++k) {
        semi_puts(groups[k]);
        for (unsigned i = 0; i < 3; ++i) {
            for (unsigned pair = 0; pair < 4; ++pair) {
                uint32_t n = numerators[pair], d = denominators[pair];
                uint32_t repeats = repeat_counts[i];
                kernel_t fn = kernels[k];
                mark_begin();
                result = fn(n, d, repeats);
                mark_end();
                uint32_t answer = 0;
                if (repeats) {
                    if (k/2 == 0) answer = expected[pair];
                    else if (k/2 <= 2) answer = 32*repeats;
                    else if (k/2 == 3) answer = 16*repeats;
                    else answer = 0x13579bdf;
                }
                CHECK(result == answer); /* Outside the marked region. */
            }
        }
    }
    semi_puts("# placement audits passed\n");
    return 0;
}
