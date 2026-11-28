/* Double-precision behavioral reference. SIMULATED, not bench-validated.
 * Keep independent of the future fixed-point arithmetic implementation. */
#include "Motion.h"
#if MOTION_USE_REFERENCE
#include <float.h>
#include <limits.h>
#include <math.h>
#ifndef MOTION_LIBM_ROOTS
#include "MotionRoots.h"
#define sqrt MotionSqrt
#define cbrt MotionCbrt
#endif

/* g2 influenced the planner architecture and the choice of Newton over
 * pure bisection. This solver keeps its own brackets and fallback steps. */
#ifdef MOTION_SOLVER
#error "MOTION_SOLVER is no longer selectable; this planner uses safeguarded Newton"
#endif
#ifndef MOTION_FAST_COPY
#define MOTION_FAST_COPY 1
#endif
#ifndef MOTION_FAST_EXTREMA
#define MOTION_FAST_EXTREMA 1
#endif
#include <string.h>
#include "MotionProfile.h"
#include "MotionDiagnostics.h"
#ifdef MOTION_DIAGNOSTICS
MotionDiagnostics motionDiagnostics;
#endif
#if defined(MOTION_PROFILE) && !defined(MOTION_VARIANT_BUILD)
volatile uint32_t motionProfileCycles[7];
#endif
#ifndef MOTION_POSITION_TOLERANCE
#define MOTION_POSITION_TOLERANCE 1e-6
#endif
#ifndef MOTION_CENTERED_TOLERANCE
#define MOTION_CENTERED_TOLERANCE 1
#endif
#if MOTION_FIXED_PEAK
#include "MotionFixedPeak.h"
#ifndef MOTION_FIXED_COUNTER
#define MOTION_FIXED_COUNTER motionFixedFallbacks
#endif
volatile uint32_t MOTION_FIXED_COUNTER;
#endif

static void CopyPlan(Motion *to, const Motion *from) {
#if MOTION_FAST_COPY
    /* GCC/newlib's size-optimized memcpy is byte-wise on this target. Both
     * structs are word-aligned; may_alias permits their object representation
     * to be copied without violating strict aliasing. Volatile word stores
     * prevent the compiler from turning the loop back into libc memcpy. */
    typedef uint32_t Word __attribute__((may_alias));
    _Static_assert(sizeof(Motion)%4 == 0 && _Alignof(Motion) >= 4, "Motion word alignment");
    volatile Word *d = (volatile Word *)(void *)to;
    const Word *s = (const Word *)(const void *)from;
    unsigned i = 0, count = sizeof(Motion)/4;
    for (; i+4 <= count; i += 4) {
        d[i] = s[i]; d[i+1] = s[i+1]; d[i+2] = s[i+2]; d[i+3] = s[i+3];
    }
    for (; i < count; ++i) d[i] = s[i];
#else
    *to = *from;
#endif
}
static double Clamp(double x, double lo, double hi) {
    return x < lo ? lo : x > hi ? hi : x;
}
static MotionSample Integrate(MotionSample s, double j, double t) {
    s.p += s.v*t + s.a*t*t/2 + j*t*t*t/6;
    s.v += s.a*t + j*t*t/2;
    s.a += j*t;
    return s;
}
void MotionInit(Motion *m, double p, double v, double a) {
    memset(m, 0, sizeof(*m));
    m->now = m->end = (MotionSample){p, v, a};
    m->limits = (MotionLimits){10000, 100000, 1000000};
    m->dirty = 1;
}
void MotionRebase(Motion *m, double p, double v, double a) {
    m->now = m->end = (MotionSample){p, v, a};
    m->count = m->index = 0;
    m->elapsed = 0;
    m->dirty = 1;
    m->complete = m->error = 0;
}
int MotionSetLimits(Motion *m, MotionLimits l) {
    if (!isfinite(l.velocity) || !isfinite(l.acceleration) || !isfinite(l.jerk) ||
        l.velocity < 0 || l.acceleration <= 0 || l.jerk < 0) return 0;
    if (l.velocity != m->limits.velocity || l.acceleration != m->limits.acceleration ||
        l.jerk != m->limits.jerk) {
        m->limits = l;
        m->dirty = 1;
    }
    return 1;
}
static int Command(Motion *m, double target, int position) {
    if (!isfinite(target) || (position && (target < INT32_MIN || target > INT32_MAX))) return 0;
    if (target != m->target || position != m->positionMode) {
        m->target = target;
        m->positionMode = position;
        m->dirty = 1;
        m->complete = 0;
    }
    return 1;
}
int MotionPosition(Motion *m, double target) { return Command(m, target, 1); }
int MotionVelocity(Motion *m, double velocity) { return Command(m, velocity, 0); }
void MotionPause(Motion *m, int paused) {
    paused = !!paused;
    if (paused != m->paused) { m->paused = paused; m->dirty = 1; m->complete = 0; }
}

