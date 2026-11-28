/* Keep the frozen oracle untouched; adapt its exported names in the driver. */
#include "src/MotionBaseline.c"
#define MotionInit BaselineMotionInit
#define MotionSetLimits BaselineMotionSetLimits
#define MotionPosition BaselineMotionPosition
#define MotionVelocity BaselineMotionVelocity
#define MotionPause BaselineMotionPause
#define MotionPrepare BaselineMotionPrepare
#define ITTY_VARIANT "before"
#include "benchmark.h"
