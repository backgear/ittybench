/* Fake peripherals for standalone execution; no STM32 address is accessed. */
#ifndef RAMPS_BENCH_HAL_H
#define RAMPS_BENCH_HAL_H
#include <stdint.h>
#include <stddef.h>
typedef enum { HAL_OK = 0 } HAL_StatusTypeDef;
typedef struct { volatile uint32_t BSRR; } GPIO_TypeDef;
typedef struct { volatile uint32_t CNT; } TIM_TypeDef;
typedef struct {
    TIM_TypeDef *Instance;
    struct { uint32_t Prescaler, Period; } Init;
} TIM_HandleTypeDef;
typedef struct { void *Instance; } UART_HandleTypeDef;
typedef struct { uint32_t Pin, Mode, Pull, Speed; } GPIO_InitTypeDef;
typedef struct { volatile uint32_t CTRL, CYCCNT; } BenchDWT;
typedef struct { volatile uint32_t DEMCR; } BenchCoreDebug;
extern GPIO_TypeDef benchGPIO[3];
extern BenchDWT benchDWT;
extern BenchCoreDebug benchCoreDebug;
#define GPIOA (&benchGPIO[0])
#define GPIOB (&benchGPIO[1])
#define GPIOC (&benchGPIO[2])
#define DWT (&benchDWT)
#define CoreDebug (&benchCoreDebug)
#define CoreDebug_DEMCR_TRCENA_Msk (1u << 24)
#define DWT_CTRL_CYCCNTENA_Msk 1u
#define GPIO_PIN_0 (1u << 0)
#define GPIO_PIN_1 (1u << 1)
#define GPIO_PIN_3 (1u << 3)
#define GPIO_PIN_4 (1u << 4)
#define GPIO_PIN_12 (1u << 12)
#define GPIO_PIN_14 (1u << 14)
#define GPIO_PIN_15 (1u << 15)
#define GPIO_MODE_OUTPUT_PP 0
#define GPIO_NOPULL 0
#define GPIO_SPEED_FREQ_VERY_HIGH 0
#define TIM_CHANNEL_ALL 0
#define __HAL_RCC_GPIOA_CLK_ENABLE() ((void)0)
#define __HAL_RCC_GPIOB_CLK_ENABLE() ((void)0)
#define __HAL_RCC_GPIOC_CLK_ENABLE() ((void)0)
#define __HAL_TIM_GET_COUNTER(h) ((h)->Instance->CNT)
/* Unused startup/task references must be discarded, not silently implemented. */
void HAL_GPIO_Init(GPIO_TypeDef *, GPIO_InitTypeDef *);
HAL_StatusTypeDef HAL_TIM_Encoder_Start(TIM_HandleTypeDef *, uint32_t);
HAL_StatusTypeDef HAL_TIM_Base_Start_IT(TIM_HandleTypeDef *);
uint32_t HAL_GetTickFreq(void);
#endif
