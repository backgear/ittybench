/* Exercise SRAM fetches without changing the benchmark's instruction stream. */
#include <stdint.h>
extern void semi_puts(const char *);
static volatile uint32_t value;
__attribute__((noinline)) void mark_begin(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((noinline)) void mark_end(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((section(".RamFunc"), noinline)) static void ram_loop(void) {
    for (unsigned n = 0; n < 16; ++n) value += n;
}
int main(void) {
    semi_puts("ram 2\n");
    for (unsigned n = 0; n < 2; ++n) {
        mark_begin();
        ram_loop();
        mark_end();
    }
    return 0;
}