/* Check interior position extrema too: endpoints alone miss a reversal
 * during cancellation of an inherited acceleration. */
static int InRange(MotionSample s) {
    return isfinite(s.p) && isfinite(s.v) && isfinite(s.a) &&
           s.p >= INT32_MIN && s.p <= INT32_MAX;
}
static void CheckTime(Motion *m, MotionSample s, double j, double t, double duration) {
    if (t > 0 && t < duration && !InRange(Integrate(s, j, t))) m->error = 1;
}
static void Append(Motion *m, double t, double j, double a) {
    if (t <= 0) return;
    if (!isfinite(t) || m->count == MOTION_SEGMENTS) { m->error = 1; return; }
    MP_START(appendStart);
    MotionSample s = m->end;
    s.a = a; /* equal at S-curve boundaries; may jump only with jerk disabled */
    MP_START(extremaStart);
    if (!InRange(s)) m->error = 1;
#if MOTION_FAST_EXTREMA
    MotionSample next = Integrate(s, j, t);
    int monotonicAcceleration = (a >= 0 && next.a >= 0) || (a <= 0 && next.a <= 0);
    int sameVelocitySign = (s.v >= 0 && next.v >= 0) || (s.v <= 0 && next.v <= 0);
    /* With no acceleration sign change, velocity is monotonic. If its
     * endpoints have the same sign, position has no interior extremum. */
    if (!(monotonicAcceleration && sameVelocitySign)) {
#endif
    if (j == 0) {
        if (a != 0) CheckTime(m, s, j, -s.v/a, t);
    } else {
        double d = a*a - 2*j*s.v;
        if (d >= 0) {
#if MOTION_FAST_EXTREMA
            double root = sqrt(d);
            CheckTime(m, s, j, (-a + root)/j, t);
            CheckTime(m, s, j, (-a - root)/j, t);
#else
            CheckTime(m, s, j, (-a + sqrt(d))/j, t);
            CheckTime(m, s, j, (-a - sqrt(d))/j, t);
#endif
        }
    }
#if MOTION_FAST_EXTREMA
    }
#endif
    MP_END(5, extremaStart);
    MP_START(integrateStart);
    m->segment[m->count++] = (MotionSegment){s, t, j};
#if MOTION_FAST_EXTREMA
    m->end = next;
#else
    m->end = Integrate(s, j, t);
#endif
    if (!InRange(m->end)) m->error = 1;
    MP_END(6, integrateStart);
    MP_END(0, appendStart);
}
/* Start with a=0; end at requested velocity with a=0. */
static void ChangeVelocity(Motion *m, double target) {
    double dv = target - m->end.v;
    if (dv == 0) return;
    MP_START(velocityStart);
    double sign = dv > 0 ? 1 : -1;
    double a = m->limits.acceleration, j = m->limits.jerk;
    if (j == 0) {
        Append(m, fabs(dv)/a, 0, sign*a);
    } else {
        double ramp = a/j, magnitude = fabs(dv);
        double tj, ta;
        if (magnitude <= a*ramp) {
            tj = sqrt(magnitude/j);
            ta = 0; /* A triangular ramp has no constant-acceleration phase. */
        } else {
            tj = ramp;
            ta = fmax(0, magnitude/a-ramp);
        }
        Append(m, tj, sign*j, 0);
        Append(m, ta, 0, sign*j*tj);
        Append(m, tj, -sign*j, sign*j*tj);
    }
    m->end.v = target;
    m->end.a = 0;
    MP_END(1, velocityStart);
}
static double TransitionTime(const Motion *m, double dv) {
    double a = m->limits.acceleration, j = m->limits.jerk;
    if (dv <= 0) return 0;
    if (j == 0) return dv/a;
    double ramp = a/j;
    /* In the triangular case dv = j*tj*tj, so dv/(j*tj) = tj.
     * Once acceleration is capped, total time is dv/a + a/j. Avoid
     * both the unnecessary square root and the general double division. */
    if (dv <= a*ramp) return 2*sqrt(dv/j);
    return dv/a+ramp;
}
static double LegDistance(const Motion *m, double initial, double peak) {
    return (initial+peak)*TransitionTime(m, peak-initial)/2 +
           peak*TransitionTime(m, peak)/2;
}
/* Symmetric rest-to-rest leg. Solve distance without an iterative search;
 * ChangeVelocity still constructs and checks the constant-jerk phases. */
