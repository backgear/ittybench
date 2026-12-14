"""Small, deliberately approximate STM32F411 timing model.

See docs/cycle_model_comparison.md.
"""
import re

FLASH_END = 0x10000000  # includes QEMU's zero-based image and STM32 flash alias
NO_LITERAL = 0xffffffff


def fp_cost(mn, ops):
    """Return an explicit FP cost band, or None for the integer model.

    Point estimates serialize FP operations; no operand/scoreboard trace exists.
    Ordinary arithmetic uses 2 (1..3), not a claim of two-cycle throughput.
    """
    b = mn.split('.')[0]
    if b.startswith(('vdiv', 'vsqrt')):
        return 14, 14, 16
    if b.startswith(('vfma', 'vfms', 'vfnma', 'vfnms', 'vmla', 'vmls', 'vnmla', 'vnmls')):
        return 3, 3, 5
    if b.startswith(('vpush', 'vpop', 'vldm', 'vstm')):
        match = re.search(r'\{([sd])(\d+)(?:-\1(\d+))?\}', ops.replace(' ', ''))
        if match:
            n = int(match[3] or match[2]) - int(match[2]) + 1
            words = n * (2 if match[1] == 'd' else 1)
            return 1 + words, 1 + words, 2 + words
        raise ValueError('unrecognized FP register list: ' + ops)
    if b.startswith(('vldr', 'vstr')):
        return 2, 2, 3
    if b.startswith(('vadd', 'vsub', 'vmul', 'vnmul', 'vcmp', 'vcmpe', 'vcvt',
                     'vmov', 'vabs', 'vneg', 'vmrs', 'vmsr')):
        return 1, 2, 3
    return None


def literal_address(mn, ops):
    if mn.startswith(('ldr', 'vldr')) and '[pc' in ops:
        match = re.search(r'@\s*(?:\(\s*)?([0-9a-fA-F]+)\s*(?:<|\))', ops)
        if match:
            return int(match[1], 16)
    return NO_LITERAL


class FetchModel:
    """Direct-mapped stand-in for ART: 64 I / 8 D lines, 16 bytes each.

    No speculative prefetch. A miss costs WS; hits cost zero. SRAM instruction
    fetch adds one cycle per new 32-bit word on the System bus. Cache state
    survives markers, including unmeasured setup, just as it does in the plugin.
    """
    def __init__(self, ws):
        self.ws = ws
        self.icache = [None] * 64
        self.dcache = [None] * 8
        self.ram_word = None

    def access(self, pc, size, literal=NO_LITERAL):
        # I hits, I misses, D hits, D misses, SRAM fetch words
        stats = [0] * 5
        stall = 0
        for word in range(pc & ~3, (pc + size - 1 & ~3) + 1, 4):
            if word < FLASH_END:
                # A 32-bit Thumb instruction can cross a flash line boundary.
                if word == (pc & ~3) or word % 16 == 0:
                    tag = word // 16
                    slot = tag % 64
                    hit = self.icache[slot] == tag
                    stats[0 if hit else 1] += 1
                    if not hit:
                        self.icache[slot] = tag
                        stall += self.ws
                self.ram_word = None
            elif 0x20000000 <= word < 0x40000000:
                if word != self.ram_word:
                    stats[4] += 1
                    stall += 1
                self.ram_word = word
            else:
                self.ram_word = None
        if literal != NO_LITERAL and literal < FLASH_END:
            tag = literal // 16
            slot = tag % 8
            hit = self.dcache[slot] == tag
            stats[2 if hit else 3] += 1
            if not hit:
                self.dcache[slot] = tag
                stall += self.ws
        return stall, stats
