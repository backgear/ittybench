/* Compare freely running and debug-stepped execution of the same tiny kernels. */
#include <stdint.h>
extern void device_begin(void), device_end(void);
extern uint32_t check_flash_empty(void), check_flash_alu(void), check_flash_branch(void), check_flash_store(void);
extern uint32_t check_ram_empty(void), check_ram_alu(void), check_ram_branch(void), check_ram_store(void);
extern void semi_puts(const char *);
volatile uint32_t check_scratch;
volatile uint32_t check_values[8];
__attribute__((noinline)) void mark_begin(void) { device_begin(); }
__attribute__((noinline)) void mark_end(void) { device_end(); }
struct test { uint32_t (*run)(void); uint32_t expected; };
static const struct test tests[] = {
    {check_flash_empty, 0}, {check_flash_alu, 128},
    {check_flash_branch, 32}, {check_flash_store, 90},
    {check_ram_empty, 0}, {check_ram_alu, 128},
    {check_ram_branch, 32}, {check_ram_store, 90}
};
int benchmark_main(void) {
    for (unsigned i = 0; i < sizeof tests / sizeof tests[0]; ++i) {
        mark_begin();
        check_values[i] = tests[i].run();
        mark_end();
        if (check_values[i] != tests[i].expected) return i + 1;
    }
    semi_puts("# checks PASS\n");
    return 0;
}
