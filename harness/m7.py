"""H750/H723 Cortex-M7 cached-code estimate.

See docs/cycle_model_comparison.md.

Each executed instruction falls into one cost class. A class's point
estimate is the mean single-stepped CYCCNT delta measured on H750/H723 after
subtracting the 11-cycle breakpoint overhead, times MARGIN, rounded to a
sixteenth of a cycle. Means, not medians, so bimodal classes (predicted vs.
mispredicted branches) retain their slow mode in the training totals.
harness/device/m7_fit.py recomputes MEANS from a step report.

Classes split only on facts the replay already has: taken vs. fall-through,
load-address dependencies, register count, PC in a list, f32 vs. f64. H723 drDRO and
Bezier captures supply measured FP32 means. Only unobserved FP32 classes
still use the FP64 fallback (F32_FACTOR). Integer division uses signedness
and two-bit operand-magnitude buckets when runtime operands are available;
unmeasured buckets and old PC-only traces keep the original division mean.
Short and wide integer multiplies have separate measured means.
"""
import math
import re

from f411 import NO_LITERAL

CONDS = 'eq ne cs hs cc lo mi pl vs vc hi ls ge lt gt le al'.split()
SCALE = 16         # plugin cost units per cycle; keep counter_plugin.c in step
MARGIN = 1.02      # deliberate overestimate on top of the in-sample means

# Mean cycles per class from build/cyccnt-step-h750-report (m7_fit.py).
# List classes are means above a fixed base (see classify). Classes with no
# hardware visits keep the v2 median, marked "unmeasured". FP32 means come
# from build/h723-calibration-03, recomputed by device/f32_fit.py.
MEANS = {
    'alu':                   1.058,   # 1295 visits
    'alu.slow':              1.766,   # 64 visits
    'branch.fallthrough':    1.178,   # 213 visits
    'branch.taken':          1.973,   # 222 visits
    'call.taken':            3.078,   # 116 visits
    'div':                   11.868,  # 53 visits
    # FP32: H723 drDRO/Bezier, median across three resets per dynamic visit.
    # Keep the H750 mov/status means: those classes also occur in FP64 code.
    'fp.add.f32':            1.000,   # 40 visits
    'fp.cmpe.f32':           4.241,   # 54 visits
    'fp.cvt.f32':            2.161,   # 31 visits
    'fp.div.f32':            15.368,  # 19 visits
    'fp.fma.f32':            5.533,   # 15 visits
    'fp.ldr.f32':            1.402,   # 127 visits
    'fp.mul.f32':            1.625,   # 48 visits
    'fp.sel.f32':            1.000,   # 7 visits
    'fp.str.f32':            1.028,   # 71 visits
    'fp.add.f64':            2.301,   # 83 visits
    'fp.cmp.f64':            6.188,   # 80 visits
    'fp.cmpe.f64':           5.555,   # 119 visits
    'fp.cvt.f64':            1.000,   # 4 visits
    'fp.div.f64':            30.364,  # 44 visits
    'fp.fma.f64':            9.857,   # 35 visits
    'fp.ldr.f64':            2.776,   # 156 visits
    'fp.mov.f32':            1.885,   # 26 visits
    'fp.mov.f64':            1.939,   # 214 visits
    'fp.mul.f64':            5.741,   # 135 visits
    'fp.nmul.f64':           8.000,   # 5 visits
    'fp.sel.f64':            1.778,   # 9 visits
    'fp.sign.f64':           2.031,   # 64 visits
    'fp.status.f32':         1.362,   # 199 visits
    'fp.str.f64':            1.295,   # 61 visits
    'fplist.pop':            0.588,   # 17 visits
    'fplist.push':           0.118,   # 17 visits
    'indirect':              4.167,   # 18 visits
    'it':                    1.000,   # 33 visits
    'ldr':                   1.000,   # 110 visits
    'ldr.pc':                7.000,   # 2 visits
    'ldrd':                  1.087,   # 23 visits
    'list':                  0.349,   # 129 visits
    'list.pc':               3.667,   # 75 visits
    'mul.short':             1.738,   # 145 H750/H723 visits; excludes MULS
    'mul.long':              2.000,   # 30 H750 UMULL visits
    'muls':                  1.000,   # 15 visits
    'str':                   1.011,   # 349 visits
    'table':                 5.0,     # unmeasured; v2 value
}

