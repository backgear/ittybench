#pragma once
#include <stdint.h>
struct Input { uint32_t events; float speed, acceleration, junction_sqr; uint8_t direction; };
extern volatile Input runtime_inputs[5];
extern volatile uint32_t timer_inputs[12];
extern volatile int32_t bezier_inputs[2];
extern volatile uint32_t bezier_duration;
