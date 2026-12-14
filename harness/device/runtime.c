/* Run the existing fixture once; leave its samples and audit log in SRAM. */
#include <stdint.h>
#if defined(STM32F1)
#include "stm32f1xx.h"
#elif defined(STM32L1)
#include "stm32l1xx.h"
#elif defined(STM32L4)
#include "stm32l4xx.h"
#elif defined(STM32F4)
#include "stm32f4xx.h"
#elif defined(STM32H7)
#include "stm32h7xx.h"
#endif
#undef main
#define REG32(a) (*(volatile uint32_t *)(a))
#define CYCCNT REG32(0xe0001004)
#ifndef ITTY_DEVICE_CAPACITY
#define ITTY_DEVICE_CAPACITY 512
#endif
#define CAPACITY ITTY_DEVICE_CAPACITY
volatile struct {
    uint32_t status, exit_code, clock_hz, count, overhead, log_used;
    uint32_t cycles[CAPACITY];
    char log[1024];
} bench_results;
static uint32_t started;
extern int benchmark_main(void);

void device_begin(void) {
    __asm__ volatile("" ::: "memory");
    started = CYCCNT;
}
void device_end(void) {
    uint32_t elapsed = CYCCNT - started;
    __asm__ volatile("" ::: "memory");
    uint32_t n = bench_results.count;
    if (n < CAPACITY) bench_results.cycles[n] = elapsed;
    bench_results.count = n + 1;
}
void semi_puts(const char *s) {
    while (*s && bench_results.log_used < sizeof bench_results.log - 1)
        bench_results.log[bench_results.log_used++] = *s++;
}
__attribute__((noinline, noreturn)) void device_done(void) {
    for (;;) __asm__ volatile("nop");
}
void semi_exit(int code) __attribute__((noreturn));
void semi_exit(int code) {
    bench_results.exit_code = code;
    bench_results.status = code ? 3 : 2;
    device_done();
}
static void clock_setup(void) {
#if defined(STM32F1)
    /* Use the internal 8 MHz oscillator: no crystal or flash wait states. */
    RCC->CR |= RCC_CR_HSION;
    while (!(RCC->CR & RCC_CR_HSIRDY)) {}
    RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_SW) | RCC_CFGR_SW_HSI;
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_HSI) {}
    RCC->CR &= ~RCC_CR_PLLON;
    while (RCC->CR & RCC_CR_PLLRDY) {}
    RCC->CFGR &= ~(RCC_CFGR_HPRE | RCC_CFGR_PPRE1 | RCC_CFGR_PPRE2);
    FLASH->ACR = 0;
#elif defined(STM32L1)
    /* HSI 16 MHz * 6 / 3 = 32 MHz. Range 1, one flash wait state. */
    RCC->APB1ENR |= RCC_APB1ENR_PWREN;
    PWR->CR = (PWR->CR & ~PWR_CR_VOS) | PWR_CR_VOS_0;
    while (PWR->CSR & PWR_CSR_VOSF) {}
    FLASH->ACR |= FLASH_ACR_ACC64;
    FLASH->ACR |= FLASH_ACR_LATENCY | FLASH_ACR_PRFTEN;
    RCC->CR |= RCC_CR_HSION;
    while (!(RCC->CR & RCC_CR_HSIRDY)) {}
    RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_SW) | RCC_CFGR_SW_HSI;
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_HSI) {}
    RCC->CR &= ~RCC_CR_PLLON;
    while (RCC->CR & RCC_CR_PLLRDY) {}
    RCC->CFGR = (RCC->CFGR & ~(RCC_CFGR_PLLSRC | RCC_CFGR_PLLMUL | RCC_CFGR_PLLDIV |
                    RCC_CFGR_HPRE | RCC_CFGR_PPRE1 | RCC_CFGR_PPRE2)) |
                    RCC_CFGR_PLLMUL6 | RCC_CFGR_PLLDIV3;
    RCC->CR |= RCC_CR_PLLON;
    while (!(RCC->CR & RCC_CR_PLLRDY)) {}
    RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_SW) | RCC_CFGR_SW_PLL;
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_PLL) {}
#elif defined(STM32L4)
#ifndef ITTY_L431_CLOCK_HZ
#define ITTY_L431_CLOCK_HZ 80000000UL
#endif
#if ITTY_L431_CLOCK_HZ == 80000000UL
    const uint32_t latency = FLASH_ACR_LATENCY_4WS;
    const uint32_t pll = (40u << RCC_PLLCFGR_PLLN_Pos) | RCC_PLLCFGR_PLLREN;
#elif ITTY_L431_CLOCK_HZ == 16000000UL
    /* Keep the same external source; 4 MHz * 16 / 4 = 16 MHz, VCO 64 MHz. */
    const uint32_t latency = FLASH_ACR_LATENCY_0WS;
    const uint32_t pll = (16u << RCC_PLLCFGR_PLLN_Pos) |
                         (1u << RCC_PLLCFGR_PLLR_Pos) | RCC_PLLCFGR_PLLREN;
