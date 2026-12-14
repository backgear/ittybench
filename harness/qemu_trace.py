"""Read executed PCs from QEMU's one-insn-per-TB, exec,nochain log."""


def instruction_pcs(lines):
    # QEMU logs a TB before its prologue can reject execution. Delay one entry
    # so a following rejection does not count an instruction that never ran.
    pending = None
    for line in lines:
        if line.startswith('Trace'):
            if pending is not None:
                yield pending[1]
            pending = (line.split()[2], int(line.split('/')[1], 16))
        elif line.startswith('Stopped execution of TB chain before '):
            if pending is None or pending[0] != line.split()[6]:
                raise ValueError('QEMU stopped a TB that does not match its preceding trace entry')
            pending = None
    if pending is not None:
        yield pending[1]
