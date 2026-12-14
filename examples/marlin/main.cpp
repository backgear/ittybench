#include "fixture.h"
#include "inputs.h"
#include "workloads/motion_paths.h"
#include "harness/device/markers.h"
extern "C" void semi_puts(const char *);
extern "C" __attribute__((noinline)) void mark_begin() { ITTY_BEGIN(); }
extern "C" __attribute__((noinline)) void mark_end() { ITTY_END(); }
Planner planner;
Stepper stepper;
Endstops endstops;
volatile uint32_t sink;
static unsigned checks;
static const char *names[] = {"long-cruise", "short-triangle", "xyz-e", "low-rate", "serpentine"};
static void number(uint32_t n) {
  char b[16], *p=b+sizeof(b); *--p=0;
  do { *--p='0'+n%10; n/=10; } while(n);
  semi_puts(p);
}
static void group(const char *what, int scenario, unsigned n) {
  semi_puts(what); semi_puts("-"); semi_puts(names[scenario]); semi_puts(" "); number(n); semi_puts("\n");
}
static void require(bool yes, const char *why) {
  ++checks;
  if (!yes) { semi_puts("# FAIL: "); semi_puts(why); semi_puts("\n"); extern void fail_exit(); fail_exit(); }
}
extern "C" void semi_exit(int);
void fail_exit() { semi_exit(1); }
static block_t serpentine_blocks[55];
static void make_block(block_t &b, int scenario, unsigned variant=0) {
  if(scenario==4) {
    memcpy(static_cast<void *>(&b),&serpentine_blocks[variant%55],sizeof(b));
    return;
  }
  b.reset();
  auto &in=runtime_inputs[scenario];
  b.step_event_count=in.events + variant%3;
  b.steps.x=b.step_event_count;
  b.steps.y=scenario==2 ? b.step_event_count*7/11 : b.step_event_count/3;
  b.steps.z=scenario==2 ? b.step_event_count*3/5 : 0;
  b.steps.e=b.step_event_count/8;
  b.direction_bits.bits=in.direction ^ (variant&1);
  b.steps_per_mm=80.0f;
  b.millimeters=b.step_event_count/b.steps_per_mm;
  b.acceleration=in.acceleration;
  b.acceleration_steps_per_s2=LROUND(b.acceleration*b.steps_per_mm);
  #if !S_CURVE_ACCELERATION
    b.acceleration_rate=double(b.acceleration_steps_per_s2)*16777216.0/STEPPER_TIMER_RATE;
  #endif
  b.nominal_rate=LROUND(in.speed*b.steps_per_mm);
  b.max_entry_speed_sqr=in.junction_sqr;
  b.flag.recalculate=true;
}
static void prepare_serpentine() {
  unsigned count=0;
  float px=0, py=0;
  int32_t previous[2]={};
  motion_paths::serpentine([&](float x, float y) {
    require(count<55,"shared path capacity");
    auto &b=serpentine_blocks[count++]; b.reset();
    int32_t next[2]={int32_t(LROUND(x*80)),int32_t(LROUND(y*80))};
    for(int axis=0;axis<2;++axis) {
      int32_t delta=next[axis]-previous[axis];
      b.steps[axis]=delta<0?-delta:delta;
      if(delta>=0) b.direction_bits.bits|=1U<<axis;
      previous[axis]=next[axis];
    }
    b.step_event_count=_MAX(b.steps.x,b.steps.y);
    b.millimeters=hypotf(x-px,y-py); px=x; py=y;
    b.steps_per_mm=b.step_event_count/b.millimeters;
    b.acceleration=runtime_inputs[4].acceleration;
    b.acceleration_steps_per_s2=LROUND(b.acceleration*b.steps_per_mm);
    #if !S_CURVE_ACCELERATION
      b.acceleration_rate=double(b.acceleration_steps_per_s2)*16777216.0/STEPPER_TIMER_RATE;
    #endif
    b.nominal_rate=LROUND(runtime_inputs[4].speed*b.steps_per_mm);
    // Prepared junction ceilings are inputs, not Marlin's junction-deviation calculation.
    b.max_entry_speed_sqr=runtime_inputs[4].junction_sqr;
    b.flag.recalculate=true;
  });
  require(count==55 && previous[0]==240 && previous[1]==-1440,"shared serpentine geometry");
}
static void profile_audit(const block_t &b) {
  require(b.accelerate_before<=b.decelerate_start && b.decelerate_start<=b.step_event_count,"profile boundaries");
  require(b.initial_rate>=Stepper::minimal_step_rate && b.final_rate>=Stepper::minimal_step_rate,"minimum rates");
}
static void planner_test(int scenario) {
  group("recalculate-12-blocks",scenario,4);
  for(unsigned repeat=0;repeat<4;++repeat) {
    Planner::block_buffer_tail=12;
    Planner::block_buffer_nonbusy=12;
    Planner::block_buffer_head=8;
    Stepper::current_block=nullptr;
    for(unsigned j=0;j<12;++j) make_block(Planner::block_buffer[(12+j)&15],scenario,j+repeat);
    mark_begin(); Planner::recalculate(0.0f); mark_end();
    for(unsigned j=0;j<12;++j) {
      auto &b=Planner::block_buffer[(12+j)&15];
      require(!b.flag.recalculate && isfinite(b.entry_speed_sqr),"lookahead finite/ready");
      require(b.entry_speed_sqr<=b.max_entry_speed_sqr+0.01f,"junction ceiling");
      if(j) {
        auto &p=Planner::block_buffer[(11+j)&15];
        require(b.entry_speed_sqr<=p.entry_speed_sqr+2*p.acceleration*p.millimeters+0.1f,"forward acceleration bound");
      }
      if(j<11) {
        auto &n=Planner::block_buffer[(13+j)&15];
        require(b.entry_speed_sqr<=n.entry_speed_sqr+2*b.acceleration*b.millimeters+0.1f,"reverse deceleration bound");
      }
      profile_audit(b); sink=b.final_rate;
    }
  }
  group("profile",scenario,4);
  for(unsigned j=0;j<4;++j) {
    block_t b;
    make_block(b,scenario,j);
    mark_begin(); Planner::calculate_trapezoid_for_block(&b,0.05f,0.05f); mark_end();
    profile_audit(b); sink=b.decelerate_start;
  }
}
static void queue_one(block_t &b, int scenario) {
  make_block(b,scenario);
  Planner::calculate_trapezoid_for_block(&b,0.05f,0.05f);
  b.flag.recalculate=false;
  memcpy(static_cast<void *>(&Planner::block_buffer[0]),&b,sizeof(b));
  Planner::block_buffer_tail=Planner::block_buffer_nonbusy=0;
  Planner::block_buffer_head=1;
  Planner::delay_before_delivering=0;
  Stepper::current_block=nullptr;
  Stepper::abort_current_block=false;
  Stepper::count_position=0;
  Stepper::last_direction_bits.bits=255; // Force a direction update at block fetch.
}
static void positions_audit(const block_t &b) {
  for(int i=0;i<4;++i) {
    int32_t expected=int32_t(b.steps[i])*(b.direction_bits[i]?1:-1);
    require(Stepper::count_position[i]==expected,"Bresenham endpoint");
    require(Stepper::delta_error[i]==-int32_t(b.step_event_count),"Bresenham residual");
  }
}
static void step_test(int scenario) {
  block_t b;
  queue_one(b,scenario);
  group("block-load",scenario,1);
  mark_begin(); auto interval=Stepper::block_phase_isr(); mark_end();
  require(interval>0 && Stepper::current_block,"block load");
  group("pulse",scenario,b.step_event_count);
  for(unsigned j=0;j<b.step_event_count;++j) {
    mark_begin(); Stepper::pulse_phase_isr(); mark_end();
    sink=Stepper::step_events_completed;
  }
  positions_audit(b);
  Stepper::block_phase_isr();
  require(!Stepper::current_block && !Planner::has_blocks_queued(),"block release");

  queue_one(b,scenario);
  Stepper::block_phase_isr();
  group("schedule",scenario,b.step_event_count);
  unsigned phases[3]={};
  for(unsigned j=0;j<b.step_event_count;++j) {
    Stepper::pulse_phase_isr();
    if(j+1<b.accelerate_before) ++phases[0];
    else if(j+1>=b.decelerate_start) ++phases[2];
    else ++phases[1];
    mark_begin(); interval=Stepper::block_phase_isr(); mark_end();
    require(interval>0 && interval<=HAL_TIMER_TYPE_MAX,"timer interval"); sink=interval;
  }
  positions_audit(b);
  require(!Stepper::current_block && !Planner::has_blocks_queued(),"scheduled block release");
  semi_puts("# phases "); semi_puts(names[scenario]);
  for(auto n:phases) { semi_puts(" "); number(n); } semi_puts("\n");
}
static void fill_serpentine(unsigned &next) {
  while(next<55 && Planner::movesplanned()<15) {
    make_block(Planner::block_buffer[Planner::block_buffer_head],4,next++);
    Planner::block_buffer_head=Planner::next_block_index(Planner::block_buffer_head);
    Planner::recalculate(0.0f);
  }
}
static void serpentine_test() {
  const int scenario=4;
  unsigned events=0;
  for(auto &b:serpentine_blocks) events+=b.step_event_count;
  // Stream every block through native lookahead. Retire one ready block whenever
  // the ring fills; this group measures planning, not execution of the old block.
  Planner::block_buffer_tail=Planner::block_buffer_head=Planner::block_buffer_nonbusy=12;
  Stepper::current_block=nullptr;
  unsigned next=0;
  semi_puts("stream-plan-serpentine 1\n");
  mark_begin();
  while(next<55) {
    fill_serpentine(next);
    Planner::release_current_block();
    Planner::block_buffer_nonbusy=Planner::block_buffer_tail;
  }
  mark_end();
  for(int schedule=0;schedule<2;++schedule) {
    Planner::block_buffer_tail=Planner::block_buffer_head=Planner::block_buffer_nonbusy=12;
    Planner::delay_before_delivering=0;
    Stepper::current_block=nullptr;
    Stepper::count_position=0;
    Stepper::last_direction_bits.bits=255;
    next=0; fill_serpentine(next);
    if(!schedule) { group("block-load",scenario,1); mark_begin(); }
    auto interval=Stepper::block_phase_isr();
    if(!schedule) mark_end();
    require(interval>0 && Stepper::current_block,"serpentine initial load");
    group(schedule?"schedule":"pulse",scenario,events);
    Vec<int32_t> expected; expected=0;
    unsigned emitted=0, blocks=0;
    while(Stepper::current_block) {
      auto *b=Stepper::current_block;
      for(int axis=0;axis<4;++axis)
        expected[axis]+=int32_t(b->steps[axis])*(b->direction_bits[axis]?1:-1);
      do {
        if(!schedule) mark_begin();
        Stepper::pulse_phase_isr();
        if(!schedule) mark_end();
        ++emitted;
        if(schedule) mark_begin();
        interval=Stepper::block_phase_isr();
        if(schedule) mark_end();
        require(interval>0 && interval<=HAL_TIMER_TYPE_MAX,"serpentine timer"); sink=interval;
      } while(Stepper::current_block==b);
      ++blocks;
      for(int axis=0;axis<4;++axis)
        require(Stepper::count_position[axis]==expected[axis],"serpentine block endpoint");
      fill_serpentine(next);
    }
    require(blocks==55 && emitted==events,"serpentine handoffs/events");
    require(!Planner::has_blocks_queued(),"serpentine queue drained");
    require(expected.x==240 && expected.y==-1440 && expected.z==0 && expected.e==0,"serpentine final position");
    semi_puts("# serpentine "); semi_puts(schedule?"schedule":"pulse");
    semi_puts(" blocks="); number(blocks); semi_puts(" events="); number(emitted);
    semi_puts(" endpoint-steps=240,-1440,0,0\n");
  }
}
static void timer_test() {
  semi_puts("timer-division 12\n");
  for(unsigned i=0;i<12;++i) {
    uint32_t rate=timer_inputs[i], result;
    mark_begin(); result=bench_timer(rate); mark_end();
    uint32_t expected=rate>Stepper::minimal_step_rate?STEPPER_TIMER_RATE/rate:HAL_TIMER_TYPE_MAX;
    require(result==expected,"timer division"); sink=result;
  }
}
static void bezier_test() {
  for(int down=0;down<2;++down) {
    int32_t v0=bezier_inputs[down], v1=bezier_inputs[1-down];
    uint32_t duration=bezier_duration, inv=UINT32_MAX/duration;
    semi_puts(down?"bezier-coeffs-down 1\n":"bezier-coeffs-up 1\n");
    mark_begin(); bench_coeffs(v0,v1,inv); mark_end();
    semi_puts(down?"bezier-eval-down 65\n":"bezier-eval-up 65\n");
    int32_t previous=v0;
    for(unsigned j=0;j<=64;++j) {
      uint32_t t=uint64_t(duration)*j/64;
      mark_begin(); int32_t v=bench_bezier(t); mark_end();
      double x=double(inv)*t/4294967296.0;
      double smooth=x*x*x*(10.0+x*(-15.0+6.0*x));
      double reference=double(v0)+(double(v1)-v0)*smooth;
      require(fabs(double(v)-reference)<=2.0,"fixed-point Bezier vs polynomial");
      require(down?v<=previous:v>=previous,"Bezier monotonicity");
      previous=v; sink=v;
    }
  }
}
int main() {
  prepare_serpentine();
  for(int scenario=0;scenario<4;++scenario) { planner_test(scenario); step_test(scenario); }
  planner_test(4); serpentine_test();
  timer_test(); bezier_test();
  semi_puts("# Marlin audits passed; checks="); number(checks); semi_puts("\n");
  return 0;
}
