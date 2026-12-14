"""Match paired GDB stops to QEMU execution without guessing missing intervals."""
from collections import defaultdict
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


DEVICE = Path(__file__).resolve().parents[1]/'harness/device'
sys.path.insert(0, str(DEVICE))
SPEC = importlib.util.spec_from_file_location('sweep_report', DEVICE/'sweep_report.py')
report = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(report)


def image(functions):
    result = object.__new__(report.Image)
    result.path = None
    result.symbols = {pc: [name] for pc, name, _ in functions}
    result.starts = sorted(result.symbols)
    result.names = {report.canonical(name): pc for pc, name, _ in functions}
    result.insns = {}
    result.ranges = defaultdict(dict)
    for base, _, instructions in functions:
        for index, (mnemonic, operands) in enumerate(instructions):
            instruction = dict(size=2, mnemonic=mnemonic, operands=operands)
            result.insns[base+2*index] = instruction
            result.ranges[base][2*index] = instruction
    return result


def fixture_images():
    body = [('push', '{lr}'), ('nop', ''), ('pop', '{pc}')]
    hardware = image([(0x8000000, 'mark_begin', [('b.w', '8000400 <device_begin>')]),
                      (0x8000100, 'mark_end', [('b.w', '8000410 <device_end>')]),
                      (0x8000200, 'device_done', [('b.n', '8000200 <device_done>')]),
                      (0x8000300, 'body', body)])
    model = image([(0, 'mark_begin', [('bx', 'lr')]), (0x10, 'mark_end', [('bx', 'lr')]),
                   (0x100, 'body', body)])
    return hardware, model


def model_rows(pcs=(0, 0x100, 0x102, 0x104, 0x100, 0x104, 0x10)):
    rows, cycles = [], 0
    costs = {0: 0, 0x100: 2, 0x102: 3, 0x104: 4, 0x10: 0}
    for index, pc in enumerate(pcs):
        estimate = costs[pc]
        rows.append(dict(index=index, kind='begin' if index == 0 else 'end' if index == len(pcs)-1 else 'instruction',
                         pc=pc, cycles=cycles, estimated=estimate, low=max(0, estimate-1), high=estimate+1,
                         size=2, disassembly=f'{pc:#010x}: nop', symbol='body', offset=0))
        cycles += estimate
    return rows


class PairTests(unittest.TestCase):
    def mapper(self):
        hardware, model = fixture_images()
        return report.Mapper(hardware, model, 0x8000000, 0x8000100)

    def test_repeated_occurrences_and_counter_wrap(self):
        records = [dict(kind='hit', pc=pc, cyccnt=counter) for pc, counter in
                   [(0x8000300, 0xfffffff9), (0x8000304, 2), (0x8000300, 100), (0x8000304, 108)]]
        intervals = report.compare_pair(dict(start=0x8000300, end=0x8000304), records,
                                        model_rows(), self.mapper())
        self.assertEqual([(i['start_index'], i['end_index']) for i in intervals], [(1, 3), (4, 5)])
        self.assertEqual([i['actual'] for i in intervals], [9, 8])
        self.assertEqual([i['estimated'] for i in intervals], [5, 2])
        self.assertEqual([i['low'] for i in intervals], [3, 1])
        self.assertEqual([i['high'] for i in intervals], [7, 3])

    def test_missing_hit_is_not_silently_aligned(self):
        records = [dict(kind='hit', pc=0x8000300, cyccnt=10)]
        with self.assertRaisesRegex(ValueError, 'path mismatch'):
            report.compare_pair(dict(start=0x8000300, end=0x8000304), records,
                                model_rows(), self.mapper())

    def test_wrong_order_with_equal_hit_count_is_rejected(self):
        records = [dict(kind='hit', pc=pc, cyccnt=10+i) for i, pc in
                   enumerate([0x8000300, 0x8000300, 0x8000304, 0x8000304])]
        with self.assertRaisesRegex(ValueError, 'path mismatch at hit 1'):
            report.compare_pair(dict(start=0x8000300, end=0x8000304), records,
                                model_rows(), self.mapper())

    def test_only_adjacent_matched_start_end_hits_form_interval(self):
        rows = model_rows((0, 0x100, 0x100, 0x104, 0x10))
        records = [dict(kind='hit', pc=pc, cyccnt=counter) for pc, counter in
                   [(0x8000300, 10), (0x8000300, 20), (0x8000304, 25)]]
        intervals = report.compare_pair(dict(start=0x8000300, end=0x8000304), records, rows, self.mapper())
        self.assertEqual(len(intervals), 1)
        self.assertEqual(intervals[0]['actual'], 5)
        self.assertEqual(intervals[0]['start_index'], 2)

    def test_unvisited_pair_has_no_invented_interval(self):
        self.assertEqual(report.compare_pair(dict(start=0x8000300, end=0x8000304), [],
                                            model_rows((0, 0x10)), self.mapper()), [])