static double RestPeak(const Motion *m, double d) {
    double a = m->limits.acceleration, j = m->limits.jerk;
    if (j == 0) return sqrt(d*a);
    double ramp = a/j;
    if (d <= 2*a*ramp*ramp) {
        double tj = cbrt(d/(2*j));
        return j*tj*tj;
    }
    /* d = v*(v/a + a/j). Rationalized root avoids cancellation. */
    return 2*d/(sqrt(ramp*ramp + 4*d/a) + ramp);
}
static double MovingPeak(Motion *m, double initial, double d, double limit) {
    double a = m->limits.acceleration, j = m->limits.jerk;
    if (j == 0) return fmin(limit, sqrt(a*d + initial*initial/2));
    double tolerance = MOTION_POSITION_TOLERANCE + 8*DBL_EPSILON*d;
#if MOTION_CENTERED_TOLERANCE
    /* Newton approaches the root from above on many profiles. Aim halfway
     * inside the permitted undershoot instead of wasting iterations until
     * bisection happens to produce a below-target candidate. */
    if (d-LegDistance(m, initial, initial) <= tolerance) return initial;
    double desired = d-tolerance/2;
#else
    double desired = d;
#endif
#if MOTION_FIXED_PEAK
    if (limit < 32767 && d < 16777216 && a >= 1 && a <= 1000000 &&
        j >= 1 && j <= 1000000000 && a == (uint32_t)a && j == (uint32_t)j) {
        uint32_t q = MotionFixedPeak((uint32_t)(initial*256+.5),
            (uint32_t)(limit*256), (uint32_t)(d*256), (uint32_t)a, (uint32_t)j);
        double candidate = fmax(initial, q/256.0);
        double remainder = d-LegDistance(m, initial, candidate);
        if (remainder >= 0 && remainder <= 1) return candidate;
    }
    ++MOTION_FIXED_COUNTER;
#endif
    double recipA = 1/a, ramp = a/j, threshold = a*ramp;
    double triangularSlope = 2/sqrt(j);
    /* Solve in x=sqrt(peak-initial), not peak. Distance has an infinite
     * slope in peak near stopping distance; in x it has a finite slope.
     * This also saves one square root per iteration in triangular ramps. */
    double lo = 0, hi = sqrt(limit-initial), x = hi/2;
    double peak = initial, residual = INFINITY, progressResidual = INFINITY;
    for (int i = 0; i < 64; ++i) {
        MD_COUNT(iterations);
        double dv = x*x;
        peak = initial+dv;
        double t1, dt1, t2, peakDt2;
        if (dv <= threshold) {
            t1 = x*triangularSlope;
            dt1 = triangularSlope;
        } else {
            t1 = dv*recipA+ramp;
            dt1 = 2*x*recipA;
        }
        if (peak <= threshold) {
            MD_COUNT(triangular);
#ifdef MOTION_LIBM_ROOTS
            double inverseRoot = 1/sqrt(peak);
#else
            double inverseRoot = MotionReciprocalSqrt(peak);
#endif
            t2 = peak*inverseRoot*triangularSlope;
            peakDt2 = x*t2;
        } else {
            MD_COUNT(capped);
            t2 = peak*recipA+ramp;
            peakDt2 = peak*(2*x*recipA);
        }
        double distance = ((initial+peak)*t1 + peak*t2)/2;
        residual = distance-d;
        if (residual <= 0 && -residual <= tolerance) return peak;
        residual = distance-desired;
        if (i%4 == 0) progressResidual = fabs(residual);
        if (residual > 0) hi = x;
        else lo = x;
        /* Carry peak*d(t2)/dx directly: the triangular branch's division
         * by peak would be cancelled here, without changing the residual. */
        double slope = x*(t1+t2) + ((initial+peak)*dt1+peakDt2)/2;
        double next = x-residual/slope;
        /* Keep shrinking the bracket when Newton stalls, but do not throw
         * away a converging step merely because four iterations elapsed.
         * Forced midpoints can otherwise move us away from an almost-solved
         * root and require several bisections just to recover that progress. */
        int forceMidpoint = i%4 == 3 && fabs(residual) > progressResidual/2;
        if (!isfinite(next) || next <= lo || next >= hi || forceMidpoint) {
            MD_COUNT(fallbacks);
#ifdef MOTION_DIAGNOSTICS
            if (forceMidpoint) MD_COUNT(forcedMidpoints);
#endif
            next = (lo+hi)/2;
        }
        if (next == x) { MD_COUNT(stagnations); break; }
        x = next;
    }
    /* Never publish a result that missed the count-space error budget. */
    if (fabs(LegDistance(m, initial, peak)-d) > tolerance) m->error = 1;
    return peak;
}
static void PositionLeg(Motion *m) {
    double limit = m->limits.velocity;
    /* A lowered velocity limit cannot erase momentum. Recover continuously
     * before solving the remaining leg; never clamp the inherited state. */
    if (fabs(m->end.v) > limit)
        ChangeVelocity(m, m->end.v > 0 ? limit : -limit);
    double remaining = m->target - m->end.p;
    double sign = remaining >= 0 ? 1 : -1;
    double initial = sign*m->end.v;
    double d = fabs(remaining);
    if (initial < 0 || d < LegDistance(m, initial, initial)) {
        /* Wrong-way motion or insufficient runway: stop and reverse. This
         * is NOT the ordinary forward retarget path. */
        ChangeVelocity(m, 0);
        remaining = m->target - m->end.p;
        sign = remaining >= 0 ? 1 : -1;
        initial = 0;
        d = fabs(remaining);
    }
    if (d == 0) { m->end = (MotionSample){m->target, 0, 0}; return; }
    double peak = limit;
    double minimum = LegDistance(m, initial, peak);
    double cruise = 0;
    if (d >= minimum) cruise = (d-minimum)/peak;
    else {
        if (initial == 0) {
            MP_START(restStart);
            peak = fmin(limit, RestPeak(m, d));
            MP_END(2, restStart);
        } else {
            MP_START(searchStart);
            peak = MovingPeak(m, initial, d, limit);
            MP_END(3, searchStart);
        }
        /* g2's shortfall idea: spend an undershoot as a short coast/cruise,
         * not a position jump. A
         * relaxed root tolerance must not break the jerk-limited trajectory. */
        double residualDistance = d-LegDistance(m, initial, peak);
        if (residualDistance > 0) cruise = residualDistance/peak;
    }
    ChangeVelocity(m, sign*peak);
    Append(m, cruise, 0, 0);
    ChangeVelocity(m, 0);
    m->end = (MotionSample){m->target, 0, 0};
}
static int Plan(Motion *m) {
    /* Build transactionally. The fixed-size copy costs stack, not allocation. */
    MP_START(copyStart);
    Motion plan;
    CopyPlan(&plan, m);
    MP_END(4, copyStart);
    plan.end = m->now;
    plan.index = plan.count = plan.error = 0;
    plan.elapsed = 0;
    plan.complete = 0;
    if (!InRange(plan.now)) return 0;
    double j = plan.limits.jerk;
    if (j > 0 && plan.end.a != 0)
        Append(&plan, fabs(plan.end.a)/j, plan.end.a > 0 ? -j : j, plan.end.a);
    plan.end.a = 0;
    if (!plan.paused && plan.positionMode && plan.limits.velocity > 0)
        PositionLeg(&plan);
    else {
        double velocity = plan.paused || plan.positionMode ? 0 :
            Clamp(plan.target, -plan.limits.velocity, plan.limits.velocity);
        ChangeVelocity(&plan, velocity);
    }
    if (plan.error) return 0;
    plan.dirty = 0;
    MP_START(commitStart);
    CopyPlan(m, &plan);
    MP_END(4, commitStart);
    return 1;
}
int MotionPrepare(Motion *m) {
    if (!m->dirty) return !m->error;
    if (Plan(m)) return 1;
    m->error = 1;
    m->dirty = 0;
    return 0;
}
int MotionTick(Motion *m, double dt) {
    if (!isfinite(dt) || dt <= 0) return 0;
    int ok = 1;
    if (m->dirty && !MotionPrepare(m)) ok = 0;
    while (m->index < m->count) {
        MotionSegment *s = &m->segment[m->index];
        double remaining = s->seconds - m->elapsed;
        double elapsed = m->elapsed + dt;
        /* Compare the state we will store. Subtracting elapsed first can
         * round remaining above dt even when their sum reaches seconds,
         * leaving an endpoint in the old phase (wrong a when jerk=0). */
        if (elapsed < s->seconds) {
            m->elapsed = elapsed;
            m->now = Integrate(s->start, s->jerk, m->elapsed);
            return ok;
        }
        dt -= remaining;
        /* The addition above may round to the boundary while subtraction
         * leaves a tiny negative remainder. Never advance time backwards. */
        if (dt < 0) dt = 0;
        m->elapsed = 0;
        ++m->index;
    }
    /* A jog cruises after its velocity transition; a paused/position
     * reference holds. Range errors never wrap the integer accumulator. */
    MotionSample next = m->end;
    next.p += next.v*dt;
    if (!InRange(next)) { m->error = 1; return 0; }
    m->now = next;
    m->end = next;
    m->complete = !m->paused && m->positionMode && m->limits.velocity > 0;
    return ok;
}
int32_t MotionPositionCounts(const Motion *m) {
    return (int32_t)round(Clamp(m->now.p, INT32_MIN, INT32_MAX));
}
int64_t MotionVelocityQ8(const Motion *m) {
    return (int64_t)round(m->now.v * 256 / 1000);
}
#endif
