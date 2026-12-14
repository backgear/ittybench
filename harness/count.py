"""Count executed instructions, and estimate a Cortex-M3 cycle band, for each
region between mark_begin()/mark_end() in a qemu '-d exec,nochain'
one-insn-per-tb trace.

  count.py ELF TRACE SEMIHOST_OUT [--ws N] > result.json

Region names come, in order, from the program's semihosting stdout: one
"name [count]" line per group of regions.

The cycle band:
qemu has no timing model, so each executed instruction gets a [lo, hi]
cycle cost, plus a single "est" point inside it (see P_EST below), from the Cortex-M3 instruction timing table (ARM DDI 0337,
"Cortex-M3 instruction set summary"). The trace supplies what a static
count can't: whether each branch was taken (the next PC isn't the next
instruction), and which instructions sit in an IT block. What stays a
range:
  - UDIV/SDIV  2..12   early exit depends on operand values (not traced)
  - UMULL etc  3..5    likewise
  - LDR/STR    1..2    1 when pipelined behind another load/store single
  - refill P   1..3    pipeline refill after a taken branch or PC write
  - IT         0..1    may fold into the previous instruction
  - in an IT block, a failed-condition instruction costs 1 (lo end)
  - literal-pool loads from flash add 0..ws on the upper end

Flash wait states (--ws N; F103 @72 MHz: 2, L152 @32 MHz: 1, 0 = run from
RAM) are modeled, not banded. Flash is read in 64-bit lines into a
two-line prefetch buffer (F103 RM0008 "Prefetch buffer"; L1 with ACC64
and PRFTEN set). An instruction in a buffered line costs nothing extra.
Using a line starts the fetch of the next line in the background, which
takes ws+1 cycles. A sequential instruction waits only for whatever
remains of that time. A jump to a line not in the buffer stalls ws
cycles (the 1-cycle fetch is already in the instruction cost). The model
clock advances by the lo cost, so these stalls are an upper estimate,
and the same stall is added to both ends of the band.

Calibrate against DWT CYCCNT on a board before trusting absolute numbers.
"""
import argparse
from functools import lru_cache
import bisect, collections, hashlib, json, re, struct, subprocess, sys
from pathlib import Path
# Runners use Python isolated mode; load only our adjacent model modules.
sys.path.insert(0, str(Path(__file__).resolve().parent))

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('elf')
parser.add_argument('log')
parser.add_argument('out')
parser.add_argument('--ws', type=int, choices=range(8), default=None,
                    help='modeled flash wait states; defaults: M3=2, F411=3')
parser.add_argument('--export-model', help='write instruction cost tables for the fast QEMU plugin')
parser.add_argument('--binary', help='read aggregated regions from the fast QEMU plugin')
parser.add_argument('--pc-trace', help='little-endian uint32 PC stream from counter_plugin trace=')
parser.add_argument('--division-trace', type=Path, help='M7 division operands; defaults to PC_TRACE.divs when present')
parser.add_argument('--flamegraph', help='write interactive instruction-level modeled-cycle HTML')
parser.add_argument('--instruction-log', type=Path, help='write per-instruction estimates for one sample as JSONL')
parser.add_argument('--instruction-sample', type=int, default=0, help='zero-based input for --instruction-log')
parser.add_argument('--call-events', type=Path, help='write modeled function-entry timestamps for one sample')
parser.add_argument('--event-bands', action='store_true', help='include cumulative low/high costs in call events')
parser.add_argument('--event-symbol', action='append', default=[], help='symbol, address, or NAME=SYMBOL+OFFSET to timestamp')
parser.add_argument('--event-sample', type=int, default=0, help='zero-based marked sample to timestamp')
parser.add_argument('--m3-sram-fetch', action='store_true',
                    help='replay the historical one-cycle-per-SRAM-word experiment')
parser.add_argument('--cpu', choices=('m3', 'm4f', 'm7'), default='m3',
                    help='M3, approximate STM32F411/M4F, or STM32H723/M7 model')
args = parser.parse_args()
if (args.flamegraph or args.instruction_log) and args.binary:
    parser.error('--flamegraph and --instruction-log need a PC trace, not aggregated regions')
