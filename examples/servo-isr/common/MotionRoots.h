#ifndef MOTION_ROOTS_H
#define MOTION_ROOTS_H
/* Software-double roots for the planner: integer seeds, then one Newton
 * refinement. No HAL or FPU. Host-tested; cycle estimates need board checks.
 * These are numerical approximations, not correctly-rounded libm replacements.
 * Relative error for positive finite inputs is tested against 2e-14. */
double MotionSqrt(double x);
double MotionCbrt(double x);
/* Compute 1/sqrt(x) without a soft-double divide for positive normals.
 * Same relative-error test as the roots above; exceptional inputs fall back.
 * CPU-only experiment, not yet motion bench-validated. */
double MotionReciprocalSqrt(double x);
#endif
