#include <stdint.h>
extern void semi_puts(const char *);
__attribute__((noinline)) void mark_begin(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((noinline)) void mark_end(void) { __asm__ volatile("" ::: "memory"); }
static volatile uint32_t a=7, b=11, scratch;
static volatile uint32_t *volatile pointer=&a;
static volatile uint32_t numerators[]={0,1,0xffffffffu,1000000,0x80000000u,1000000000};
static volatile uint32_t denominators[]={3,1,65535,3,0xffffffffu,100000000};
int main(void) {
    semi_puts("integer 6\n");
    for (unsigned i=0;i<6;++i) {
        uint32_t n=numerators[i], d=denominators[i], u,s;
        mark_begin();
        __asm__ volatile(
            "ldr r2, [%0]\n\t"
            "ldr r3, [%1]\n\t"
            "str r2, [%2]\n\t"
            "ldr r3, [%1]\n\t"
            "ldr r2, [%3]\n\t"
            "ldr r2, [r2]\n\t"
            :: "r"(&a),"r"(&b),"r"(&scratch),"r"(&pointer) : "r2","r3","memory");
        __asm__ volatile("udiv %0, %1, %2" : "=r"(u) : "r"(n),"r"(d));
        __asm__ volatile("sdiv %0, %1, %2" : "=r"(s) : "r"(n),"r"(d));
        __asm__ volatile(
            "mla r2, %0, %1, %0\n\t"
            "mls r2, %0, %1, r2\n\t"
            "umull r2, r3, %0, %1\n\t"
            :: "r"(n),"r"(d) : "r2","r3");
        mark_end();
        uint32_t expected_s = n==0x80000000u && d==0xffffffffu ? n : (uint32_t)((int32_t)n/(int32_t)d);
        if (u!=n/d || s!=expected_s || scratch!=7) return 1;
    }
    return 0;
}
