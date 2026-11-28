/* Exercise the real motion ISR without booting the firmware or starting tasks. */
#include <string.h>
#include "Ramps.h"

extern void semi_puts(const char *);
extern void semi_exit(int) __attribute__((noreturn));
extern uint16_t servoCycles, servoCyclesCounter;
GPIO_TypeDef benchGPIO[3];
BenchDWT benchDWT;
BenchCoreDebug benchCoreDebug;
static TIM_TypeDef counters[SCALES_COUNT];
static TIM_HandleTypeDef timers[SCALES_COUNT];
static rampsHandler_t state;

__attribute__((noinline)) void mark_begin(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((noinline)) void mark_end(void) { __asm__ volatile("" ::: "memory"); }

#define CHECK(test) do { if (!(test)) { semi_puts("# FAIL: " #test "\n"); semi_exit(1); } } while (0)

static void reset(void) {
    memset(&state, 0, sizeof state);
    memset(counters, 0, sizeof counters);
    servoCycles = 1;
    servoCyclesCounter = 0;
    state.servoPreviousDirection = 1;
    state.shared.servo.maxSpeed = 720;
    state.shared.servo.acceleration = 1000;
    for (int i = 0; i < SCALES_COUNT; ++i) {
        timers[i].Instance = &counters[i];
        state.shared.scales[i].timerHandle = &timers[i];
        state.shared.scales[i].syncRatioNum = 1;
        state.shared.scales[i].syncRatioDen = 3;
    }
}

static void tick(void) {
    /* DWT stays zero. Seed the previous timestamp to give the ISR a 1 ms
     * interval at its hardcoded 100 MHz, without measuring time through DWT. */
    state.shared.executionIntervalCurrent = 0u - 100000u;
    mark_begin();
    SynchroRefreshTimerIsr(&state);
    mark_end();
}

int main(void) {
    reset();
    semi_puts("disabled 64\n");
    for (int i = 0; i < 64; ++i) tick();
    CHECK(state.shared.servo.desiredSteps == 0);
    CHECK(state.shared.servo.currentSteps == 0);
    CHECK(state.shared.executionCycles == 0);

    reset();
    state.shared.fastData.servoMode = 1;
    state.shared.scales[0].syncEnable = 1;
    semi_puts("fractional-sync 64\n");
    for (int i = 1; i <= 64; ++i) {
        counters[0].CNT = i;
        tick();
        CHECK(state.shared.servo.desiredSteps == (uint32_t)i / 3);
        CHECK(state.shared.servo.currentSteps == (uint32_t)i / 3);
        CHECK(state.scalesSyncDeltaPos[0].error == i % 3);
    }

    reset();
    state.shared.fastData.servoMode = 1;
    state.shared.servo.stepsToGo = 1000;
    state.shared.servo.indexSpeed = 40;
    semi_puts("index-accelerate-cap 64\n");
    for (int i = 1; i <= 64; ++i) {
        tick();
        CHECK(state.shared.servo.currentSpeed == (float)(i < 40 ? i : 40));
    }
    CHECK(state.shared.servo.desiredSteps > 0);
    CHECK(state.shared.servo.stepsToGo == 1000 - (int32_t)state.shared.servo.desiredSteps);

    reset();
    state.shared.fastData.servoMode = 2;
    state.shared.servo.jogSpeed = -40;
    semi_puts("negative-jog 64\n");
    for (int i = 1; i <= 64; ++i) {
        tick();
        CHECK(state.shared.servo.currentSpeed == -(float)(i < 40 ? i : 40));
    }
    CHECK((int32_t)state.shared.servo.desiredSteps < 0);
    state.shared.servo.jogSpeed = 0;
    semi_puts("jog-stop 64\n");
    for (int i = 0; i < 64; ++i) tick();
    CHECK(state.shared.servo.currentSpeed == 0);
    semi_puts("# motion audits passed (not a physical safety test)\n");
    return 0;
}
