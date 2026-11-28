/* Seed in integer arithmetic, refine only a normalized mantissa, then scale.
 * Normalization avoids overflowing x*x*x near DBL_MAX or losing subnormals.
 * The integer square-root core and signed-division rules are described in
 * H. S. Warren, Hacker's Delight, 2nd ed., chs. 10 and 11; see IntSqrt.c.
 * https://en.wikipedia.org/wiki/Methods_of_computing_square_roots
 * https://en.wikipedia.org/wiki/Cube_root#Numerical_methods
 */
#include "MotionRoots.h"
#include "IntSqrt.h"
#include <stdint.h>
#include <string.h>
#include <math.h>

static uint64_t Bits(double x) { uint64_t b; memcpy(&b, &x, sizeof(b)); return b; }
static double Value(uint64_t b) { double x; memcpy(&x, &b, sizeof(x)); return x; }
#define FRAC UINT64_C(0x000fffffffffffff)

double MotionSqrt(double x) {
    uint64_t b = Bits(x);
    unsigned exponent = (unsigned)((b >> 52) & 0x7ffU);
    if (x == 0) return x;
    if (b >> 63) return NAN;
    if (exponent == 0x7ffU) return x;
    if (!exponent) return MotionSqrt(x * 0x1p54) * 0x1p-27;
    int e = (int)exponent - 1023;
    unsigned odd = (unsigned)e & 1U;
    uint64_t mantissa = (b & FRAC) | (UINT64_C(1) << 52);
    uint32_t m = (uint32_t)(mantissa >> (22U - odd));
    uint32_t r = IntSqrt32(m);
    uint32_t root = (r << 16) + ((m - r*r) << 15)/(r + 1U);
    double seed = Value((UINT64_C(1023) << 52) | (((uint64_t)root << 21) & FRAC));
    double normalized = Value(((uint64_t)(1023U + odd) << 52) | (b & FRAC));
    double refined = 0.5 * (seed + normalized/seed);
    double scale = Value((uint64_t)((e - (int)odd)/2 + 1023) << 52);
    return refined * scale;
}

/* The moving-start solve reconstructs sqrt(peak) as peak*rsqrt(peak).
 * A directly seeded reciprocal avoids the square-root refinement's
 * soft-double divide. Keep libgcc's general IEEE divider untouched;
 * this helper exploits a normalized positive mantissa. */
double MotionReciprocalSqrt(double x) {
    uint64_t b = Bits(x);
    unsigned exponent = (unsigned)((b >> 52) & 0x7ffU);
    if ((b >> 63) || !exponent || exponent == 0x7ffU)
        return 1/MotionSqrt(x);
    int e = (int)exponent - 1023;
    unsigned odd = (unsigned)e & 1U;
    uint64_t mantissa = (b & FRAC) | (UINT64_C(1) << 52);
    uint32_t m = (uint32_t)(mantissa >> (22U - odd));
    uint32_t r = IntSqrt32(m);
    uint32_t root = (r << 16) + ((m - r*r) << 15)/(r + 1U);
    /* root is Q1.31 in [1,2). Integer division gives a Q2.30 reciprocal
     * seed with about 30 good bits. One inverse-root Newton step squares
     * the error, using multiplication rather than soft-double division. */
    uint32_t reciprocal = (uint32_t)((UINT64_C(1) << 61)/root);
    double seed = reciprocal*0x1p-30;
    double normalized = Value(((uint64_t)(1023U + odd) << 52) | (b & FRAC));
    double refined = seed*(1.5 - 0.5*normalized*seed*seed);
    double scale = Value((uint64_t)(1023 - (e - (int)odd)/2) << 52);
    return refined*scale;
}

static uint32_t MulQ30(uint32_t a, uint32_t b) { return (uint32_t)(((uint64_t)a*b) >> 30); }

double MotionCbrt(double x) {
    uint64_t b = Bits(x), sign = b & (UINT64_C(1) << 63);
    unsigned exponent = (unsigned)((b >> 52) & 0x7ffU);
    if (x == 0 || exponent == 0x7ffU) return x;
    if (!exponent) return MotionCbrt(x * 0x1p54) * 0x1p-18;
    b &= ~(UINT64_C(1) << 63);
    int e = (int)exponent - 1023;
    int k = (e + 3*342)/3 - 342; /* floor division, including negative e */
    unsigned rem = (unsigned)(e - 3*k);
    uint32_t f = ((uint32_t)(b >> 22) & 0x3fffffffU) | 0x40000000U;
    uint32_t t = f - 0x40000000U;
    /* Quadratic seed for f^(-1/3), f in [1,2), followed by two Q30
     * Newton steps. Integer unit only until the final double refinement. */
    uint32_t r = 1071796566U - MulQ30(318003818U, t) + MulQ30(99899862U, MulQ30(t, t));
    for (unsigned i = 0; i < 2; ++i) {
        int32_t err = (int32_t)(0x40000000U - MulQ30(f, MulQ30(MulQ30(r, r), r)));
        r += (int32_t)(((int64_t)(int32_t)r*err) >> 30)/3;
    }
    static const uint32_t factor[3] = {0x40000000U, 1352829926U, 1704458901U};
    uint32_t c = MulQ30(MulQ30(f, MulQ30(r, r)), factor[rem]);
    if (c < 0x40000000U) c = 0x40000000U;
    double seed = Value((UINT64_C(1023) << 52) | ((uint64_t)(c & 0x3fffffffU) << 22));
    double normalized = Value(((uint64_t)(1023U + rem) << 52) | (b & FRAC));
    double refined = seed - (seed*seed*seed - normalized)/(3*seed*seed);
    double scale = Value((uint64_t)(k + 1023) << 52);
    return Value(Bits(refined * scale) | sign);
}
