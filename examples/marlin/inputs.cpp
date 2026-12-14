#include "inputs.h"
// Volatile inputs and a separate translation unit prevent constant specialization.
volatile Input runtime_inputs[5] = {
  {512, 40.0f, 800.0f, 100.0f, 0},
  {48, 120.0f, 600.0f, 6400.0f, 5},
  {256, 80.0f, 1500.0f, 900.0f, 10},
  {19, 0.5f, 20.0f, 0.25f, 15},
  {0, 800.0f/60.0f, 1000.0f, 100.0f, 0}, // Shared g2 serpentine; F800, prepared 10 mm/s junction ceilings.
};
volatile uint32_t timer_inputs[12] = {0, 1, 29, 30, 31, 60, 100, 1000, 12000, 40000, 100000, 200000};
volatile int32_t bezier_inputs[2] = {1000, 20000};
volatile uint32_t bezier_duration = 200000;