# (lo, hi) per class; hi is raised to the point estimate when needed.
BANDS = {
    'branch.fallthrough': (1, 1), 'branch.taken': (1, 5), 'call.taken': (1, 5),
    'indirect': (4, 5), 'table': (4, 6), 'it': (0, 1), 'div': (2, 13),
    'muls': (1, 2), 'mul.short': (1, 4), 'mul.long': (1, 5), 'list': (0, 0), 'list.pc': (0, 7),
    'fplist.push': (0, 0), 'fplist.pop': (0, 0), 'ldrd': (1, 2),
    'ldr': (1, 2), 'ldr.pc': (4, 6), 'str': (1, 2),
    'alu': (1, 2), 'alu.slow': (1, 2),
}

# (mnemonic prefixes, class, f64 band, f32 band)
FP = [
    (('vdiv', 'vsqrt'), 'fp.div', (30, 32), (6, 20)),
    (('vfma', 'vfms', 'vfnma', 'vfnms', 'vmla', 'vmls', 'vnmla', 'vnmls'),
     'fp.fma', (6, 14), (3, 7)),
    (('vnmul',), 'fp.nmul', (6, 9), (3, 5)),
    (('vmul',), 'fp.mul', (4, 8), (1, 4)),
    (('vcmpe',), 'fp.cmpe', (3, 8), (1, 8)),
    (('vcmp',), 'fp.cmp', (3, 8), (3, 8)),
    (('vadd', 'vsub'), 'fp.add', (1, 5), (1, 5)),
    (('vabs', 'vneg'), 'fp.sign', (1, 3), (1, 3)),
    (('vsel', 'vmaxnm', 'vminnm'), 'fp.sel', (1, 3), (1, 3)),
    (('vmov',), 'fp.mov', (1, 4), (1, 4)),
    (('vcvt',), 'fp.cvt', (1, 3), (1, 3)),
    (('vmrs', 'vmsr'), 'fp.status', (1, 2), (1, 2)),
    (('vldr',), 'fp.ldr', (1, 4), (1, 4)),
    (('vstr',), 'fp.str', (1, 2), (1, 2)),
]
# Fallback only for unmeasured precision variants (e.g. fp.nmul.f32).
F32_FACTOR = {'fp.div': 0.5, 'fp.fma': 0.5, 'fp.nmul': 0.5, 'fp.mul': 0.5}
for _, key, f64, f32 in FP:
    BANDS[key + '.f64'], BANDS[key + '.f32'] = f64, f32
MUL = ('mul', 'mla', 'mls', 'umull', 'smull', 'umlal', 'smlal')


# Filled from matched hardware/QEMU division observations, not PC/site IDs.
DIVISION_MEANS = {
    33: 5.000,     # unsigned: magnitude buckets 1 / 1; 11 visits
    456: 9.000,    # unsigned: 14 / 8; 2 visits
    488: 11.250,   # unsigned: 15 / 8; 8 visits
    520: 12.116,   # unsigned: 16 / 8; 43 visits
    1025: 8.000,   # signed: 0 / 1; 43 visits
    1057: 4.000,   # signed: 1 / 1; 1 visit
    1326: 4.000,   # signed: 9 / 14; 2 visits
    1454: 4.000,   # signed: 13 / 14; 4 visits
    1486: 5.000,   # signed: 14 / 14; 3 visits
}


def division_key(signed, numerator, denominator):
    """Two-bit magnitude buckets, keeping signed and unsigned division apart."""
    def magnitude(value):
        value &= 0xffffffff
        if signed and value & 0x80000000:
            value -= 1 << 32
        return abs(value)
    n = (magnitude(numerator).bit_length() + 1) // 2
    d = (magnitude(denominator).bit_length() + 1) // 2
    return (int(signed) << 10) | (n << 5) | d


def division_cost(key, in_it=False):
    estimate = quantize(DIVISION_MEANS.get(key, MEANS['div']) * MARGIN)
    return (1 if in_it else 2), estimate, max(13, estimate)


