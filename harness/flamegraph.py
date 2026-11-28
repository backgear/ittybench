"""Attribute the count.py point estimate to dynamic calls and instruction leaves.

Calls save the next PC; reaching that PC unwinds the stack. A taken transfer
into another symbol without a call replaces the top frame (a tail call).
This is a single-thread bare-metal call graph, not an exception unwinder.
"""
import bisect
import hashlib
import itertools
from types import SimpleNamespace
import html
import json
from pathlib import Path


def node(name):
    # Only instruction leaves receive self cost. Inclusive cost is computed once
    # after collection, rather than added to every ancestor for every instruction.
    return {'name': name, 'value': 0, 'count': 0, 'children': {}}


def child(parent, name):
    children = parent['children']
    result = children.get(name)
    if result is None:
        result = children[name] = node(name)
    return result


def merge(dst, src):
    dst['value'] += src['value']
    dst['count'] += src['count']
    for name, entry in src['children'].items():
        target = dst['children'].get(name)
        if target is None:
            target = dst['children'][name] = node(entry['name'])
        merge(target, entry)


def is_call(mnemonic):
    base = mnemonic.split('.')[0]
    return base in ('bl', 'blx') or (base.startswith(('bl', 'blx')) and
           base[2:] in ('eq', 'ne', 'gt', 'ge', 'lt', 'le', 'hi', 'ls', 'cs', 'cc'))


class FlameGraph:
    def __init__(self, group_sizes=None):
        # Explicit group counts let all samples share one call tree. Legacy
        # implicit counts are assigned only at EOF and retain per-sample trees.
        self.group_ends = list(itertools.accumulate(group_sizes)) if group_sizes is not None else None
        self.regions = {}
        self.region = None
        self.root = None
        self.stack = []
        self.returns = {}
        self._packed = None

    def add(self, region, pc, next_pc, symbol, next_symbol, mnemonic, operands,
            size, cycles):
        """Compatibility entry for tests and callers without decoded instructions."""
        instruction = SimpleNamespace(pc=pc, size=size, symbol=symbol,
                                      is_call=is_call(mnemonic),
                                      label=f'0x{pc:08x}: {mnemonic} {operands}')
        self.add_decoded(region, instruction,
                         SimpleNamespace(pc=next_pc, symbol=next_symbol), cycles)

    def add_decoded(self, region, instruction, following, cycles):
        self._packed = None
        pc, next_pc = instruction.pc, following.pc
        if region != self.region:
            self.region = region
            group = bisect.bisect_right(self.group_ends, region) if self.group_ends is not None else region
            root = self.regions.get(group)
            if root is None:
                root = self.regions[group] = node('region')
            self.root = root
            root['count'] += 1
            self.stack = [(child(root, instruction.symbol), None, False)]
            self.returns.clear()
        frame, address, counted = self.stack[-1]
        if not counted:
            frame['count'] += 1
            self.stack[-1] = (frame, address, True)
        # PCs key leaves; avoid formatting or hashing assembly strings per tick.
        leaf = frame['children'].get(pc)
        if leaf is None:
            leaf = frame['children'][pc] = node(instruction.label)
        leaf['value'] += cycles
        leaf['count'] += 1

        # The address index preserves deepest-match unwinding, including tail
        # calls and recursion, without scanning the stack on ordinary instructions.
        returns = self.returns.get(next_pc)
        if returns:
            index = returns[-1]
            while len(self.stack) > index:
                _, address, _ = self.stack.pop()
                if address is not None:
                    entries = self.returns[address]
                    entries.pop()
                    if not entries:
                        del self.returns[address]
            if not self.stack:
                self.stack = [(child(self.root, following.symbol), None, False)]
        elif next_pc != pc + instruction.size:
            if instruction.is_call:
                address = pc + instruction.size
                self.returns.setdefault(address, []).append(len(self.stack))
                self.stack.append((child(frame, following.symbol), address, False))
            elif following.symbol != instruction.symbol:
                parent = self.stack[-2][0] if len(self.stack) > 1 else self.root
                self.stack[-1] = (child(parent, following.symbol), address, False)

    def packed_regions(self):
        """Memoize finalized inclusive totals; any subsequent add invalidates them."""
        if self._packed is None:
            def pack(n):
                # A branch at the end of a region may name a frame that never
                # executes inside the markers. Do not display that empty frame.
                children = [pack(c) for c in n['children'].values() if c['count']]
                return dict(name=n['name'], value=n['value'] + sum(c['value'] for c in children),
                            count=n['count'], children=sorted(children, key=lambda c: (-c['value'], c['name'])))
            self._packed = {key: pack(n) for key, n in self.regions.items()}
        return self._packed

    def write(self, destination, names, results, elf, ws, cpu='m3'):
        if self.group_ends is None:
            # No explicit sample counts: group the self-cost trees once counts
            # have been inferred by count.py. Explicit counts avoid this merge.
            groups, at = {}, 0
            for index, parts in enumerate(names):
                group = groups[index] = node('region')
                for i in range(results[parts[0]]['n']):
                    merge(group, self.regions[at + i])
                at += results[parts[0]]['n']
            self.regions = groups
            self.group_ends = list(itertools.accumulate(results[p[0]]['n'] for p in names))
            self._packed = None
        packed = self.packed_regions()
        groups = []
        for index, parts in enumerate(names):
            name = parts[0]
            group = dict(packed[index], name=name)
            expected = sum(row[2] for row in results[name]['series'])
            if group['value'] != expected:
                raise ValueError('flamegraph cycle sum differs from count.py')
            groups.append(group)
        root = dict(name='All marked regions', value=sum(g['value'] for g in groups),
                    count=sum(g['count'] for g in groups),
                    children=sorted(groups, key=lambda c: (-c['value'], c['name'])))
        data = json.dumps(root).replace('<', '\\u003c')
        sha = hashlib.sha256(Path(elf).read_bytes()).hexdigest()
        arch = {'m3': 'Cortex-M3', 'm4f': 'Cortex-M4F', 'm7': 'Cortex-M7 (STM32H723 estimate)'}[cpu]
        title = f'Modeled {arch} instruction flamegraph'
        model_note = ('STM32F411 estimate: explicit FPU costs, ART-like I/D caches, '
                      'SRAM System-bus fetch costs; not hardware-calibrated. '
                      if cpu == 'm4f' else '')
        if cpu == 'm7':
            model_note = ('STM32H723 estimate: serialized M7/FPU costs, 32 KiB I/D caches; '
                          'QEMU SRAM code models cached AXI SRAM, not physical DTCM. '
                          'No dual-issue or hardware calibration. ')
        description = (model_note + f'{Path(elf).name}; SHA-256 {sha}; {ws} flash wait state(s). '
                       'Width = summed modeled point-estimate cycles, not hardware time. '
                       'Only marked regions; setup and audits excluded. '
                       'Dynamic call stacks include soft-float/library routines. '
                       'Symbol-crossing jumps are shown as tail calls; no interrupt unwinding. '
                       'Counts are function entries (including tail calls), instruction executions, '
                       'or samples at group/root level. '
                       'Instruction leaves partition each function’s self cost; horizontal order is not time.')
        page = (TEMPLATE.replace('__TITLE__', html.escape(title))
                .replace('__DESCRIPTION__', html.escape(description)).replace('__DATA__', data))
        Path(destination).write_text(page)


