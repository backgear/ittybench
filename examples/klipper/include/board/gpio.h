#ifndef BENCH_GPIO_H
#define BENCH_GPIO_H
#include <stdint.h>
/* STM32-style ODR read/modify/write, redirected to SRAM rather than an APB. */
struct gpio_out { volatile uint32_t *regs; uint32_t bit; };
struct gpio_out gpio_out_setup(uint32_t pin, uint32_t value);
void gpio_out_toggle_noirq(struct gpio_out g);
void gpio_out_write(struct gpio_out g, uint32_t value);
#endif
