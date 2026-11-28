/* Exercise FPU instructions and flash literals in both collection backends. */
extern void semi_puts(const char *);
static volatile float a = 3.25f, b = 1.125f, result;
__attribute__((noinline)) void mark_begin(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((noinline)) void mark_end(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((noinline)) static void compute(void) {
    float x = a, y = b;
    result = (x * y + x) / y;
}
int main(void) {
    semi_puts("fp 32\n");
    for (int i = 0; i < 32; ++i) {
        mark_begin();
        compute();
        mark_end();
    }
    return result > 6.0f && result < 6.2f ? 0 : 1;
}