def register_info(mn, ops):
    """Address inputs, scalar-load destination, divide kind/numerator/divisor.

    Only a loaded GPR used as the next load's address causes the load-use
    surcharge. Merely following a store or an independent load does not.
    """
    aliases = {'sl': 10, 'fp': 11, 'ip': 12, 'sp': 13, 'lr': 14, 'pc': 15}
    def number(name):
        return aliases[name] if name in aliases else int(name[1:])
    clean = re.sub(r'<[^>]*>', '', ops.split('@')[0])
    registers = re.findall(r'\b(?:r(?:1[0-5]|[0-9])|sl|fp|ip|sp|lr|pc)\b', clean)
    b = _base(mn)
    address, destination = 0, 0
    if b.startswith('ldr') and not b.startswith(('ldrd', 'ldrexd')) and registers:
        destination = 0 if number(registers[0]) == 15 else 1 << number(registers[0])
        # Include post-index registers as address inputs too.
        address_text = clean[clean.index('['):] if '[' in clean else ''
        for reg in re.findall(r'\b(?:r(?:1[0-5]|[0-9])|sl|fp|ip|sp|lr|pc)\b', address_text):
            address |= 1 << number(reg)
    kind = 1 if b.startswith('udiv') else 2 if b.startswith('sdiv') else 0
    if kind:
        if len(registers) != 3:
            raise ValueError('unrecognized divide operands: ' + ops)
        return address, destination, kind, number(registers[1]), number(registers[2])
    return address, destination, 0, 0, 0


def _base(mn):
    return mn.split('.')[0]


def _f64(mn, ops):
    return '.f64' in mn or bool(re.search(r'\bd\d+', ops))


def _gpr_list(ops):
    m = re.search(r'\{([^}]*)\}', ops)
    n, pc = 0, False
    for part in (m.group(1).split(',') if m else ()):
        part = part.strip()
        if '-' in part:
            a, b = (int(x.strip()[1:]) for x in part.split('-'))
            n += b - a + 1
        else:
            n += 1
            pc |= part == 'pc'
    return n, pc


def _fp_words(ops):
    m = re.search(r'\{([sd])(\d+)(?:-\1(\d+))?\}', ops.replace(' ', ''))
    if not m:
        raise ValueError('unrecognized FP register list: ' + ops)
    n = int(m[3] or m[2]) - int(m[2]) + 1
    return n * (2 if m[1] == 'd' else 1)


def classify(mn, ops, taken, load_use, in_it):
    """(class, base, extra hi) for one executed instruction.

    The point estimate is base + MEANS[class]; list classes use base for
    the register-count term and extra hi for the slow end of the band.
    """
    b = _base(mn)
    if in_it and len(b) > 2 and b[-2:] in CONDS:   # popgt -> pop, bleq -> bl
        b = b[:-2]
    if b.startswith(('vpush', 'vstm')):
        words = _fp_words(ops)
        return 'fplist.push', math.ceil(3 * words / 4), words + 1 - math.ceil(3 * words / 4)
    if b.startswith(('vpop', 'vldm')):
        words = _fp_words(ops)
        return 'fplist.pop', math.ceil(words / 2), words + 1 - math.ceil(words / 2)
    for prefixes, key, _, _ in FP:
        if b.startswith(prefixes):
            return key + ('.f64' if _f64(mn, ops) else '.f32'), 0, 0
    writes_pc = ops.split(',')[0].strip() == 'pc'
    if b in ('bx', 'blx') and not ops.lstrip()[:1].isdigit():
        return 'indirect', 0, 0
    if b in ('b', 'bl', 'blx', 'cbz', 'cbnz') or (b[:1] == 'b' and b[1:] in CONDS):
        if not taken:
            return 'branch.fallthrough', 0, 0
        return ('call.taken' if b in ('bl', 'blx') else 'branch.taken'), 0, 0
    if b in ('tbb', 'tbh'):
        return 'table', 0, 0
    if b.startswith('it'):
        return 'it', 0, 0
    if b in ('udiv', 'sdiv'):
        return 'div', 0, 0
    if b == 'muls':
        return 'muls', 0, 0
    if b.startswith(('umull', 'smull', 'umlal', 'smlal', 'smlsld', 'umaal')):
        return 'mul.long', 0, 0
    if b in MUL or re.fullmatch(r'sm(ul|la)[a-z]*', b):
        return 'mul.short', 0, 0
    if b in ('push', 'pop') or b.startswith(('ldm', 'stm')):
        n, pc = _gpr_list(ops)
        half = math.ceil(n / 2)                     # two registers per beat
        return ('list.pc', half, 0) if pc else ('list', half, n - half)
    if b in ('ldrd', 'strd'):
        return 'ldrd', 0, 0
    if b.startswith('ldr'):
        if writes_pc:
            return 'ldr.pc', 0, 0
        # The caller supplies a decoded address dependency, not previous LS.
        return 'ldr', int(bool(load_use)), 0
    if b.startswith('str'):
        return 'str', 0, 0
    if writes_pc and not b.startswith(('cmp', 'cmn', 'tst', 'teq')):
        return 'indirect', 0, 0
    if b in ('movw', 'movt', 'clz'):
        return 'alu.slow', 0, 0
    return 'alu', 0, 0


