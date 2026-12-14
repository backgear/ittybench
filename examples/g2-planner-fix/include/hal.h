// Host-only boundary for the planner experiment. No board headers enter this build.
#pragma once
#define STEPPER_H_ONCE
#define XIO_H_ONCE
#define REPORT_H_ONCE
#define CONTROLLER_H_ONCE
#define SPINDLE_H_ONCE
#define HOT_DATA
#define HOT_FUNC
#define RX_BUFFER_SIZE 512
#include "MotateTimers.h"
namespace Motate { enum { kDebug1_PinNumber, kDebug2_PinNumber, kDebug3_PinNumber }; }
template<int> struct OutputPin {};
enum spDirection { SPINDLE_OFF, SPINDLE_CW, SPINDLE_CCW };
#include "g2core.h"
#include "planner.h"
#include "kinematics.h"
struct HostPrep { struct { float corrected_steps; } mot[MOTORS]; };
extern HostPrep st_pre;
bool st_runtime_isbusy();
void st_request_forward_plan();
void st_prep_null();
void st_prep_command(mpBuf_t *);
void st_prep_dwell(float);
stat_t st_prep_line(float, float, float[], float[], float);
stat_t st_prep_line(const float[], const float[], float[], float[], float);
void stepper_reset();
void rpt_exception(stat_t, const char *);
void xio_writeline(const char *);
enum { SR_REQUEST_TIMED_FULL, SR_REQUEST_TIMED, SR_REQUEST_IMMEDIATE, SR_REQUEST_IMMEDIATE_FULL };
void sr_request_status_report(int);
void qr_request_queue_report(int);