#else
#error "Supported L431 core clocks are 16 and 80 MHz"
#endif
    RCC->CR |= RCC_CR_HSION;
    while (!(RCC->CR & RCC_CR_HSIRDY)) {}
    RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_SW) | RCC_CFGR_SW_HSI;
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_HSI) {}
    RCC->CR &= ~RCC_CR_PLLON;
    while (RCC->CR & RCC_CR_PLLRDY) {}
    RCC->APB1ENR1 |= RCC_APB1ENR1_PWREN;
    (void)RCC->APB1ENR1;
    PWR->CR1 = (PWR->CR1 & ~PWR_CR1_VOS) | PWR_CR1_VOS_0;
    while (PWR->SR2 & PWR_SR2_VOSF) {}
    FLASH->ACR = latency;
    FLASH->ACR |= FLASH_ACR_ICRST | FLASH_ACR_DCRST;
#if defined(ITTY_L431_NO_FLASH_ACCELERATION)
    FLASH->ACR = latency;
#else
    FLASH->ACR = latency | FLASH_ACR_PRFTEN | FLASH_ACR_ICEN | FLASH_ACR_DCEN;
#endif
    while ((FLASH->ACR & FLASH_ACR_LATENCY) != latency) {}
#if defined(ITTY_L431_HSE_BYPASS)
#if HSE_VALUE < 4000000UL || HSE_VALUE > 32000000UL || HSE_VALUE % 4000000UL
#error "L431 HSE bypass clock must be a multiple of 4 MHz between 4 and 32 MHz"
#endif
    /* Do not silently change clock sources when OSC_IN is missing. */
    RCC->CR &= ~RCC_CR_HSEON;
    while (RCC->CR & RCC_CR_HSERDY) {}
    RCC->CR |= RCC_CR_HSEBYP;
    RCC->CR |= RCC_CR_HSEON;
    while (!(RCC->CR & RCC_CR_HSERDY)) {}
    RCC->PLLCFGR = RCC_PLLCFGR_PLLSRC_HSE |
                    ((HSE_VALUE / 4000000UL - 1u) << RCC_PLLCFGR_PLLM_Pos) |
                    pll;
#else
    RCC->PLLCFGR = RCC_PLLCFGR_PLLSRC_HSI | (3u << RCC_PLLCFGR_PLLM_Pos) | pll;
#endif
    RCC->CFGR &= ~(RCC_CFGR_HPRE | RCC_CFGR_PPRE1 | RCC_CFGR_PPRE2);
    RCC->CR |= RCC_CR_PLLON;
    while (!(RCC->CR & RCC_CR_PLLRDY)) {}
    RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_SW) | RCC_CFGR_SW_PLL;
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_PLL) {}
#elif defined(STM32F4)
    /* HSI 16 MHz / 16 * 200 / 2 = 100 MHz; APB1 25, APB2 50 MHz. */
    RCC->APB1ENR |= RCC_APB1ENR_PWREN;
    PWR->CR |= PWR_CR_VOS;
    RCC->CR |= RCC_CR_HSION;
    while (!(RCC->CR & RCC_CR_HSIRDY)) {}
    RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_SW) | RCC_CFGR_SW_HSI;
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_HSI) {}
    RCC->CR &= ~RCC_CR_PLLON;
    while (RCC->CR & RCC_CR_PLLRDY) {}
    FLASH->ACR = FLASH_ACR_LATENCY_3WS;
    FLASH->ACR |= FLASH_ACR_ICRST | FLASH_ACR_DCRST;
    FLASH->ACR = FLASH_ACR_LATENCY_3WS | FLASH_ACR_PRFTEN | FLASH_ACR_ICEN | FLASH_ACR_DCEN;
    RCC->PLLCFGR = 16u | (200u << 6) | (4u << 24);
#if defined(STM32F446xx)
    RCC->PLLCFGR |= 2u << 28;
#endif
    RCC->CFGR = (RCC->CFGR & ~(RCC_CFGR_HPRE | RCC_CFGR_PPRE1 | RCC_CFGR_PPRE2)) |
                    RCC_CFGR_PPRE1_DIV4 | RCC_CFGR_PPRE2_DIV2;
    RCC->CR |= RCC_CR_PLLON;
    while (!(RCC->CR & RCC_CR_PLLRDY)) {}
    RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_SW) | RCC_CFGR_SW_PLL;
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_PLL) {}
#endif
    SystemCoreClockUpdate();
}
int main(void) {
    __disable_irq();
    clock_setup();
#if defined(STM32H7)
    /* CMSIS invalidates each cache before enabling it. Keep both on across inputs. */
    SCB_EnableICache();
    SCB_EnableDCache();
#endif
    SysTick->CTRL = 0;
    REG32(0xe000edfc) |= 1u << 24;
#if defined(STM32H7)
    REG32(0xe0001fb0) = 0xc5acce55; /* DWT unlock on M7. */
#endif
    CYCCNT = 0;
    REG32(0xe0001000) |= 1;
    bench_results.clock_hz = SystemCoreClock;
    bench_results.status = 1;
    device_begin();
    device_end();
    bench_results.overhead = bench_results.cycles[0];
    bench_results.count = 0;
    semi_exit(benchmark_main());
}
