#pragma once
#include <stdint.h>
#include "runtime.h"
#include "types.h"
extern Runtime *mr;
extern "C" void bezier_init(vel_t, vel_t);
extern "C" void bezier_prime();
extern "C" void bezier_step();
extern "C" void bezier_final();
struct Input { float v0, v1, segments; };
// Defined in a third translation unit, never visible to the kernel compiler.
extern volatile Input inputs[4][16];
void prepare_inputs();