if args.instruction_sample < 0:
    parser.error('--instruction-sample must be nonnegative')
if args.division_trace and (args.cpu != 'm7' or args.binary):
    parser.error('--division-trace requires M7 PC/text replay, not --binary')
if args.event_sample < 0:
    parser.error('--event-sample must be nonnegative')
if args.call_events and (args.binary or args.export_model):
    parser.error('--call-events requires a replay trace')
if args.m3_sram_fetch and (args.cpu != 'm3' or args.export_model or args.binary):
    parser.error('--m3-sram-fetch is a replay-only M3 experiment, not a plugin model')
instruction_rows = []
if args.flamegraph:
    from flamegraph import FlameGraph
elf, log, out = args.elf, args.log, args.out
F411 = args.cpu == 'm4f'
M7 = args.cpu == 'm7'
MODERN = F411 or M7
WS = args.ws if args.ws is not None else (3 if MODERN else 2)
from f411 import FetchModel, fp_cost, literal_address, NO_LITERAL
if M7:
    from m7 import (FetchModel, fp_cost, cost as m7_cost, SCALE, register_info,
                    DIVISION_MEANS, division_key, division_cost)
else:
    SCALE = 1                                    # plugin cost units per cycle
from m3 import FetchModel as M3FetchModel, is_sram
if args.m3_sram_fetch:
    from m3 import HistoricalFetchModel
    fetch_model = HistoricalFetchModel(WS)
else:
    fetch_model = FetchModel(WS) if MODERN else M3FetchModel(WS)

nm = subprocess.run(["arm-none-eabi-nm", "-n", elf], capture_output=True, text=True, check=True).stdout
syms = sorted((int(a, 16) & ~1, n) for a, t, n in (l.split() for l in nm.splitlines() if len(l.split()) == 3) if t in "tTW")
addr = {n: a for a, n in syms}
B, E = addr["mark_begin"], addr["mark_end"]
starts = [a for a, _ in syms]
event_pcs = {}
if args.call_events:
    for expression in ['mark_begin', 'mark_end', *args.event_symbol]:
        name, labeled, location = expression.partition('=')
        if not labeled:
            location = name
        symbol, separator, offset = location.partition('+')
        try:
            address = int(symbol, 0) if symbol.startswith('0x') else addr[symbol]
            event_pcs[address + (int(offset, 0) if separator else 0)] = name
        except (KeyError, ValueError):
            parser.error(f'invalid event symbol: {expression}')
