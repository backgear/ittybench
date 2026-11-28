#ifndef MOTION_BENCH_CASES_H
#define MOTION_BENCH_CASES_H
#include "Motion.h"
#include <math.h>
/* One workload for hardware and QEMU: every case, every sample, both solvers.
 * Fixed cases intentionally repeat; randomized cases use all sample indices.
 * Change this definition, not a runner-local sample count. No motor involved. */
#define MOTION_BENCH_SAMPLES 256
typedef struct {
    const char *name;
    double p, v, a, target;
    MotionLimits limits;
    int position, paused;
} MotionBenchCase;
static const MotionBenchCase motionBenchCases[] = {
    {"rest-1", 0,0,0,1, {4000,20000,200000},1,0},
    {"rest-100", 0,0,0,100, {4000,20000,200000},1,0},
    {"rest-1000", 0,0,0,1000, {4000,20000,200000},1,0},
    {"rest-accel-boundary", 0,0,0,400, {4000,20000,200000},1,0},
    {"long-cruise", 0,0,0,10000, {4000,20000,200000},1,0},
    {"moving-500", 0,1000,0,500, {4000,20000,200000},1,0},
    {"moving-1000", 0,1000,0,1000, {4000,20000,200000},1,0},
    {"moving-near-stop", 0,1000,0,70.71068, {4000,20000,200000},1,0},
    {"inherited-acceleration", 0,1000,20000,500, {4000,20000,200000},1,0},
    {"inherited-deceleration", 0,2000,-10000,500, {4000,20000,200000},1,0},
    {"reverse", 0,1000,10000,-100, {4000,20000,200000},1,0},
    {"inside-stop-distance", 0,3000,0,1, {4000,20000,200000},1,0},
    {"lowered-limits", 0,4000,20000,1000, {800,3000,30000},1,0},
    {"large-offset", 2000000000,0,0,2000000001, {4000,20000,200000},1,0},
    {"jerk-disabled", 0,1000,0,100, {4000,20000,0},1,0},
    {"velocity-transition", 0,1000,10000,-2000, {4000,20000,200000},0,0},
    {"pause", 0,1000,10000,10000, {4000,20000,200000},1,1},
    {"random-moving", 0,0,0,0, {4000,20000,200000},1,0},
    {"random-short-retarget", 0,0,0,0, {4000,20000,200000},1,0},
};
#define MOTION_BENCH_CASE_COUNT (sizeof(motionBenchCases)/sizeof(*motionBenchCases))
static uint32_t MotionBenchRandom(uint32_t *state) {
    *state = 1664525U * *state + 1013904223U;
    return *state;
}
static double MotionBenchTransition(double dv, MotionLimits l) {
    double tj = fmin(l.acceleration/l.jerk, sqrt(dv/l.jerk));
    return dv > 0 ? tj+dv/(l.jerk*tj) : 0;
}
static void MotionBenchInit(Motion *m, const MotionBenchCase *c, unsigned sample) {
    MotionBenchCase generated;
    if (c >= &motionBenchCases[MOTION_BENCH_CASE_COUNT-2]) {
        int shortLeg = c == &motionBenchCases[MOTION_BENCH_CASE_COUNT-1];
        uint32_t state = sample+12345;
        generated = *c;
        generated.v = (int)(MotionBenchRandom(&state)%12001)-6000;
        generated.a = (int)(MotionBenchRandom(&state)%60001)-30000;
        generated.limits.velocity = 100+MotionBenchRandom(&state)%6000;
        generated.limits.acceleration = 1000+MotionBenchRandom(&state)%30000;
        generated.limits.jerk = sample%11 ? 10000+MotionBenchRandom(&state)%300000 : 0;
        generated.target = (int)(MotionBenchRandom(&state)%60001)-30000;
        if (shortLeg) {
            /* Put the target between stopping distance and full-speed
             * distance AFTER acceleration neutralization. Every fixture
             * exercises a moving-start root, not an already-cheap cruise. */
            MotionLimits l = generated.limits;
            if (l.jerk == 0) l.jerk = 200000;
            generated.limits = l;
            double fraction = (.05 + (MotionBenchRandom(&state)%900)/1000.0);
            generated.v = fraction*l.velocity;
            double room = fmin(generated.v, l.velocity-generated.v);
            double maxA = fmin(l.acceleration, sqrt(2*l.jerk*room));
            generated.a = maxA*((int)(MotionBenchRandom(&state)%1801)-900)/1000;
            double t = fabs(generated.a)/l.jerk;
            double v = generated.v+generated.a*t/2;
            double p = generated.v*t+generated.a*t*t/3;
            double stop = v*MotionBenchTransition(v,l)/2;
            double full = (v+l.velocity)*MotionBenchTransition(l.velocity-v,l)/2 +
                          l.velocity*MotionBenchTransition(l.velocity,l)/2;
            fraction = (1+(MotionBenchRandom(&state)%999999))/1000000.0;
            generated.target = p+stop+fraction*(full-stop);
        }
        c = &generated;
    }
    MotionInit(m,c->p,c->v,c->a);
    MotionSetLimits(m,c->limits);
    if (c->position) MotionPosition(m,c->target);
    else MotionVelocity(m,c->target);
    MotionPause(m,c->paused);
}
/* Untimed invariants and digest, shared by QEMU and the physical CPU bench. */
static inline uint32_t MotionBenchAudit(const Motion *m, uint32_t *hash) {
    const unsigned char *bytes = (const unsigned char *)m;
    for (unsigned i = 0; i < sizeof(*m); ++i) *hash = (*hash^bytes[i])*16777619U;
    uint32_t failures = 0;
    for (int i = 0; i < m->count; ++i) {
        MotionSegment s = m->segment[i];
        double t = s.seconds;
        MotionSample next = i+1 == m->count ? m->end : m->segment[i+1].start;
        double p = s.start.p+s.start.v*t+s.start.a*t*t/2+s.jerk*t*t*t/6;
        double v = s.start.v+s.start.a*t+s.jerk*t*t/2;
        double a = s.start.a+s.jerk*t;
        if (!isfinite(p) || !isfinite(v) || !isfinite(a) ||
            fabs(p-next.p) > 1e-5 || fabs(v-next.v) > 1e-6 ||
            (m->limits.jerk > 0 &&
             (fabs(a-next.a) > 1e-6 || fabs(s.jerk) > m->limits.jerk*(1+1e-12))))
            ++failures;
    }
    return failures;
}
#endif
