/* Optional cycle-model self-check, never linked into servo firmware.
 * QEMU: compile with -DQB_SELF_CHECK_QEMU and the shared startup/linker script.
 * Hardware: call QbSelfCheck() from a disposable Cortex-M3 harness with the
 * normal board clock/prefetch setup; inspect qbSelfCheck with a debugger.
 * Disconnect the motor drive. This code enables DWT, not any motor peripheral.
 */
#include <stdint.h>
#define QB_N 32U
static volatile uint32_t numerator = 0xfedcba98U, divisor = 31U, sink;
__attribute__((noinline, aligned(64))) static void Divide(void) {
    sink = numerator / divisor;
}
__attribute__((noinline, aligned(64))) static void Lines(void) {
    /* Sequential fetches plus branch refills across 64-bit flash lines. */
    __asm__ volatile(".rept 24\n nop\n .endr" ::: "memory");
    if (numerator & 1U) sink++;
    else sink ^= numerator;
}
#ifdef QB_SELF_CHECK_QEMU
void semi_puts(const char *);
__attribute__((noinline)) void mark_begin(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((noinline)) void mark_end(void) { __asm__ volatile("" ::: "memory"); }
int main(void) {
    semi_puts("udiv 32\n");
    for (unsigned i = 0; i < QB_N; ++i) {
        numerator = 0xfedcba98U >> (i % 31U);
        divisor = 1U + i;
        mark_begin(); Divide(); mark_end();
    }
    semi_puts("flash_lines 32\n");
    for (unsigned i = 0; i < QB_N; ++i) {
        numerator = i;
        mark_begin(); Lines(); mark_end();
    }
    return 0;
}
#else
#define REG32(addr) (*(volatile uint32_t *)(addr))
volatile struct { uint32_t divide[QB_N], lines[QB_N]; } qbSelfCheck;
void QbSelfCheck(void) {
    REG32(0xE000EDFCU) |= 1U << 24; /* DEMCR.TRCENA */
    REG32(0xE0001000U) |= 1U;       /* DWT_CTRL.CYCCNTENA */
    for (unsigned i = 0; i < QB_N; ++i) {
        numerator = 0xfedcba98U >> (i % 31U);
        divisor = 1U + i;
        uint32_t start = REG32(0xE0001004U);
        Divide();
        qbSelfCheck.divide[i] = REG32(0xE0001004U) - start;
        numerator = i;
        start = REG32(0xE0001004U);
        Lines();
        qbSelfCheck.lines[i] = REG32(0xE0001004U) - start;
    }
}
#endif
