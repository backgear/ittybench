/* Run the full bench without writing one text line per instruction.
 * Cost tables come from count.py; this changes transport, not the timing model.
 * Single-vCPU Cortex-M only. Validate against the text tracer before use. */
#include <qemu-plugin.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;
typedef struct {
    uint32_t pc, size, symbol, single_ls, it_length, begin_symbol, literal;
    uint32_t cost[8][3]; /* taken, previous load/store, inside IT; lo/est/hi */
} Instruction;
static Instruction *instructions, *pending;
static uint32_t count, symbols, ws, begin, end, f411;
static uint64_t icache[64], dcache[8], ram_word = UINT64_MAX;
static uint64_t m7_icache[256][4], m7_dcache[256][4];
static int active, in_begin, pending_active, previous_ls, it_left, failed;
static uint64_t clock_cycles, line[2], ready[2], *region;
static int buffered;
static FILE *output, *trace;

static void replace_buffer(uint64_t address, uint64_t available) {
    line[0] = address; ready[0] = available;
    line[1] = address+8; ready[1] = available+ws+1;
    buffered = 1;
}
static uint64_t fetch(uint64_t address) {
    int hit = buffered && (line[0] == address || line[1] == address);
    if (!hit) {
        clock_cycles += ws;
        replace_buffer(address, clock_cycles);
        return ws;
    }
    uint64_t available = ready[line[0] == address ? 0 : 1];
    uint64_t stall = available > clock_cycles ? available-clock_cycles : 0;
    clock_cycles += stall;
    if (line[0] != address+8 && line[1] != address+8)
        replace_buffer(address, clock_cycles);
    return stall;
}
/* Keep this state machine in step with f411.FetchModel. Cache tags use +1
 * so zero-initialized entries are invalid, including for flash address zero. */
