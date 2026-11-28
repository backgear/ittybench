/*
 * Seeded-Newton integer square root. See IntSqrt.h for the contract.
 *
 * Every root here reduces to one core: floor(sqrt(M)) for M normalized
 * into [2^30, 2^32). Normalizing first is what makes Newton cheap. The
 * root of such an M always lies in [2^15, 2^16), so a straight line gets
 * within 3% of it, and two Newton steps r = (r + M/r)/2 square that error
 * twice (3% -> 4e-4 -> 1e-7) using the hardware UDIV. A single +-1 check
 * with UMULL then makes the answer the exact floor. Starting Newton at x
 * instead, as the textbook form does, spends ~log2(x)/2 iterations just
 * halving r before quadratic convergence begins.
 *
 * Normalization shifts left by an even count (a CLZ), so the root shifts
 * back by half of it. For 64-bit inputs, the top 32 bits give a 16-bit
 * root; the remainder M - r^2 gives ~15 more bits with one more UDIV,
 * using r + rem/(2r+2), which never overshoots sqrt(r^2 + rem) because
 * rem <= 2r. A short upward step then lands on the exact floor.
 *
 * Checked on the host: IntSqrtNorm over all 3.2e9 inputs in [2^30, 2^32),
 * IntSqrt64 against a 128-bit reference on 8e7 inputs including every
 * r^2 - 1, r^2, r^2 + 1 pattern. The qemu instruction counts are in
 * tools/qemu_bench/.
 *
 * Further reading:
 *  - Integer square root, Newton's method form and its convergence:
 *    https://en.wikipedia.org/wiki/Integer_square_root
 *  - Seeding Newton from a linear fit after range reduction:
 *    https://en.wikipedia.org/wiki/Methods_of_computing_square_roots
 *  - H. S. Warren, Hacker's Delight, 2nd ed., ch. 11-1 "Integer Square
 *    Root" (Newton with a leading-zeros-based first guess).
 *  - H. Cohen, A Course in Computational Algebraic Number Theory,
 *    Algorithm 1.7.1 "Integer Square Root".
 */
#include "IntSqrt.h"

/* floor(sqrt(M)) for M in [2^30, 2^32). Line fit: sqrt(t) ~ 0.6865 +
 * 0.343 t on t = M/2^30 in [1, 4), within 3%; 22495 = 0.6865 * 2^15,
 * 22479 = 0.343 * 2^16. */
static uint32_t IntSqrtNorm(uint32_t m) {
  uint32_t r = 22495u + (((m >> 16) * 22479u) >> 15);
  r = (r + m / r) >> 1;
  r = (r + m / r) >> 1;
  if ((uint64_t)r * r > m) r--;
  else if ((uint64_t)(r + 1) * (r + 1) <= m) r++;
  return r;
}

uint32_t IntSqrt32(uint32_t x) {
  if (x == 0) return 0;
  int s = __builtin_clz(x) & ~1;
  return IntSqrtNorm(x << s) >> (s / 2);
}

uint32_t IntSqrt64(uint64_t x) {
  if ((x >> 32) == 0) return IntSqrt32((uint32_t)x);
  int s = __builtin_clzll(x) & ~1;
  uint32_t m = (uint32_t)((x << s) >> 32);
  uint32_t r = IntSqrtNorm(m);
  uint32_t rem = m - r * r;                      /* <= 2r < 2^17 */
  uint32_t root = (r << 16) + (rem << 15) / (r + 1);
  uint32_t y = root >> (s / 2);
  while (y != UINT32_MAX && (uint64_t)(y + 1) * (y + 1) <= x) y++;
  return y;
}
