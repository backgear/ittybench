/* Count one function's instructions.
 *   . harness/env.sh
 *   qb_link /tmp/ex.elf harness/example.c
 *   harness/run.sh /tmp/ex.elf /tmp/ex   */
#include <math.h>
void semi_puts(const char *);
__attribute__((noinline)) void mark_begin(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((noinline)) void mark_end(void)   { __asm__ volatile("" ::: "memory"); }
volatile double sink;
static const double in[4] = {2, 1e-3, 12345.678, 1e9};
int main(void) {
    semi_puts("sqrt 4\n");               /* region name, number of regions */
    for (int i = 0; i < 4; i++) { mark_begin(); sink = sqrt(in[i]); mark_end(); }
    return 0;
}
