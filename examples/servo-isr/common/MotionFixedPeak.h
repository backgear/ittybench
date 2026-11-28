#ifndef MOTION_FIXED_PEAK_H
#define MOTION_FIXED_PEAK_H
#include <stdint.h>
/* Experimental positive moving-start peak solver. Velocity/distance are Q24.8,
 * time Q16.16. Integer A/J. Not a complete fixed-point trajectory backend.
 * Caller bounds V<=32767, A<=1e6, J<=1e9, distance<2^24 and verifies the real
 * distance before accepting. These bounds keep every intermediate in uint64. */
static uint32_t MotionIntegerSqrt(uint64_t n) {
    uint64_t root = 0, bit = (uint64_t)1 << 62;
    while (bit > n) bit >>= 2;
    while (bit) {
        if (n >= root+bit) { n -= root+bit; root = (root >> 1)+bit; }
        else root >>= 1;
        bit >>= 2;
    }
    return (uint32_t)root;
}
typedef struct {
    uint64_t recipA, recipJ, ramp, threshold;
} MotionFixedContext;
static uint64_t MotionFixedTime(uint32_t dv, const MotionFixedContext *c) {
    if (dv <= c->threshold)
        return 2*(uint64_t)MotionIntegerSqrt(((uint64_t)dv*c->recipJ) >> 16);
    return (((uint64_t)dv*c->recipA) >> 32)+c->ramp;
}
static uint64_t MotionFixedDistance(uint32_t initial, uint32_t peak,
                                    const MotionFixedContext *c) {
    return (((uint64_t)initial+peak)*MotionFixedTime(peak-initial,c) +
            (uint64_t)peak*MotionFixedTime(peak,c)) >> 17;
}
static uint32_t MotionFixedPeak(uint32_t initial, uint32_t limit,
                                uint32_t distance, uint32_t a, uint32_t j) {
    /* Cache Q40 reciprocals once. Repeated software uint64 divisions were
     * expensive; these products stay below 2^63 at the documented V bound.
     * Truncation is checked by the caller against the floating distance. */
    MotionFixedContext c = {
        ((uint64_t)1 << 40)/a, ((uint64_t)1 << 40)/j,
        ((uint64_t)a << 16)/j, (uint64_t)a*a*256/j
    };
    uint32_t lo = initial, hi = limit;
    /* Leave 1/4 count for time/input quantization. A final floating distance
     * check, outside this solver, decides whether to accept or fall back. */
    uint32_t target = distance > 64 ? distance-64 : 0;
    if (MotionFixedDistance(initial,initial,&c) > target) return initial;
    for (int i = 0; i < 32 && hi-lo > 1; ++i) {
        uint32_t mid = lo+(hi-lo)/2;
        uint64_t d = MotionFixedDistance(initial,mid,&c);
        if (d > target) hi = mid;
        else {
            lo = mid;
            if (target-d <= 64) break;
        }
    }
    return lo;
}
#endif