def mean(key):
    if key in MEANS:
        return MEANS[key]
    family, _, precision = key.rpartition('.')
    factor = F32_FACTOR.get(family, 1)
    if precision == 'f32' and family + '.f64' in MEANS:
        return MEANS[family + '.f64'] * factor
    if precision == 'f64' and family + '.f32' in MEANS:
        return MEANS[family + '.f32'] / factor
    raise KeyError('no mean for cost class ' + key)


def quantize(value):
    return math.floor(value * SCALE + 0.5) / SCALE


def cost(mn, ops, taken, load_use, in_it):
    """Static core band; division_cost replaces its divide fallback at runtime.

    load_use means the previous scalar load supplies this load's address,
    not merely that the previous instruction touches memory.
    """
    key, base, extra = classify(mn, ops, taken, load_use, in_it)
    lo, hi = BANDS[key]
    est = quantize((base + mean(key)) * MARGIN)
    lo, hi = base + lo, max(base + hi + extra, est)
    if in_it:                                       # a failed predicate costs about 1
        lo = min(lo, 1)
    return min(lo, est), est, hi


def fp_cost(mn, ops):
    """(lo, est, hi) for an FP instruction, or None for integer instructions."""
    b = _base(mn)
    if not b.startswith('v'):
        return None
    if not classify(mn, ops, False, False, False)[0].startswith(('fp.', 'fplist.')):
        return None
    return cost(mn, ops, False, False, False)


class Cache:
    """32 KiB, 4-way, 32-byte lines; LRU is an approximation to replacement."""
    def __init__(self):
        self.sets = [[] for _ in range(256)]

    def access(self, address):
        tag = address // 32
        ways = self.sets[tag % 256]
        hit = tag in ways
        if hit:
            ways.remove(tag)
        elif len(ways) == 4:
            ways.pop(0)
        ways.append(tag)
        return hit


class FetchModel:
    def __init__(self, ws):
        self.ws = ws
        self.icache = Cache()
        self.dcache = Cache()

    def access(self, pc, size, literal=NO_LITERAL):
        stats = [0] * 5
        stall = 0
        # QEMU's zero-based code is a flash proxy. Its 0x20000000 code is
        # a cached AXI-SRAM proxy, NOT H723's physical DTCM at that address.
        for line in range(pc & ~31, ((pc + size - 1) & ~31) + 1, 32):
            hit = self.icache.access(line)
            stats[0 if hit else 1] += 1
            if not hit:
                if 0x20000000 <= line < 0x40000000:
                    stall += 8  # eight 32-bit beats; serialized, no critical-word restart
                    stats[4] += 8
                else:
                    stall += 2 * (self.ws + 1)  # assumed 550 MHz core / 275 MHz bus
        if literal != NO_LITERAL and literal < 0x10000000:
            hit = self.dcache.access(literal)
            stats[2 if hit else 3] += 1
            if not hit:
                stall += 2 * (self.ws + 1)
        return stall, stats