class MappingTests(unittest.TestCase):
    def test_relocated_branch_and_literal_pool(self):
        h, m = fixture_images()
        h.insns[0x8000300].update(mnemonic='bl', operands='8000400 <callee>')
        m.insns[0x100].update(mnemonic='bl', operands='200 <callee>')
        h.insns[0x8000302].update(mnemonic='ldr', operands='r0, [pc, #20] @ (8000400 <pool>)')
        m.insns[0x102].update(mnemonic='ldr', operands='r0, [pc, #8] @ (200 <pool>)')
        mapper = report.Mapper(h, m, 0x8000000, 0x8000100)
        self.assertEqual(mapper.map(0x8000304), (0x104, None))
        self.assertEqual(mapper.map(0x8000000), (0, None))

    def test_changed_instruction_does_not_poison_later_matching_code(self):
        h, m = fixture_images()
        h.insns[0x8000302].update(mnemonic='movs', operands='r0, #1')
        m.insns[0x102].update(mnemonic='movs', operands='r0, #2')
        mapper = report.Mapper(h, m, 0x8000000, 0x8000100)
        self.assertEqual(mapper.map(0x8000300), (0x100, None))
        pc, error = mapper.map(0x8000302)
        self.assertIsNone(pc)
        self.assertIn('instruction changed', error)
        self.assertEqual(mapper.map(0x8000304), (0x104, None))

    def shifted_images(self):
        h, m = fixture_images()
        hbody = [('b.n', '8000308 <body+0x8>'), ('movs', 'r0, #1'),
                 ('nop', ''), ('movs', 'r1, #2'), ('bx', 'lr')]
        mbody = [('b.n', '106 <body+0x6>'), ('movs', 'r0, #1'),
                 ('movs', 'r1, #2'), ('bx', 'lr')]
        h = image([(0x8000000, 'mark_begin', [('bx', 'lr')]),
                   (0x8000100, 'mark_end', [('bx', 'lr')]), (0x8000300, 'body', hbody)])
        m = image([(0, 'mark_begin', [('bx', 'lr')]), (0x10, 'mark_end', [('bx', 'lr')]),
                   (0x100, 'body', mbody)])
        return h, m

    def test_relocated_local_branch_and_shifted_suffix_map(self):
        h, m = self.shifted_images()
        mapper = report.Mapper(h, m, 0x8000000, 0x8000100)
        self.assertEqual(mapper.map(0x8000300), (0x100, None))
        self.assertEqual(mapper.map(0x8000306), (0x104, None))
        self.assertEqual(mapper.map(0x8000308), (0x106, None))
        self.assertIsNone(mapper.map(0x8000304)[0])
        mapper.validate_interval([dict(kind='instruction', pc=0x100),
                                  dict(kind='instruction', pc=0x106)], 0, 1)

    def test_changed_branch_destination_is_not_just_relocation(self):
        h, m = self.shifted_images()
        m.insns[0x100]['operands'] = '104 <body+0x4>'
        mapper = report.Mapper(h, m, 0x8000000, 0x8000100)
        self.assertIsNone(mapper.map(0x8000300)[0])
        self.assertIn('branch target', mapper.map(0x8000300)[1])
        self.assertEqual(mapper.map(0x8000308), (0x106, None))

    def test_repeated_ambiguous_nops_are_not_guessed(self):
        h = image([(0x8000000, 'mark_begin', [('bx', 'lr')]),
                   (0x8000100, 'mark_end', [('bx', 'lr')]),
                   (0x8000300, 'body', [('mov', 'r0, r1'), ('nop', ''), ('nop', ''), ('bx', 'lr')])])
        m = image([(0, 'mark_begin', [('bx', 'lr')]), (0x10, 'mark_end', [('bx', 'lr')]),
                   (0x100, 'body', [('mov', 'r0, r1'), ('nop', ''), ('bx', 'lr')])])
        mapper = report.Mapper(h, m, 0x8000000, 0x8000100)
        self.assertIsNone(mapper.map(0x8000302)[0])
        self.assertIsNone(mapper.map(0x8000304)[0])
        self.assertEqual(mapper.map(0x8000306), (0x104, None))

    def test_optional_crossing_matches_are_rejected_even_when_unique(self):
        first, second = ('mov', 'r0, r1'), ('mov', 'r2, r3')
        h = image([(0x8000000, 'mark_begin', [('bx', 'lr')]),
                   (0x8000100, 'mark_end', [('bx', 'lr')]),
                   (0x8000300, 'body', [('push', '{lr}'), first, second, ('pop', '{pc}')])])
        m = image([(0, 'mark_begin', [('bx', 'lr')]), (0x10, 'mark_end', [('bx', 'lr')]),
                   (0x100, 'body', [('push', '{lr}'), second, first, ('pop', '{pc}')])])
        mapper = report.Mapper(h, m, 0x8000000, 0x8000100)
        self.assertIsNone(mapper.map(0x8000302)[0])
        self.assertIsNone(mapper.map(0x8000304)[0])
        self.assertEqual(mapper.map(0x8000306), (0x106, None))

    def test_interval_cannot_hide_changed_call_return_site(self):
        h = image([(0x8000000, 'mark_begin', [('bx', 'lr')]),
                   (0x8000100, 'mark_end', [('bx', 'lr')]),
                   (0x8000300, 'body', [('bl', '8000400 <callee>'), ('nop', ''),
                                      ('mov', 'r0, r1'), ('bx', 'lr')]),
                   (0x8000400, 'callee', [('bx', 'lr')])])
        m = image([(0, 'mark_begin', [('bx', 'lr')]), (0x10, 'mark_end', [('bx', 'lr')]),
                   (0x100, 'body', [('bl', '200 <callee>'), ('mov', 'r0, r1'), ('bx', 'lr')]),
                   (0x200, 'callee', [('bx', 'lr')])])
        mapper = report.Mapper(h, m, 0x8000000, 0x8000100)
        rows = [dict(kind='instruction', pc=0x100), dict(kind='instruction', pc=0x200),
                dict(kind='instruction', pc=0x102)]
        mapper.validate_interval(rows, 0, 1)  # The changed return is outside this interval.
        with self.assertRaisesRegex(ValueError, 'changed call return site'):
            mapper.validate_interval(rows, 0, 2)

    def test_interval_cannot_hide_inserted_sequential_instruction(self):
        h, m = self.shifted_images()
        mapper = report.Mapper(h, m, 0x8000000, 0x8000100)
        rows = [dict(kind='instruction', pc=0x102), dict(kind='instruction', pc=0x104)]
        with self.assertRaisesRegex(ValueError, 'changed sequential code'):
            mapper.validate_interval(rows, 0, 1)

    def test_runtime_only_code_has_no_model(self):
        h, m = fixture_images()
        mapper = report.Mapper(h, m, 0x8000000, 0x8000100)
        self.assertIn('no unique model symbol', mapper.map(0x8000200)[1])

    def test_main_alias_includes_symbol_offsets(self):
        self.assertEqual(report.canonical('benchmark_main+0x26'), 'main+0x26')
        a = dict(size=4, mnemonic='bl', operands='8000200 <benchmark_main>')
        b = dict(size=4, mnemonic='bl', operands='100 <main>')
        self.assertEqual(report.signature(a), report.signature(b))

    def test_image_parser_ignores_literal_data(self):
        dis = ' 8000000: bf00 nop\n 8000002: 4770 bx lr\n 8000004: 12345678 .word 0x12345678\n'
        nm = '08000001 T f\n08000000 t alias\n'
        with mock.patch.object(report.subprocess, 'check_output', side_effect=[dis, nm]):
            parsed = report.Image('/not/a/real.elf')
        self.assertEqual(set(parsed.insns), {0x8000000, 0x8000002})
        self.assertEqual(parsed.label(0x8000002), 'alias+0x2')


