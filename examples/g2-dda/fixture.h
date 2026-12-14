#pragma once
#include <stdint.h>
#include <limits.h>
#ifndef MOTORS
#define MOTORS 6
#endif
#define MOTOR_1 0
#define MOTOR_2 1
#define MOTOR_3 2
#define MOTOR_4 3
#define MOTOR_5 4
#define MOTOR_6 5
using magic_t = uint16_t;
#include "runtime.h"
extern stRunSingleton_t st_run;
extern enEncoders_t en;

// SRAM stand-ins for write-only GPIO set/clear registers, not STM32 peripherals.
extern volatile uint32_t step_set[MOTORS], step_clear[MOTORS], timer_ack;
extern uint32_t loads;
struct Motor {
    virtual void stepStart() = 0;
    virtual void stepEnd() = 0;
};
template<unsigned N> struct Driver : Motor {
    void stepStart() override { step_set[N] = 1u << N; }
    void stepEnd() override { step_clear[N] = 1u << N; }
};
extern Driver<0> motor_1;
extern Driver<1> motor_2;
extern Driver<2> motor_3;
extern Driver<3> motor_4;
extern Driver<4> motor_5;
extern Driver<5> motor_6;
extern Motor *Motors[MOTORS];
struct Timer {
    void getInterruptCause() { (void)timer_ack; }
};
extern Timer dda_timer;
void _load_move();
void dda_unrolled();
void dda_loop();