TEMPLATE = '''<!doctype html>
<meta charset="utf-8"><title>__TITLE__</title>
<style>
body {font:14px system-ui;margin:20px;background:#fafafa;color:#222}
button,input {font:inherit;margin:5px} canvas {width:100%;cursor:pointer}
#detail {white-space:pre-wrap;line-height:1.5;height:4.5em;overflow:auto;overflow-wrap:anywhere} p {max-width:1100px}
</style>
<h1>__TITLE__</h1>
<p>__DESCRIPTION__</p>
<p>Click a frame to zoom; click Reset to return. Hover for cycles and share.
Search highlights matching frames. Narrow frames become visible after zooming.</p>
<button id="reset">Reset</button><input id="search" placeholder="Search function, opcode, or address">
<span id="total"></span><div id="detail"></div><canvas id="graph"></canvas>
<script>
const data=__DATA__;
const canvas=document.querySelector('#graph'), ctx=canvas.getContext('2d');
let focus=data, boxes=[];
function depth(n) {return 1+Math.max(0,...n.children.map(depth));}
function color(s) {let h=0; for(const c of s) h=(h*31+c.charCodeAt(0))|0;
 return `hsl(${Math.abs(h)%55},80%,72%)`;}
function draw() {
 const w=canvas.clientWidth, h=depth(focus)*24, ratio=devicePixelRatio||1;
 canvas.width=w*ratio;canvas.height=h*ratio;canvas.style.height=h+'px';ctx.scale(ratio,ratio);
 boxes=[];const query=document.querySelector('#search').value.toLowerCase();
 function frame(n,x,y,width) {
  if(width<0.4)return;
  boxes.push({n,x,y,w:width});ctx.fillStyle=query&&n.name.toLowerCase().includes(query)?'#dd79e5':color(n.name);
  ctx.fillRect(x,y,width-0.5,23);ctx.save();ctx.beginPath();ctx.rect(x+3,y,width-6,23);ctx.clip();
  ctx.fillStyle='#222';ctx.font='12px monospace';ctx.fillText(n.name,x+4,y+16);ctx.restore();
  let at=x;for(const child of n.children) {const cw=width*child.value/n.value;frame(child,at,y-24,cw);at+=cw;}
 }
 frame(focus,0,h-24,w);
 document.querySelector('#total').textContent=focus.value.toLocaleString()+' modeled cycles ('+(100*focus.value/data.value).toFixed(2)+'% of total)';
}
function hit(e) {const r=canvas.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top;
 return boxes.find(b=>x>=b.x&&x<b.x+b.w&&y>=b.y&&y<b.y+23);}
canvas.onmousemove=e=>{const b=hit(e);document.querySelector('#detail').textContent=b?
 b.n.name+'\\n'+b.n.count.toLocaleString()+' '+(b.n.name.startsWith('0x')?'executions':(b.n===data||data.children.includes(b.n)?'samples':'calls'))+'; '+Math.round(b.n.value/b.n.count).toLocaleString()+' cycles per\\n'+b.n.value.toLocaleString()+' modeled cycles; '+(100*b.n.value/data.value).toFixed(3)+'% of total; '+(100*b.n.value/focus.value).toFixed(3)+'% of view':'';};
canvas.onclick=e=>{const b=hit(e);if(b){focus=b.n;draw();}};
document.querySelector('#reset').onclick=()=>{focus=data;draw();};
document.querySelector('#search').oninput=draw;window.onresize=draw;draw();
</script>
'''