class SnapshotTests(unittest.TestCase):
    def test_checkpoint_prefix_ignores_live_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'results.jsonl'
            path.write_text('{"batch":0,"kind":"begin"}\n{"batch":0,"kind":"end"}\n{"batch":1,')
            self.assertEqual(len(report.read_committed(path, 1)), 2)
            self.assertEqual(report.read_committed(path, 0), [])
            path.write_text('{"batch":0,"kind":"begin"}\nbroken\n')
            with self.assertRaises(ValueError):
                report.read_committed(path, 1)

    def test_model_log_checks_hash_and_cumulative_cost(self):
        _, model = fixture_images()
        with tempfile.TemporaryDirectory() as tmp:
            model.path = Path(tmp)/'model.elf'
            model.path.write_bytes(b'model ELF')
            path = Path(tmp)/'model.jsonl'
            metadata = dict(kind='metadata', sample=0, elf_sha256=report.sha256(model.path))
            rows = model_rows()
            def write():
                path.write_text('\n'.join(json.dumps(r) for r in [metadata, *rows])+'\n')
            write()
            self.assertEqual(report.read_model_log(path, model, 0)[1], rows)
            with self.assertRaisesRegex(ValueError, 'sample or ELF hash'):
                report.read_model_log(path, model, 1)
            rows[2]['cycles'] += 1
            write()
            with self.assertRaisesRegex(ValueError, 'cumulative estimate'):
                report.read_model_log(path, model, 0)

    def test_repeats_are_combined_only_for_identical_model_interval(self):
        h, m = fixture_images()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory/'gdb').mkdir()
            h.path = directory/'hardware.elf'
            m.path = directory/'model.elf'
            h.path.write_bytes(b'hardware ELF')
            m.path.write_bytes(b'model ELF')
            pair = dict(start=0x8000300, end=0x8000304)
            batches = [dict(phase='control', points=[])]
            batches += [dict(phase='instructions/2', points=[dict(pc=pair['start']), dict(pc=pair['end'])],
                             pairs=[pair], pair_index=0, repeat=i) for i in range(2)]
            records, placements = [], []
            for index, batch in enumerate(batches):
                origin = index*100
                events = [] if index == 0 else [dict(kind='hit', pc=pair['start'], cyccnt=origin+10),
                                                dict(kind='hit', pc=pair['end'], cyccnt=origin+25+2*(index-1))]
                events.append(dict(kind='end', pc=0x8000100, cyccnt=origin+50))
                raw = f'SWEEP begin {origin}\nSWEEP caller 0x8000302\n'
                records.append(dict(batch=index, phase=batch['phase'], kind='begin', pc=0x8000000,
                                    origin=origin, cyccnt=origin, cycles=0, caller_pc=0x8000302))
                for event in events:
                    raw += f"SWEEP {event['kind']} {event['pc']:#x} {event['cyccnt']}\n"
                    records.append(dict(batch=index, phase=batch['phase'], origin=origin,
                                        cycles=event['cyccnt']-origin, **event))
                (directory/'gdb'/f'{index:06d}.log').write_text(raw)
                points = [(0x8000100, 'end'), (0x8000200, 'guard')]
                points += [(p['pc'], 'probe') for p in batch['points']]
                placements += [dict(batch=index, phase=batch['phase'], event='breakpoint', pc=pc, role=role)
                               for pc, role in points]
            plan = dict(begin=0x8000000, end=0x8000100, done=0x8000200, batches=batches,
                        selection='complete', board='h750', sample=0)
            rows = model_rows((0, 0x100, 0x102, 0x104, 0x10))
            result = report.build_report(directory, plan, 3, records, placements, h, m, rows)
            self.assertEqual(result['diagnostics'], [])
            self.assertEqual(len(result['groups']), 1)
            cell, = result['groups'][0]['intervals']
            self.assertEqual((cell['actual_min'], cell['actual_max'], cell['actual_median'], cell['n']),
                             (15, 17, 16, 2))
            self.assertEqual(cell['estimated'], 5)
            self.assertEqual(result['controls'], [dict(batch=0, cycles=50)])
            self.assertEqual(len(result['intervals']), 2)
            (directory/'gdb/000002.log').write_text('not a GDB measurement')
            result = report.build_report(directory, plan, 3, records, placements, h, m, rows)
            self.assertEqual(result['groups'][0]['intervals'][0]['n'], 1)
            self.assertEqual(len(result['diagnostics']), 1)

    def test_html_json_cannot_close_its_script_element(self):
        value = '</script><script>alert("bad")</script>'
        rendered = report.render_html(dict(test=value))
        self.assertNotIn(value, rendered)
        self.assertIn('\\u003c/script>', rendered)
        self.assertIn('Estimated', rendered)
        self.assertIn('Actual', rendered)


if __name__ == '__main__':
    unittest.main()