call_events = []
# PC -> (mnemonic, operands, size) from the disassembly
dis = subprocess.run(["arm-none-eabi-objdump", "-d", elf], capture_output=True, text=True, check=True).stdout
insn_re = re.compile(r"^\s*([0-9a-f]+):\t([0-9a-f]{4}(?: [0-9a-f]{4})?)\s*\t(\S+)\s*(.*)$")
insns = {}
for line in dis.splitlines():
    m = insn_re.match(line)
    if m: insns[int(m.group(1), 16)] = (m.group(3), m.group(4), len(m.group(2).replace(" ", "")) // 2)

CONDS = "eq ne cs hs cc lo mi pl vs vc hi ls ge lt gt le al".split()
CBRANCH = {"b" + c for c in CONDS}
P = (2, 4) if M7 else (1, 3)                    # approximate pipeline refill
LINE = 8                                         # flash fetch line, bytes

@lru_cache(maxsize=None)
def base(mn):
    return mn.split(".")[0]                      # drop .w / .n

def regs(ops):
    m = re.search(r"\{([^}]*)\}", ops)
    if not m: return 0, False
    n, pc = 0, False
    for part in m.group(1).split(","):
        part = part.strip()
        if "-" in part:
            a, b = (int(x.strip()[1:]) for x in part.split("-")); n += b - a + 1
        else:
            n += 1; pc |= part == "pc"
    return n, pc

def writes_pc(ops):
    return ops.split(",")[0].strip() == "pc"

# Point estimate ("est"): one fixed choice inside each range, so a chart can
# show a single cycle-shaped line. UDIV/SDIV 6, UMULL/SMULL 4, UMLAL/SMLAL
# 5, refill 2, IT 1, literal loads pay the wait states, IT-block
# instructions are assumed to execute. Same rules before and after a
# change, so ratios stay fair; absolute values need a DWT check.
P_EST = 3 if M7 else 2

@lru_cache(maxsize=None)
def cost(mn, ops, taken, prev_ls, in_it):
    """(lo, est, hi) cycles for one executed instruction."""
    if M7:
        return m7_cost(mn, ops, taken, prev_ls, in_it)
    b = base(mn)
    if in_it and len(b) > 2 and b[-2:] in CONDS:  # popgt -> pop, bleq -> bl
        b = b[:-2]
    if MODERN:
        fp = fp_cost(mn, ops)
        if fp is not None:
            return fp
        if b in ('mla', 'mls', 'umull', 'smull', 'umlal', 'smlal'):
            return (1, 1, 2)
    if b in ("b", "bl", "bx", "blx") or b in CBRANCH or b in ("cbz", "cbnz"):
        return (1 + P[0], 1 + P_EST, 1 + P[1]) if taken else (1, 1, 1)
    if b in ("tbb", "tbh"): return (2 + P[0], 2 + P_EST, 2 + P[1])
    if b.startswith("it"): return (0, 1, 1)
    if b in ("udiv", "sdiv"): lo, est, hi = 2, 6, 12
    elif b in ("umull", "smull"): lo, est, hi = 3, 4, 5
    elif b in ("umlal", "smlal"): lo, est, hi = 4, 5, 7
    elif b in ("mla", "mls"): lo = est = hi = 2
    elif b in ("ldrd", "strd"): lo = est = hi = 3
    elif b in ("push", "pop") or b.startswith(("ldm", "stm")):
        n, pc = regs(ops); lo = est = hi = 1 + n
        if pc: lo, est, hi = lo + P[0], est + P_EST, hi + P[1]
    elif b.startswith(("ldr", "str")):
        lo = est = (1 if prev_ls else 2); hi = 2
        if b.startswith("ldr") and ("[pc" in ops or re.search(r"<[^>]*>$", ops)):
            if not MODERN:
                est += WS; hi += WS              # F411 literal reads use the D cache
        if b.startswith("ldr") and writes_pc(ops): lo, est, hi = lo + P[0], est + P_EST, hi + P[1]
    else:
        lo = est = hi = 1
        if writes_pc(ops) and not b.startswith(("cmp", "cmn", "tst", "teq")):
            lo, est, hi = lo + P[0], est + P_EST, hi + P[1]
    if in_it and not taken: lo = 1               # condition may have failed: 1 cycle
    return lo, est, hi

@lru_cache(maxsize=None)
def is_single_ls(mn):
    b = base(mn)
    if len(b) > 4 and b[-2:] in CONDS: b = b[:-2]
    return b.startswith(("ldr", "str")) and b not in ("ldrd", "strd") and not b.startswith(("ldm", "stm"))

# Decode once per distinct instruction, not once per executed PC. Python and
# the plugin use identical table indices: taken << 2 | context << 1 | in_it.
# Context is previous LS for M3/M4, a load-address dependency for M7.
from flamegraph import is_call
Instruction = collections.namedtuple('Instruction',
    'pc size symbol symbol_id single_ls it_length begin_symbol literal costs is_call label fetch_lines register_info')
decoded = {}
for pc, (mn, ops, size) in insns.items():
    symbol_id = bisect.bisect_right(starts, pc) - 1
    symbol = syms[symbol_id][1]
    costs = tuple(cost(mn, ops, taken, ls, it)
                  for taken in (False, True) for ls in (False, True) for it in (False, True))
    literal = literal_address(mn, ops)
    if not MODERN and WS and mn.startswith('ldr') and is_sram(literal):
        # The legacy cost table includes literal flash waits; SRAM is not flash.
        costs = tuple((lo, est-WS, hi-WS) for lo, est, hi in costs)
    decoded[pc] = Instruction(pc, size, symbol, symbol_id, int(is_single_ls(mn)),
                              len(base(mn))-1 if base(mn).startswith('it') else 0,
                              symbol == 'mark_begin', literal, costs,
                              is_call(mn), f'0x{pc:08x}: {mn} {ops}',
                              tuple(range(pc & ~7, ((pc + size - 1) & ~7) + 1, LINE)),
                              register_info(mn, ops) if M7 else (0, 0, 0, 0, 0))

if args.export_model:
    with open(args.export_model, 'wb') as model:
        model.write(struct.pack('<8I', 0x51424d35, WS, B, E, len(syms), len(decoded),
                                2 if M7 else int(F411), len(DIVISION_MEANS) if M7 else 0))
        for instruction in sorted(decoded.values()):
            fields = [instruction.pc, instruction.size, instruction.symbol_id,
                      instruction.single_ls, instruction.it_length, instruction.begin_symbol,
                      instruction.literal, *instruction.register_info,
                      *(v for band in instruction.costs for v in band)]
            scaled = [v * SCALE for v in fields[12:]]  # M7: 1/16 cycles
            assert all(v == int(v) for v in scaled)
            model.write(struct.pack('<36I', *fields[:12], *map(int, scaled)))
        if M7:
            for key in sorted(DIVISION_MEANS):
                model.write(struct.pack('<4I', key, *(int(v*SCALE) for v in division_cost(key))))
    sys.exit(0)

with open(out) as output:
    lines = [l.strip() for l in output if l.strip() and not l.startswith('#')]
if 'FAULT' in lines:
    parser.error('benchmark entered the fault handler')
names = [l.split() for l in lines]
if args.flamegraph:
    group_sizes = [int(p[1]) for p in names] if all(len(p) > 1 for p in names) else None
    if group_sizes is not None and any(n <= 0 for n in group_sizes):
        parser.error('region counts must be positive')
    flame = FlameGraph(group_sizes)
def trace_pcs():
    if args.pc_trace:
        with open(args.pc_trace, 'rb') as stream:
            while chunk := stream.read(4 * 65536):
                if len(chunk) % 4:
                    parser.error('truncated PC trace')
                yield from struct.unpack('<'+'I'*(len(chunk)//4), chunk)
    elif not args.binary:
        from qemu_trace import instruction_pcs
        with open(log) as stream:
            yield from instruction_pcs(stream)

division_path = args.division_trace
if division_path is None and args.pc_trace:
    candidate = Path(args.pc_trace + '.divs')
    if candidate.exists():
        division_path = candidate

if division_path is not None and not division_path.is_file():
    parser.error(f'division operand trace not found: {division_path}')

def division_events():
    with division_path.open('rb') as stream:
        while chunk := stream.read(12*4096):
            if len(chunk) % 12:
                parser.error('truncated division operands')
            yield from struct.iter_unpack('<III', chunk)

if M7 and not args.binary and division_path is None and any(i.register_info[2] for i in decoded.values()):
    print('M7: no division operands; using fallback costs (recollect PC_TRACE.divs for operand timing)', file=sys.stderr)

def replay():
    # Keep streaming state local. Assembly parsing and cost selection are already
    # decoded; the loop only follows control flow and updates dynamic model state.
    lookup = decoded.get
    memory = fetch_model.access
    add_flame = flame.add_decoded if args.flamegraph else None
    begin, end = B, E
    regions = []
    cur, inbegin, pending = None, False, None
    prev_ls, it_left, previous_load = 0, 0, 0
    operands = division_events() if M7 and division_path is not None else None
    previous_operands = None
    event_cycles = event_lo = event_hi = 0
    for pc in trace_pcs():
        instruction = lookup(pc)
        if instruction is None:
            parser.error(f'trace contains PC missing from disassembly: 0x{pc:x}')
        current_operands = None
        if operands is not None and instruction.register_info[2]:
            event = next(operands, None)
            if event is None or event[0] != pc:
                parser.error(f'division operands do not match PC 0x{pc:x}')
            current_operands = event[1:]
        if pending is not None:                  # settle the previous instruction
            previous, reg = pending
            ppc, size = previous.pc, previous.size
            in_it = it_left > 0
            load_use = bool(previous_load & previous.register_info[0]) if M7 else False
            context = int(load_use) if M7 else prev_ls
            index = ((pc != ppc + size) << 2) | (context << 1) | in_it
            lo, est, hi = previous.costs[index]
            div_key = None
            if M7 and previous.register_info[2] and previous_operands is not None:
                div_key = division_key(previous.register_info[2] == 2, *previous_operands)
                lo, est, hi = division_cost(div_key, in_it)
            if MODERN:
                stall, stats = memory(ppc, size, previous.literal)
            else:
                stall, stats = memory(ppc, size, previous.single_ls)
                fetch_model.advance(lo)
            if reg is not None:
                reg[1] += lo + stall; reg[2] += hi + stall
                reg[4] += stall - stats[4]; reg[5] += est + stall
                if args.call_events:
                    event_cycles += est + stall
                    event_lo += lo + stall
                    event_hi += hi + stall
                if args.instruction_log and len(regions) == args.instruction_sample:
                    instruction_rows.append(dict(kind='instruction', pc=ppc, size=size,
                        symbol=previous.symbol, offset=ppc-starts[previous.symbol_id],
                        disassembly=previous.label, cycles=reg[5]-est-stall,
                        estimated=est+stall, low=lo+stall, high=hi+stall,
                        base_estimated=est, base_low=lo, base_high=hi,
                        memory_stall=stall, memory_stats=list(stats),
                        nonsequential_next=bool(index & 4), previous_ls=bool(prev_ls),
                        load_use=load_use, in_it=bool(in_it),
                        division_operands=previous_operands, division_bucket=div_key,
                        division_calibrated=div_key in DIVISION_MEANS if M7 else False))
                if memory is not None:
                    for i, value in enumerate(stats): reg[6][i] += value
                if add_flame is not None:
                    add_flame(len(regions), previous, instruction, est + stall)
            prev_ls = previous.single_ls
            previous_load = previous.register_info[1]
            if in_it: it_left -= 1
            if previous.it_length: it_left = previous.it_length
        previous_operands = current_operands
        if args.call_events and len(regions) == args.event_sample and pc in event_pcs:
            if pc == begin:
                event_cycles = event_lo = event_hi = 0
            if cur is not None or pc == begin:
                event = dict(name=event_pcs[pc], cycles=event_cycles)
                if args.event_bands:
                    event.update(cycles_lo=event_lo, cycles_hi=event_hi)
                call_events.append(event)
        if pc == begin:
            if args.instruction_log and len(regions) == args.instruction_sample:
                instruction_rows.append(dict(kind='begin', pc=pc, cycles=0,
                                             estimated=0, low=0, high=0, size=instruction.size,
                                             symbol=instruction.symbol, offset=0,
                                             disassembly=instruction.label))
            cur, inbegin = None, True
            pending = (instruction, None); continue
        if inbegin:
            if instruction.begin_symbol: pending = (instruction, None); continue
            inbegin = False
            # Match binary aggregation's cycle-number types for byte-identical JSON.
            cur = [0, 0.0, 0.0, collections.Counter(), 0.0, 0.0, [0]*5]
        if pc == end and cur is not None:
            if args.instruction_log and len(regions) == args.instruction_sample:
                instruction_rows.append(dict(kind='end', pc=pc, cycles=cur[5],
                                             estimated=0, low=0, high=0, size=instruction.size,
                                             symbol=instruction.symbol, offset=0,
                                             disassembly=instruction.label))
            regions.append(cur); cur = None
            pending = (instruction, None); continue
        if cur is not None:
            cur[0] += 1; cur[3][instruction.symbol] += 1
        pending = (instruction, cur)
    if operands is not None and next(operands, None) is not None:
        parser.error('unconsumed division operands')
    return regions, cur


regions, cur = ([], None) if args.binary else replay()

if args.binary:
    with open(args.binary, 'rb') as binary:
        header = binary.read(12)
        if header != struct.pack('<3I', 0x51424335, len(syms), 1):
            parser.error('incomplete or incompatible plugin result')
        width = (10+len(syms))*8
        while data := binary.read(width):
            if len(data) != width:
                parser.error('truncated plugin region')
            v = struct.unpack('<'+'Q'*(10+len(syms)), data)
            profile = collections.Counter()
            for (_, name), n in zip(syms, v[10:]):
                profile[name] += n
            regions.append([v[0], v[1] / SCALE, v[3] / SCALE, profile, v[4] / SCALE,
                            v[2] / SCALE, list(v[5:10])])

if args.call_events:
    if not call_events or call_events[-1]['name'] != 'mark_end':
        parser.error('missing completed call-event sample (requires a replay trace)')
    args.call_events.write_text(json.dumps(dict(sample=args.event_sample,
        functions=args.event_symbol, events=call_events), indent=2) + '\n')

if cur is not None or not regions or not names:
    parser.error('missing or incomplete marked benchmark regions')
uniform = len(regions) // len(names)
expected = sum(int(p[1]) if len(p) > 1 else uniform for p in names)
if expected != len(regions):
    parser.error(f'expected {expected} regions, found {len(regions)}')
res, at = {}, 0
for parts in names:
    name = parts[0]; per = int(parts[1]) if len(parts) > 1 else uniform
    if per <= 0 or name in res:
        parser.error('region counts must be positive and group names unique')
    r = regions[at:at + per]; at += per
    p = collections.Counter()
    for q in r: p.update(q[3])
    n = [x[0] for x in r]; lo = [x[1] for x in r]; hi = [x[2] for x in r]
    res[name] = {"min": min(n), "max": max(n), "mean": sum(n) / len(n), "n": len(r),
                 "cycles": {"ws": WS, "min_lo": min(lo), "max_hi": max(hi),
                            "mean_lo": sum(lo) / len(r), "mean_hi": sum(hi) / len(r),
                            "mean_est": sum(x[5] for x in r) / len(r),
                            "mean_flash_stall": sum(x[4] for x in r) / len(r)},
                 "series": [[x[0], x[1], x[5], x[2]] for x in r],   # insns, lo, est, hi
                 "profile": dict(sorted(((k, v) for k, v in p.items() if v),
                                        key=lambda item: (-item[1], item[0]))[:12])}
    if not MODERN:
        res[name]['cycles']['model'] = ('cortex-m3-sram-fetch-experiment' if args.m3_sram_fetch
                                         else 'cortex-m3-system-fetch-v1')
        res[name]['cycles']['mean_sram_fetch_cycles'] = sum(x[6][4] for x in r) / len(r)
    if M7:
        res[name]['cycles']['division_mode'] = 'operands' if args.binary or division_path is not None else 'fallback'
    if MODERN:
        res[name]['cycles']['model'] = 'stm32h7-dependency-v4' if M7 else 'stm32f411-estimate-v1'
        for i, label in enumerate(('icache_hits', 'icache_misses', 'dcache_hits',
                                   'dcache_misses', 'sram_fetch_cycles')):
            res[name]['cycles']['mean_' + label] = sum(x[6][i] for x in r) / len(r)
if args.instruction_log:
    if not instruction_rows or instruction_rows[-1]['kind'] != 'end':
        parser.error('missing completed --instruction-sample')
    with args.instruction_log.open('w') as stream:
        stream.write(json.dumps(dict(kind='metadata', sample=args.instruction_sample,
            elf=str(Path(elf).resolve()), elf_sha256=hashlib.sha256(Path(elf).read_bytes()).hexdigest(),
            cpu=args.cpu, ws=WS, semantics='charged instructions; begin-marker body excluded',
            memory_stats_fields=['icache_hits', 'icache_misses', 'dcache_hits',
                                 'dcache_misses', 'sram_fetch_cycles'],
            model_code_sha256={name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                               for name in ('count.py', 'm3.py', 'f411.py', 'm7.py', 'qemu_trace.py')}))+'\n')
        for index, row in enumerate(instruction_rows):
            stream.write(json.dumps(dict(index=index, **row))+'\n')
if args.flamegraph:
    flame.write(args.flamegraph, names, res, elf, WS, cpu=args.cpu)
json.dump(res, sys.stdout, indent=1)
