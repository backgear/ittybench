/* Keep the QEMU markers unchanged unless building the on-device fixture. */
#ifndef ITTY_MARKERS_H
#define ITTY_MARKERS_H
#ifdef ITTY_DEVICE
#define main benchmark_main
#ifdef __cplusplus
extern "C" {
int benchmark_main(void);
#endif
void device_begin(void);
void device_end(void);
#ifdef __cplusplus
}
#endif
#define ITTY_BEGIN() device_begin()
#define ITTY_END() device_end()
#else
#define ITTY_BEGIN() __asm__ volatile("" ::: "memory")
#define ITTY_END() __asm__ volatile("" ::: "memory")
#endif
#endif
