#ifndef MOTION_DIAGNOSTICS_H
#define MOTION_DIAGNOSTICS_H
#include <stdint.h>
/* Count solver work only in the disposable diagnostic copy. The timed
 * planner and normal servo builds compile MD_COUNT to nothing. */
typedef struct {
    uint32_t iterations, fallbacks, forcedMidpoints, stagnations;
    uint32_t triangular, capped;
} MotionDiagnostics;
#ifdef MOTION_DIAGNOSTICS
extern MotionDiagnostics motionDiagnostics;
#define MD_COUNT(field) (++motionDiagnostics.field)
#else
#define MD_COUNT(field) ((void)0)
#endif
#endif
