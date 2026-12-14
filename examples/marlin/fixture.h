// Run Marlin's arithmetic without Arduino, peripherals, or the rest of the firmware.
#pragma once
#include <stdint.h>
#include <math.h>
#include <stddef.h>
#include <string.h>
#include "core/macros.h"
#include "HAL/shared/math_32bit.h"

#define CPU_32_BIT 1
#define HAS_STANDARD_MOTION 1
#define HAS_EXTRUDERS 1
#define HAS_X_STEP 1
#define HAS_Y_STEP 1
#define HAS_Z_STEP 1
#define HAS_E0_STEP 1
#define HAS_REAL_X 1
#define HAS_REAL_Y 1
#define HAS_REAL_Z 1
#define MULTISTEPPING_LIMIT 1
#define MAIN_AXIS_MAP(F) F(X) F(Y) F(Z)
#define E_TERN_(...)
#define AXIS_DRIVER_TYPE_X(...) 0
#define AXIS_DRIVER_TYPE_Y(...) 0
#define AXIS_DRIVER_TYPE_Z(...) 0
#define hal_timer_t uint32_t
#define HAL_TIMER_TYPE_MAX hal_timer_t(UINT16_MAX)
#define STEPPER_TIMER_RATE 2000000
#define STEP_MULTIPLY(A,B) MultiU32X24toH32(A,B)
#define STEP_STATE_X true
#define STEP_STATE_Y true
#define STEP_STATE_Z true
#define STEP_STATE_E true
// GPIO writes are deliberately absent. Position updates in PULSE_START remain live.
#define X_STEP_WRITE(...) ((void)0)
#define Y_STEP_WRITE(...) ((void)0)
#define Z_STEP_WRITE(...) ((void)0)
#define E_STEP_WRITE(...) ((void)0)
#define _APPLY_STEP(AXIS, STATE, ALWAYS) AXIS##_STEP_WRITE(STATE)

enum AxisEnum { X_AXIS, Y_AXIS, Z_AXIS, E_AXIS };
template<class T> constexpr T sq(T a) { return a * a; }

template<class T> struct Vec {
  union { struct { T x, y, z, e; }; struct { T X, Y, Z, E; }; struct { T a, b, c, unused; }; T v[4]; };
  T &operator[](int i) { return v[i]; }
  const T &operator[](int i) const { return v[i]; }
  Vec &operator=(T n) { for (auto &a : v) a = n; return *this; }
  Vec operator<<(int n) const { Vec r; for (int i=0;i<4;++i) r[i]=v[i]<<n; return r; }
  Vec<int32_t> asInt32() const { Vec<int32_t> r; for (int i=0;i<4;++i) r[i]=v[i]; return r; }
};
// The selected XYZ + E configuration uses one-byte axis flags.
// Adapt the vector and axis-bit interfaces; block_t itself comes from Marlin.
struct AxisFlags {
  union { uint8_t bits; struct { bool x:1, y:1, z:1, e:1; }; };
  void set(int i) { bits |= 1U << i; }
  bool test(int i) const { return bits & (1U << i); }
};
struct AxisBits {
  union {
    uint8_t bits;
    struct { bool x:1, y:1, z:1, e:1, rx:1, ry:1, rz:1; };
    struct { bool X:1, Y:1, Z:1, E:1, RX:1, RY:1, RZ:1; };
  };
  void reset() { bits = 0; }
  bool operator!=(AxisBits b) const { return bits != b.bits; }
  bool operator[](int i) const { return bits & (1U << i); }
};
using abce_ulong_t = Vec<uint32_t>;
using abce_long_t = Vec<int32_t>;
#include "block.inc"

struct Planner {
  inline static block_t block_buffer[16];
  inline static volatile uint8_t block_buffer_head, block_buffer_tail, block_buffer_nonbusy;
  inline static uint8_t delay_before_delivering;
  static uint8_t next_block_index(uint8_t i) { return (i + 1) & 15; }
  static uint8_t prev_block_index(uint8_t i) { return (i - 1) & 15; }
  static void reverse_pass(float);
  static void recalculate_trapezoids(float);
  __attribute__((noinline,noclone)) static void recalculate(float);
  static uint8_t movesplanned() { return (block_buffer_head - block_buffer_tail) & 15; }
  static bool has_blocks_queued() { return block_buffer_head != block_buffer_tail; }
  #include "planner-helpers.inc"
  static block_t *get_current_block();
  __attribute__((noinline,noclone)) static void calculate_trapezoid_for_block(block_t *, float, float);
  __attribute__((noinline,noclone)) static bool reverse_pass_kernel(block_t *, const block_t *, float);
  __attribute__((noinline,noclone)) static void forward_pass_kernel(const block_t *, block_t *);
};
extern Planner planner;
struct Stepper {
  static constexpr uint32_t minimal_step_rate = STEPPER_TIMER_RATE / HAL_TIMER_TYPE_MAX;
  inline static block_t *current_block;
  inline static bool abort_current_block, bezier_2nd_half;
  inline static uint32_t step_events_completed, step_event_count, advance_divisor, accelerate_before, decelerate_start;
  inline static uint32_t acceleration_time, deceleration_time, ticks_nominal, acc_step_rate;
  static constexpr uint8_t steps_per_isr = 1;
  static constexpr uint8_t oversampling_factor = 0;
  static constexpr uint8_t stepper_extruder = 0, last_moved_extruder = 0;
  inline static Vec<int32_t> delta_error, advance_dividend, count_position;
  inline static Vec<int8_t> count_direction;
  inline static AxisBits last_direction_bits, axis_did_move;
  inline static int32_t bezier_A, bezier_B, bezier_C, bezier_F;
  inline static uint32_t bezier_AV;
  static bool is_block_busy(const block_t *b) { return current_block == b; }
  #include "stepper-helpers.inc"
  FORCE_INLINE static void _calc_bezier_curve_coeffs(int32_t, int32_t, uint32_t);
  FORCE_INLINE static int32_t _eval_bezier_curve(uint32_t);
  static hal_timer_t calc_timer_interval(uint32_t);
  static hal_timer_t calc_multistep_timer_interval(uint32_t);
  static void set_axis_moved_for_current_block();
  static void calc_nonlinear_e(uint32_t) {}
  static void _set_position(const Vec<int32_t> &p) { count_position = p; }
  static void set_directions(AxisBits bits) {
    last_direction_bits = bits;
    for (int i=0;i<4;++i) count_direction[i] = bits[i] ? 1 : -1;
  }
  __attribute__((noinline,noclone)) static void pulse_phase_isr();
  __attribute__((noinline,noclone)) static hal_timer_t block_phase_isr();
};
extern Stepper stepper;
struct Endstops { void update() {} };
extern Endstops endstops;
extern "C" int32_t bench_bezier(uint32_t);
extern "C" void bench_coeffs(int32_t, int32_t, uint32_t);
extern "C" uint32_t bench_timer(uint32_t);
