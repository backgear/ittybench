/* Run unmodified stepper.c and sched.c against a deterministic board shim. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "autoconf.h"
#include "board/gpio.h"
#include "board/misc.h"
#include "basecmd.h"
#include "command.h"
#include "streams.h"

void semi_puts(const char *);
void semi_exit(int) __attribute__((noreturn));
__attribute__((__noinline__, externally_visible)) void mark_begin(void) { __asm__ volatile("" ::: "memory"); }
__attribute__((__noinline__, externally_visible)) void mark_end(void) { __asm__ volatile("" ::: "memory"); }
static void check(int ok) { if (!ok) { semi_puts("# mcu audit FAILED\n"); semi_exit(1); } }
uint8_t ctr_lookup_static_string(const char *str) { semi_puts("# shutdown: "); semi_puts(str); semi_puts("\n"); semi_exit(1); }

static volatile uint32_t pins[6];
static uint32_t now;
uint32_t timer_read_time(void) { return now; }
uint32_t timer_from_us(uint32_t us) { return us*72; }
uint8_t timer_is_before(uint32_t a, uint32_t b) { return (int32_t)(a-b)<0; }
void timer_kick(void) { }
struct gpio_out gpio_out_setup(uint32_t pin, uint32_t value) {
    check(pin < 6); pins[pin] = !!value;
    return (struct gpio_out){&pins[pin], 1};
}
void gpio_out_toggle_noirq(struct gpio_out g) { *g.regs ^= g.bit; }
void gpio_out_write(struct gpio_out g, uint32_t value) { *g.regs = !!value; }

/* OID storage and a fixed free-list replace configuration/protocol allocation.
 * Queue operations retain the upstream linked-list semantics. */
static void *oids[3];
static union move_slot { struct move_node node; char bytes[32]; } pool[2048];
static struct move_node *free_moves;
void *oid_alloc(uint8_t oid, void *type, uint16_t size) {
    (void)type; check(oid < 3 && !oids[oid]);
    return oids[oid] = calloc(1, size);
}
void *oid_lookup(uint8_t oid, void *type) { (void)type; check(oid < 3 && oids[oid]); return oids[oid]; }
void move_queue_setup(struct move_queue_head *q, int size) { check(size <= 32); q->first=q->last=NULL; }
void *move_alloc(void) { check(free_moves != NULL); struct move_node *p=free_moves; free_moves=p->next; return p; }
void move_free(void *p) { struct move_node *m=p; m->next=free_moves; free_moves=m; }
int move_queue_empty(struct move_queue_head *q) { return q->first == NULL; }
int move_queue_push(struct move_node *m, struct move_queue_head *q) {
    m->next=NULL; int empty=!q->first;
    if (q->first) q->last->next=m; else q->first=m;
    q->last=m; return empty;
}
struct move_node *move_queue_pop(struct move_queue_head *q) { struct move_node *m=q->first; q->first=m->next; return m; }

/* Inclusion exposes private state only for fixture setup and untimed audits.
 * Both source files are compiled unchanged from KLIPPER_ROOT. */
#include "stepper.c"
#include "sched.c"

static void setup(const struct stream *streams) {
    memset((void *)pins, 0, sizeof(pins)); now=0;
    periodic_timer.waketime=0; periodic_timer.next=&sentinel_timer;
    sentinel_timer.waketime=0x80000000;
    SchedStatus.timer_list=SchedStatus.last_insert=&periodic_timer;
    free_moves=NULL;
    for (unsigned i=0; i<2048; i++) move_free(&pool[i]);
    for (unsigned a=0; a<3; a++) {
        free(oids[a]); oids[a]=NULL;
        uint32_t cfg[]={a, a*2, a*2+1, BOTH_EDGE ? (uint32_t)-1 : 0, BOTH_EDGE ? 0 : 144};
        command_config_stepper(cfg);
        uint32_t reset[]={a, 72000000}; command_reset_step_clock(reset);
        const struct stream *st=&streams[a];
        for (unsigned i=0; i<st->count; i++) {
            const struct command *c=&st->cmd[i];
            if (c->tag == 2) { uint32_t args[]={a, c->interval}; command_set_next_step_dir(args); }
            else { uint32_t args[]={a, c->interval, c->count, c->add}; command_queue_step(args); }
        }
    }
}
static int active(void) {
    return ((struct stepper *)oids[0])->count || ((struct stepper *)oids[1])->count || ((struct stepper *)oids[2])->count;
}
/* Time jumps to the next timer; this is not an interrupt-latency simulation. */
static void run(void) {
    while (active()) {
        now=SchedStatus.timer_list->waketime;
        sched_timer_dispatch();
    }
}
static void audit(const struct stream *st) {
    unsigned seen[3]={0}, events=0;
    while (active()) {
        check(++events < 100000);
        now=SchedStatus.timer_list->waketime;
        uint32_t before[3]={pins[0], pins[2], pins[4]};
        sched_timer_dispatch();
        for (unsigned a=0; a<3; a++) {
            struct stepper *s=oids[a];
            if (!BOTH_EDGE && pins[2*a] != before[a] && !pins[2*a]) {
                check(seen[a] > 0 && now == st[a].ticks[seen[a]-1] + 144);
            }
            if (pins[2*a] != before[a] && (BOTH_EDGE || pins[2*a])) {
                unsigned i=seen[a]++;
                check(i < st[a].steps && now == st[a].ticks[i]);
                check((int32_t)(stepper_get_position(s)-POSITION_BIAS) == st[a].positions[i]);
            }
        }
    }
    for (unsigned a=0; a<3; a++) {
        struct stepper *s=oids[a];
        check(seen[a] == st[a].steps);
        check((int32_t)(stepper_get_position(s)-POSITION_BIAS) == st[a].final);
        check(move_queue_empty(&s->mq));
        if (!BOTH_EDGE) check(!pins[2*a]);
    }
    unsigned free_count=0;
    for (struct move_node *m=free_moves; m; m=m->next) check(++free_count <= 2048);
    check(free_count == 2048);
}
int main(void) {
    for (unsigned n=0; n<sizeof(streams)/sizeof(*streams); n++) {
        setup(streams[n]); audit(streams[n]);
        setup(streams[n]);
        char b[100]; snprintf(b, sizeof(b), "%s_dispatch 1\n", scenario_names[n]); semi_puts(b);
        mark_begin(); run(); mark_end();
        for (unsigned a=0; a<3; a++) check(!((struct stepper *)oids[a])->count);
    }
    semi_puts("# klipper mcu audits passed\n");
    return 0;
}
