#ifndef MOTION_PROFILE_H
#define MOTION_PROFILE_H
#include <stdint.h>
/* Experimental DWT instrumentation. Inclusive times; never enabled in normal
 * firmware. ChangeVelocity includes its Append calls. Reset outside timing. */
#if defined(MOTION_PROFILE) && !defined(MOTION_VARIANT_BUILD)
extern volatile uint32_t motionProfileCycles[7];
#define MP_START(name) uint32_t name = *(volatile uint32_t *)0xe0001004
#define MP_END(index, name) (motionProfileCycles[index] += *(volatile uint32_t *)0xe0001004-(name))
#else
#define MP_START(name) ((void)0)
#define MP_END(index, name) ((void)0)
#endif
#endif
