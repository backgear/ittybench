"""Uncalibrated H723/M7 cached-code estimate; see TIMING.md."""
from f411 import NO_LITERAL, fp_cost as m4_fp_cost


def fp_cost(mn, ops):
    b = mn.split('.')[0]
    if b.startswith(('vdiv', 'vsqrt')):
        return 14, 16, 20
    old = m4_fp_cost(mn, ops)
    if old is not None:
        if b.startswith(('vpush', 'vpop', 'vldm', 'vstm', 'vldr', 'vstr')):
            return old
        return 1, 3, 5
    return None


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