static uint64_t fetch_f411(Instruction *insn, uint64_t stats[5]) {
    uint64_t stall = 0;
    uint64_t first = insn->pc & ~3U;
    uint64_t last = (insn->pc + insn->size - 1) & ~3U;
    for (uint64_t word = first; word <= last; word += 4) {
        if (word < 0x10000000) {
            if (word == first || word % 16 == 0) {
                uint64_t tag = word / 16 + 1;
                unsigned slot = (tag - 1) % 64;
                int hit = icache[slot] == tag;
                ++stats[hit ? 0 : 1];
                if (!hit) { icache[slot] = tag; stall += ws; }
            }
            ram_word = UINT64_MAX;
        } else if (word >= 0x20000000 && word < 0x40000000) {
            if (word != ram_word) { ++stats[4]; ++stall; }
            ram_word = word;
        } else ram_word = UINT64_MAX;
    }
    if (insn->literal != UINT32_MAX && insn->literal < 0x10000000) {
        uint64_t tag = insn->literal / 16 + 1;
        unsigned slot = (tag - 1) % 8;
        int hit = dcache[slot] == tag;
        ++stats[hit ? 2 : 3];
        if (!hit) { dcache[slot] = tag; stall += ws; }
    }
    return stall;
}
/* Same 4-way LRU stand-in as m7.Cache. */
static int m7_cache(uint64_t cache[256][4], uint64_t address) {
    uint64_t tag = address / 32 + 1;
    uint64_t *ways = cache[(tag - 1) % 256];
    unsigned index = 0;
    int hit = 0;
    for (unsigned i = 0; i < 4; ++i)
        if (ways[i] == tag) { index = i; hit = 1; break; }
    for (unsigned i = index; i < 3; ++i) ways[i] = ways[i+1];
    ways[3] = tag;
    return hit;
}
static uint64_t fetch_m7(Instruction *insn, uint64_t stats[5]) {
    uint64_t stall = 0;
    uint64_t first = insn->pc & ~31U;
    uint64_t last = (insn->pc + insn->size - 1) & ~31U;
    for (uint64_t line_ = first; line_ <= last; line_ += 32) {
        int hit = m7_cache(m7_icache, line_);
        ++stats[hit ? 0 : 1];
        if (!hit) {
            if (line_ >= 0x20000000 && line_ < 0x40000000) {
                stall += 8; stats[4] += 8;
            } else stall += 2 * (ws + 1);
        }
    }
    if (insn->literal != UINT32_MAX && insn->literal < 0x10000000) {
        int hit = m7_cache(m7_dcache, insn->literal);
        ++stats[hit ? 2 : 3];
        if (!hit) stall += 2 * (ws + 1);
    }
    return stall;
}
static void execute(unsigned int cpu, void *userdata) {
    Instruction *current = userdata;
    if (trace && fwrite(&current->pc, sizeof(current->pc), 1, trace) != 1) failed = 1;
    if (cpu) { failed = 1; return; }
    if (pending) {
        unsigned taken = current->pc != pending->pc+pending->size;
        unsigned in_it = it_left > 0;
        unsigned index = (taken << 2) | ((unsigned)previous_ls << 1) | in_it;
        uint32_t *cost = pending->cost[index];
        uint64_t stall = 0, stats[5] = {0};
        if (f411 == 2) stall = fetch_m7(pending, stats);
        else if (f411 == 1) stall = fetch_f411(pending, stats);
        else if (ws) {
            uint64_t first = pending->pc & ~7U;
            uint64_t last = (pending->pc+pending->size-1) & ~7U;
            stall += fetch(first);
            if (last != first) stall += fetch(last);
        }
        clock_cycles += cost[0];
        if (pending_active) {
            ++region[0];
            region[1] += cost[0]+stall;
            region[2] += cost[1]+stall;
            region[3] += cost[2]+stall;
            region[4] += stall - stats[4];
            for (unsigned i = 0; i < 5; ++i) region[5+i] += stats[i];
            ++region[10+pending->symbol];
        }
        previous_ls = pending->single_ls;
        if (in_it) --it_left;
        if (pending->it_length) it_left = pending->it_length;
    }
    if (current->pc == begin) {
        active = 0;
        in_begin = 1;
    } else if (in_begin && !current->begin_symbol) {
        in_begin = 0;
        active = 1;
        memset(region, 0, (10+symbols)*sizeof(*region));
    }
    if (current->pc == end && active) {
        if (fwrite(region, sizeof(*region), 10+symbols, output) != 10+symbols) failed = 1;
        active = 0;
    }
    pending = current;
    pending_active = active && !in_begin;
}
static Instruction *lookup(uint64_t pc) {
    uint32_t lo = 0, hi = count;
    while (lo < hi) {
        uint32_t middle = lo+(hi-lo)/2;
        if (instructions[middle].pc < pc) lo = middle+1;
        else hi = middle;
    }
    return lo < count && instructions[lo].pc == pc ? &instructions[lo] : NULL;
}
static void translate(struct qemu_plugin_tb *tb, void *unused) {
    (void)unused;
    for (size_t i = 0; i < qemu_plugin_tb_n_insns(tb); ++i) {
        struct qemu_plugin_insn *insn = qemu_plugin_tb_get_insn(tb, i);
        Instruction *entry = lookup(qemu_plugin_insn_vaddr(insn));
        if (!entry) { failed = 1; continue; }
        qemu_plugin_register_vcpu_insn_exec_cb(insn, execute, QEMU_PLUGIN_CB_NO_REGS, entry);
    }
}
static void finish(void *unused) {
    (void)unused;
    if (trace && fclose(trace)) failed = 1;
    uint32_t complete = !failed && !active && !in_begin;
    if (fflush(output) || fseek(output, 8, SEEK_SET)) complete = 0;
    if (fwrite(&complete, sizeof(complete), 1, output) != 1) failed = 1;
    fclose(output);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,
                                          const qemu_info_t *info,
                                          int argc, char **argv) {
    const char *model_path = NULL, *output_path = NULL;
    if (!info->system_emulation || info->system.smp_vcpus != 1) return -1;
    for (int i = 0; i < argc; ++i) {
        if (!strncmp(argv[i], "model=", 6)) model_path = argv[i]+6;
        else if (!strncmp(argv[i], "out=", 4)) output_path = argv[i]+4;
        else if (!strncmp(argv[i], "trace=", 6)) {
            trace = fopen(argv[i]+6, "wb");
            if (!trace) return -1;
        } else return -1;
    }
    if (!model_path || !output_path) return -1;
    FILE *model = fopen(model_path, "rb");
    uint32_t header[7];
    if (!model || fread(header, sizeof(header), 1, model) != 1 || header[0] != 0x51424d32) return -1;
    ws = header[1]; begin = header[2]; end = header[3]; symbols = header[4]; count = header[5];
    f411 = header[6];
    if (ws > 7 || f411 > 2 || !symbols || !count || sizeof(Instruction) != 124) return -1;
    instructions = calloc(count, sizeof(*instructions));
    region = calloc(10+symbols, sizeof(*region));
    if (!instructions || !region || fread(instructions, sizeof(*instructions), count, model) != count) return -1;
    fclose(model);
    output = fopen(output_path, "wb");
    uint32_t result_header[3] = {0x51424332, symbols, 0};
    if (!output || fwrite(result_header, sizeof(result_header), 1, output) != 1) return -1;
    qemu_plugin_register_vcpu_tb_trans_cb(id, translate, NULL);
    qemu_plugin_register_atexit_cb(id, finish, NULL);
    return 0;
}
