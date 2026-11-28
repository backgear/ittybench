#include <stdint.h>
#include <string.h>
extern uint32_t _sidata, _sdata, _edata, _sbss, _ebss, _estack;
int main(void);
static int semihost(int op, void *arg) {
    register int r0 __asm__("r0") = op; register void *r1 __asm__("r1") = arg;
    __asm__ volatile("bkpt 0xab" : "+r"(r0) : "r"(r1) : "memory");
    return r0;
}
void semi_puts(const char *s) { semihost(0x04, (void *)s); }
__attribute__((noreturn)) void semi_exit(int code) { uint32_t a[2] = {0x20026, (uint32_t)code}; semihost(0x20, a); for (;;); }
void Reset_Handler(void) {
#if defined(__ARM_FP) && __ARM_FP
    /* Enable CP10/CP11 before calling any hard-float code (including main). */
    *(volatile uint32_t *)0xe000ed88 |= 0xfu << 20;
    __asm__ volatile("dsb\nisb" ::: "memory");
#endif
    memcpy(&_sdata, &_sidata, (char *)&_edata - (char *)&_sdata);
    memset(&_sbss, 0, (char *)&_ebss - (char *)&_sbss);
    semi_exit(main());
}
void Default_Handler(void) { semi_puts("FAULT\n"); semi_exit(99); }
__attribute__((section(".vectors"), used))
const void *vectors[16] = { &_estack, Reset_Handler, Default_Handler, Default_Handler,
    Default_Handler, Default_Handler, Default_Handler };
/* newlib stubs */
void *_sbrk(int n) { extern char end; static char *h = &end; char *p = h; h += n; return p; }
void _exit(int c) { semi_exit(c); }
