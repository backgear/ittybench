/* Measure Klipper's host C pipeline on Arm, not Python planning on an MCU. */
#include <math.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "itersolve.h"
#include "trapq.h"
#include "stepcompress.h"
#include "msgblock.h"
#include "planned.h"

void semi_puts(const char *);
void semi_exit(int) __attribute__((noreturn));
struct stepper_kinematics *cartesian_stepper_alloc(char axis);
__attribute__((noinline, externally_visible)) void mark_begin(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((noinline, externally_visible)) void mark_end(void) { __asm__ volatile("" ::: "memory"); }
static void check(int ok) { if (!ok) { semi_puts("# host audit FAILED\n"); semi_exit(1); } }
void errorf(const char *fmt, ...) {
    char b[256]; va_list ap; va_start(ap, fmt); vsnprintf(b, sizeof(b), fmt, ap); va_end(ap);
    semi_puts("# error: "); semi_puts(b); semi_puts("\n"); check(0);
}
static void group(const char *name, const char *phase) {
    char b[100]; snprintf(b, sizeof(b), "%s_%s 1\n", name, phase); semi_puts(b);
}
/* Decode the actual message payload, including sign extension of add. */
static uint32_t vlq(uint8_t **pp, uint8_t *end) {
    check(*pp < end);
    uint8_t c = *(*pp)++;
    uint32_t v = c & 0x7f;
    if ((c & 0x60) == 0x60) v |= -0x20u;
    while (c & 0x80) { check(*pp < end); c = *(*pp)++; v = (v << 7) | (c & 0x7f); }
    return v;
}
int main(void) {
    for (unsigned n=0; n<sizeof(scenarios)/sizeof(*scenarios); n++) {
        const struct scenario *s = &scenarios[n];
        struct trapq *tq = trapq_alloc();
        struct list_head messages[3];
        struct stepcompress *sc[3];
        struct stepper_kinematics *sk[3];
        for (unsigned a=0; a<3; a++) {
            list_init(&messages[a]);
            sc[a] = stepcompress_alloc(&messages[a]);
            stepcompress_fill(sc[a], a, 36, 1, 2);
            stepcompress_set_time(sc[a], 0., 72000000.);
            check(!stepcompress_reset(sc[a], 72000000));
            sk[a] = cartesian_stepper_alloc("xyz"[a]);
            check(sk[a] != NULL);
            itersolve_set_trapq(sk[a], tq, .0125);
            itersolve_set_position(sk[a], 0., 0., 0.);
        }
        group(s->name, "trapq");
        mark_begin();
        for (unsigned i=0; i<s->count; i++) {
            const double *p=s->moves[i].p;
            trapq_append(tq, p[0], p[1], p[2], p[3], p[4], p[5], p[6],
                         p[7], p[8], p[9], p[10], p[11], p[12]);
        }
        trapq_check_sentinels(tq);
        mark_end();
        group(s->name, "itersolve");
        int ret=0;
        mark_begin();
        for (unsigned a=0; a<3; a++) ret |= itersolve_generate_steps(sk[a], sc[a], s->end_time);
        mark_end();
        check(!ret);
        group(s->name, "compress_flush");
        mark_begin();
        for (unsigned a=0; a<3; a++) ret |= stepcompress_flush(sc[a], UINT64_MAX);
        mark_end();
        check(!ret);
        char b[160];
        snprintf(b, sizeof(b), "# SCENARIO %u %s\n", n, s->name); semi_puts(b);
        for (unsigned a=0; a<3; a++) {
            // History validates signed positions and total steps, including reversals.
            struct pull_history_steps history[512];
            int count=stepcompress_extract_old(sc[a], history, 512, 0, UINT64_MAX);
            check(count < 512);
            unsigned total=0;
            for (int h=0; h<count; h++) total += abs(history[h].step_count);
            check(total == s->steps[a]);
            check(stepcompress_find_past_position(sc[a], UINT64_MAX) == s->final[a]);
            check(fabs(itersolve_get_commanded_pos(sk[a]) - s->final[a]*.0125) < 1e-8);
            snprintf(b, sizeof(b), "# EXPECT %u %u %u %d\n", n, a, total, s->final[a]); semi_puts(b);
            while (!list_empty(&messages[a])) {
                struct queue_message *qm=list_first_entry(&messages[a], struct queue_message, node);
                uint8_t *p=qm->msg, *end=p+qm->len;
                uint32_t tag=vlq(&p, end), oid=vlq(&p, end), v[3]={0};
                check(oid == a && (tag == 1 || tag == 2));
                unsigned fields=tag == 1 ? 3 : 1;
                for (unsigned j=0; j<fields; j++) v[j]=vlq(&p, end);
                check(p == end);
                snprintf(b, sizeof(b), "# CMD %u %u %lu %lu %lu %ld\n", n, a,
                         (unsigned long)tag, (unsigned long)v[0], (unsigned long)v[1], (long)(int32_t)v[2]);
                semi_puts(b);
                list_del(&qm->node); message_free(qm);
            }
            stepcompress_free(sc[a]); free(sk[a]);
        }
        trapq_free(tq);
    }
    semi_puts("# klipper host audits passed\n");
    return 0;
}
