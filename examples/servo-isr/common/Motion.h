#ifndef MOTION_H
#define MOTION_H
#include <stdint.h>

/* Reference first; switch to a fixed-point default once it passes the same
 * contract tests. Do not silently fall back when a backend is unavailable. */
#ifndef MOTION_USE_REFERENCE
#define MOTION_USE_REFERENCE 1
#endif
#if MOTION_USE_REFERENCE != 1
#error "The fixed-point Motion backend is not implemented yet"
#endif

/* Experimental shared jog/position reference. Not bench-validated.
 * All quantities use counts and seconds, NOT registry counts/tick units.
 * Retargeting neutralizes acceleration, then solves a moving-start leg.
 * It stops/reverses only if heading away or lacking stopping distance.
 * This preserves p/v/a but is deliberately not time-optimal.
 * Lower limits can be infeasible at the command instant: recover rather
 * than clipping velocity or acceleration. jerk=0 means unbounded jerk.
 * One owner calls command setters and Tick; no allocation or blocking. */
typedef struct { double velocity, acceleration, jerk; } MotionLimits;
typedef struct { double p, v, a; } MotionSample;
typedef struct {
    MotionSample start;
    double seconds, jerk;
} MotionSegment;
#define MOTION_SEGMENTS 14

typedef struct {
    MotionSample now, end;
    MotionSegment segment[MOTION_SEGMENTS];
    MotionLimits limits;
    double elapsed, target;
    int count, index, positionMode, paused, dirty, complete, error;
} Motion;

/* Reset is a discontinuity reserved for enable/rebase, never retargeting. */
void MotionInit(Motion *m, double position, double velocity, double acceleration);
/* Hard enable/rebase retains the requested command and limits. A deliberate
 * reference discontinuity: not a jerk-limited physical-stop guarantee. */
void MotionRebase(Motion *m, double position, double velocity, double acceleration);
/* Invalid inputs leave the command unchanged. Finite nonnegative V/J,
 * positive A. Velocity targets are clamped to V when planning. */
int MotionSetLimits(Motion *m, MotionLimits limits);
int MotionPosition(Motion *m, double target);
int MotionVelocity(Motion *m, double velocity);
void MotionPause(Motion *m, int paused); /* controlled stop; remembers command */
/* Plans at most 14 segments, then evaluates analytically; measured dt seconds.
 * Returns 0 for invalid dt or a plan outside the int32 reference range.
 * A rejected plan leaves the previous trajectory in place and sets error.
 * Position completion means reference arrival, not mechanical settling. */
int MotionPrepare(Motion *m); /* foreground planner; does not advance time */
int MotionTick(Motion *m, double seconds);
int32_t MotionPositionCounts(const Motion *m);
int64_t MotionVelocityQ8(const Motion *m); /* counts/1ms tick, Q8 */
#endif
