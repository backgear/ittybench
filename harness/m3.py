"""Keep flash prefetch separate from the M3's shared SRAM instruction path."""
FLASH_END = 0x10000000
SRAM_BEGIN, SRAM_END = 0x20000000, 0x40000000


def is_sram(address):
    return SRAM_BEGIN <= address < SRAM_END


class FetchModel:
    """Overlap sequential SRAM word fetches with instruction execution.

    A demand fetch stalls one cycle; the next word becomes ready two cycles
    later. Two narrow ALU instructions can hide that delay, unlike one wide
    instruction. Transfers discard sequential lookahead. Load/store operations
    inhibit lookahead on the shared System bus; data addresses are not traced,
    so this is a contention proxy, not a complete bus arbiter.

    Flash retains the legacy eight-byte, two-line prefetch model. Both paths
    advance with the instruction's lower cost, including unmeasured setup.
    """
    def __init__(self, ws):
        self.ws = ws
        self.clock = 0
        self.flash = {}
        self.ram = {}
        self.next_pc = None

    def access(self, pc, size, single_ls=False):
        stall = 0
        stats = [0]*5
        if is_sram(pc):
            if pc != self.next_pc:
                self.ram = {}
            for word in range(pc & ~3, ((pc+size-1) & ~3)+1, 4):
                if word not in self.ram:
                    stall += 1
                    self.clock += 1
                    self.ram = {word: self.clock, word+4: self.clock+2}
                else:
                    ready = self.ram[word]
                    if ready > self.clock:
                        stall += ready-self.clock
                        self.clock = ready
                    if word+4 not in self.ram:
                        self.ram = {word: ready, word+4: max(ready, self.clock)+2}
            if single_ls:
                last = (pc+size-1) & ~3
                self.ram = {word: ready for word, ready in self.ram.items() if word <= last}
            stats[4] = stall
        else:
            self.ram = {}
            if self.ws:
                for line in range(pc & ~7, ((pc+size-1) & ~7)+1, 8):
                    if line in self.flash:
                        ready = self.flash[line]
                        if ready > self.clock:
                            stall += ready-self.clock
                            self.clock = ready
                        if line+8 not in self.flash:
                            self.flash = {line: ready, line+8: max(ready, self.clock)+self.ws+1}
                    else:
                        stall += self.ws
                        self.clock += self.ws
                        self.flash = {line: self.clock, line+8: self.clock+self.ws+1}
        self.next_pc = pc+size
        return stall, stats

    def advance(self, cycles):
        self.clock += cycles


class HistoricalFetchModel(FetchModel):
    """Replay the earlier SRAM experiment used by the saved device records.

    Unlike the default model, every new SRAM word costs one cycle, with no
    sequential lookahead or load/store contention proxy. Keep this replay-only
    rule separate so historical comparisons do not silently change meaning.
    """
    def __init__(self, ws):
        super().__init__(ws)
        self.ram_word = None

    def access(self, pc, size, single_ls=False):
        if not is_sram(pc):
            self.ram_word = None
            return super().access(pc, size, single_ls)
        stall = 0
        for word in range(pc & ~3, ((pc+size-1) & ~3)+1, 4):
            stall += word != self.ram_word
            self.ram_word = word
        self.clock += stall
        return stall, [0, 0, 0, 0, stall]
