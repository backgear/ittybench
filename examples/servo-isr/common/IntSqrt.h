#ifndef INT_SQRT_H
#define INT_SQRT_H
/*
 * Exact integer square roots, floor(sqrt(x)), for a Cortex-M3: no FPU,
 * but a hardware 32-bit divide (UDIV, 2-12 cycles) and 32x32->64
 * multiply (UMULL). Neither function loops over bits or calls a 64-bit
 * divide, which a textbook Newton isqrt starting from x does on every
 * iteration.
 *
 * Fixed-point roots need no float conversion: a Q8 value v stands for
 * v/256, and sqrt(v/256)*256 = sqrt(256*v), so its Q8 root is
 * IntSqrt64((uint64_t)v << 8). Likewise Q16: IntSqrt64(v << 16).
 *
 * The result is never above the true root, so a bound built from it
 * (RLS's |p12| <= sqrt(p11)*sqrt(p22)) can only come out tighter.
 *
 * Simulated and exhaustively host-tested, not yet bench-validated for
 * cycle count on real hardware.
 *
 * Further reading: see IntSqrt.c.
 */
#include <stdint.h>

uint32_t IntSqrt32(uint32_t x);
uint32_t IntSqrt64(uint64_t x);

#endif
