#pragma once
#include "arcstate.h"
extern cmMachine_t *machine;
extern "C" void arc_segment(cmMachine_t *);
struct ArcInput { float radius, linear, turns, chordal; };
extern volatile ArcInput arc_inputs[2];
void prepare_inputs();
