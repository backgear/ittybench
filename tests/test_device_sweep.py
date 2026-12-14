"""Test the deterministic sweep without attaching a debug probe."""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest import mock


PATH = Path(__file__).resolve().parents[1]/'harness/device/sweep.py'
SPEC = importlib.util.spec_from_file_location('device_sweep', PATH)
sweep = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sweep)


class SweepTests(unittest.TestCase):
    def test_thumb_instruction_boundaries_and_literal_pools(self):
        text = '''
08000000 <example>:
 8000000: b510       push {r4, lr}
 8000002: f000 f805  bl 8000010 <callee>
 8000006: bf00       nop
 8000008: 20000000   .word 0x20000000
 800000c: 0000       .short 0x0000
'''
        self.assertEqual(sweep.instructions(text), [0x8000000, 0x8000002, 0x8000006])

    def test_symbols_keep_aliases_but_not_data_or_undefined_weak(self):
        symbols = sweep.code_symbols('''
08000001 T first
08000000 t alias
08000002 W weak_code
20000000 D data
08000004 W weak_data
         w undefined
''', [0x8000000, 0x8000002])
        self.assertEqual(symbols, {0x8000000: ['alias', 'first'], 0x8000002: ['weak_code']})

    def test_fixed_pass_order_and_exactly_once_coverage(self):
        addresses = list(range(0x1000, 0x1080, 2))
        symbols = {addresses[7]: ['first'], addresses[40]: ['second']}
        plan = sweep.make_plan(addresses, symbols, addresses[-1], coarse_points=2)
        self.assertEqual(plan[0]['phase'], 'control')
        self.assertEqual([p['pc'] for p in plan[1:3]], [addresses[7], addresses[40]])
        self.assertEqual([p['pc'] for p in plan if p['phase'] == 'instructions/16'],
                         addresses[::16])
        self.assertEqual([p['pc'] for p in plan if p['phase'] == 'instructions/8'],
                         [pc for pc in addresses[8::16] if pc not in symbols])
        self.assertEqual(len(plan), len(addresses))
        self.assertEqual({p['pc'] for p in plan}, set(addresses))
        self.assertEqual(plan, sweep.make_plan(addresses, dict(reversed(list(symbols.items()))),
                                               addresses[-1], coarse_points=2))

    def test_long_functions_choose_coarser_global_grid(self):
        addresses = list(range(0x1000, 0x1000 + 300*2, 2))
        # The long function begins off-grid. The instruction grid does not.
        symbols = {addresses[0]: ['short'], addresses[27]: ['long']}
        plan = sweep.make_plan(addresses, symbols, addresses[-1])
        coarse = [p['pc'] for p in plan if p['phase'] == 'instructions/64']
        self.assertEqual(coarse, addresses[64::64])
        self.assertEqual(len(plan), len(addresses))

    def script(self, points):
        return sweep.gdb_script(0x8000100, 0x8000200, 0x8000300, points, 3, 0x437)

    def test_batches_use_five_slots_and_never_mix_passes(self):
        addresses = list(range(0x1000, 0x1080, 2))
        plan = sweep.make_plan(addresses, {pc: [str(pc)] for pc in addresses[:12]}, addresses[-1])
        batches = sweep.make_batches(plan)
        self.assertEqual(batches[0], dict(phase='control', points=[]))
        self.assertEqual([len(b['points']) for b in batches[1:4]], [5, 5, 2])
        self.assertEqual([p for b in batches for p in b['points']], plan[1:])
        for batch in batches:
            self.assertLessEqual(len(batch['points']), 5)
            self.assertTrue(all(p['phase'] == batch['phase'] for p in batch['points']))

    def test_each_run_resets_and_selects_sample_before_setting_point(self):
        script = self.script([0x20000010])
        self.assertIn('monitor reset halt', script)
        self.assertIn('ignore 1 3', script)
        self.assertLess(script.index('set $origin'), script.index('break *0x20000010'))
        self.assertLess(script.index('delete breakpoints'), script.index('break *0x20000010'))
        self.assertIn('hbreak *0x8000200', script)
        self.assertIn('hbreak *0x8000300', script)
        self.assertIn('commands\nsilent\nprintf "SWEEP hit 0x20000010', script)
        # The point resumes on every visit; no first-hit disabling.
        self.assertEqual(script.splitlines().count('continue'), 3)
        self.assertNotIn('disable', script)

    def test_batches_spread_probes_across_symbol_ranges(self):
        symbols = {0x1000: ['a'], 0x2000: ['b'], 0x3000: ['c']}
        plan = [dict(phase='instructions/1', pc=pc, names=[])
                for pc in [0x1002, 0x1004, 0x1006, 0x2002, 0x2004, 0x3002]]
        batches = sweep.make_batches(plan, symbols=symbols)
        self.assertEqual([[p['pc'] for p in b['points']] for b in batches],
                         [[0x1002, 0x2002, 0x3002], [0x1004, 0x2004], [0x1006]])
        self.assertEqual(batches, sweep.make_batches(plan, symbols=symbols))
        self.assertEqual({p['pc'] for b in batches for p in b['points']},
                         {p['pc'] for p in plan})
        for batch in batches:
            self.assertEqual(len({p['pc'] >> 12 for p in batch['points']}), len(batch['points']))

    def test_round_robin_fills_available_slots(self):
        symbols = {i*0x100: [str(i)] for i in range(1, 8)}
        plan = [dict(phase='instructions/1', pc=pc+offset, names=[])
                for pc in symbols for offset in (2, 4)]
        batches = sweep.make_batches(plan, symbols=symbols)
        self.assertEqual([len(b['points']) for b in batches], [5, 5, 4])
        for batch in batches:
            self.assertEqual(len({p['pc']//0x100 for p in batch['points']}), len(batch['points']))

    def test_pairs_remeasure_grid_anchor_in_the_same_batch(self):
        addresses = list(range(0x1000, 0x1200, 2))
        symbols = {0x1000: ['a'], 0x1100: ['b']}
        plan = [dict(phase='instructions/16', pc=addresses[i], names=[], stride=16)
                for i in (48, 80, 176, 208)]
        batches = sweep.make_batches(plan, symbols=symbols, addresses=addresses)
        self.assertEqual(len(batches), 4)
        for batch, positions in zip(batches, [(48,), (176,), (80,), (208,)]):
            self.assertEqual(batch['pairs'],
                             [dict(start=addresses[i-16], end=addresses[i]) for i in positions])
            self.assertEqual({p['pc'] for p in batch['points']},
                             {addresses[i-j] for i in positions for j in (0, 16)})
            self.assertEqual(len(batch['points']), 2)

    def test_repeat_schedule_has_fixed_controls_and_final_control(self):
        batches = [dict(phase='instructions/2', points=[], pairs=[dict(start=1, end=2)]),
                   dict(phase='instructions/1', points=[], pairs=[dict(start=2, end=3)])]
        schedule = sweep.repeat_schedule(batches, repeats=3, control_every=4)
        self.assertEqual([b['phase'] for b in schedule],
                         ['instructions/2']*3 + ['instructions/1', 'control']
                         + ['instructions/1']*2 + ['control'])
        measurements = [b for b in schedule if b['phase'] != 'control']
        self.assertEqual([(b['pair_index'], b['repeat']) for b in measurements],
                         [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)])
        self.assertEqual(sweep.repeat_schedule([], repeats=3), [])
        self.assertEqual(len(sweep.repeat_schedule(batches, repeats=1, control_every=1)), 4)

    def test_resume_discards_uncommitted_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'results.jsonl'
            path.write_text('{"batch":0,"kind":"end"}\n'
                            '{"batch":1,"kind":"begin"}\n{"batch":1,')
            records = sweep.resume_log(path, completed=1)
            self.assertEqual(records, [dict(batch=0, kind='end')])
            self.assertEqual([json.loads(line) for line in path.read_text().splitlines()], records)
            path.write_text('broken\n{"batch":0,"kind":"end"}\n')
            with self.assertRaises(ValueError):
                sweep.resume_log(path, completed=1)

    def test_pair_anchor_clips_to_off_grid_function_entry(self):
        addresses = list(range(0x1000, 0x1100, 2))
        symbols = {addresses[0]: ['first'], addresses[27]: ['off_grid']}
        plan = [dict(phase='instructions/16', pc=addresses[32], names=[], stride=16)]
        batch, = sweep.make_batches(plan, symbols=symbols, addresses=addresses)
        self.assertEqual(batch['pairs'], [dict(start=addresses[27], end=addresses[32])])
        self.assertEqual(batch['points'][0]['names'], ['off_grid'])

    def test_paired_run_has_end_and_early_exit_guards(self):
        script = self.script([0x8000400, 0x8000410, 0x8000500, 0x8000510])
        selected = script.split('delete breakpoints\n')[1]
        self.assertEqual(selected.count('hbreak *'), 6)
        self.assertEqual(selected.count('printf "SWEEP hit'), 4)
        self.assertIn('hbreak *0x8000300\ncommands\nsilent\necho Fixture ended', selected)

    def test_entry_filter_keeps_hit_ranges_and_live_caller(self):
        addresses = list(range(0x1000, 0x1080, 2))
        symbols = {0x1000: ['unused'], 0x1020: ['called', 'alias'],
                   0x1040: ['already_active'], 0x1060: ['unused_tail']}
        plan = sweep.make_plan(addresses, symbols, 0x107e)
        selected, active = sweep.select_interiors(plan, symbols, {0x1020}, [0x104a])
        self.assertEqual(active, [0x1020, 0x1040])
        self.assertEqual([p for p in selected if not p['phase'].startswith('instructions/')],
                         [p for p in plan if not p['phase'].startswith('instructions/')])
        interior = {p['pc'] for p in selected if p['phase'].startswith('instructions/')}
        self.assertEqual(interior, {pc for pc in addresses if 0x1020 < pc < 0x1060
                                    and pc not in symbols})
        self.assertEqual(selected, [p for p in plan if p in selected])

    def test_no_entry_hits_drops_interiors_but_keeps_entry_probes(self):
        addresses = list(range(0x1000, 0x1020, 2))
        plan = sweep.make_plan(addresses, {0x1000: ['unused']}, addresses[-1])
        selected, active = sweep.select_interiors(plan, {0x1000: ['unused']}, set())
        self.assertEqual(active, [])
        self.assertEqual([p['phase'] for p in selected], ['control', 'symbols'])

    def test_unnamed_prefix_is_not_silently_pruned(self):
        addresses = list(range(0x1000, 0x1020, 2))
        symbols = {0x1010: ['unused']}
        plan = sweep.make_plan(addresses, symbols, addresses[-1])
        selected, _ = sweep.select_interiors(plan, symbols, set())
        self.assertEqual([p['pc'] for p in selected if p['phase'].startswith('instructions/')],
                         [p['pc'] for p in plan if p['phase'].startswith('instructions/')
                          and p['pc'] < 0x1010])

    def test_l431_selects_l4_target_and_device_id(self):
        target, device_id, address = sweep.BOARDS['l431']
        self.assertEqual((target, device_id, address), ('target/stm32l4x.cfg', 0x435, 0xe0042000))
        script = sweep.gdb_script(0x8000100, 0x8000200, 0x8000300, [],
                                  0, device_id, id_address=address)
        self.assertIn('if (*(unsigned int *)0xe0042000 & 0xfff) != 1077', script)

    def test_h7_uses_its_own_device_id_register(self):
        for board, expected_id in [('h750', 0x450), ('h723', 0x483)]:
            target, device_id, address = sweep.BOARDS[board]
            self.assertEqual(target, 'target/stm32h7x.cfg')
            self.assertEqual(device_id, expected_id)
            script = sweep.gdb_script(0x8000100, 0x8000200, 0x8000300, [],
                                      0, device_id, id_address=address)
            self.assertIn(f'if (*(unsigned int *)0x5c001000 & 0xfff) != {expected_id}', script)
            self.assertNotIn('0xe0042000', script)

    def test_six_hardware_breakpoints_after_begin(self):
        script = self.script([0x8000400 + 2*i for i in range(5)])
        selected = script.split('delete breakpoints\n')[1]
        self.assertEqual(selected.count('hbreak *'), 6)
        self.assertEqual(selected.count('printf "SWEEP hit'), 5)
        self.assertEqual(selected.count('printf "SWEEP end'), 1)
        self.assertNotIn('hbreak *0x8000300', selected)

    def test_begin_is_logged_at_initial_stop_and_on_later_hits(self):
        script = self.script([0x8000100])
        self.assertEqual(script.count('printf "SWEEP hit 0x8000100'), 2)
        self.assertIn('printf "SWEEP hit 0x8000100 %u\\n", $origin', script)

    def test_interrupted_collection_resumes_from_snapshot(self):
        self.interrupted_collection_resumes(fail_on=4)

    def test_partial_entry_pass_resumes(self):
        self.interrupted_collection_resumes(fail_on=2)

    def interrupted_collection_resumes(self, fail_on):
        symbols = {0x8001000: 'mark_begin', 0x8001010: 'mark_end',
                   0x8001020: 'device_done', 0x8001030: 'benchmark_main',
                   0x8001040: 'called', 0x8001050: 'unused'}
        nm = '\n'.join(f'{pc:08x} T {name}' for pc, name in symbols.items())
        disassembly = '\n'.join(f' {pc+offset:x}: bf00 nop'
                                for pc in symbols for offset in (0, 2))
        calls = 0
        fail = True

        def check_output(command, **kwargs):
            return nm if 'arm-none-eabi-nm' in command else disassembly

        def run(command, **kwargs):
            nonlocal calls
            calls += 1
            if fail and calls == fail_on:
                raise subprocess.TimeoutExpired(command, 1, output=b'partial GDB output')
            script = Path(command[command.index('-x')+1]).read_text()
            points = list(dict.fromkeys(int(pc, 16) for pc in
                                       re.findall(r'SWEEP hit (0x[0-9a-f]+)', script)))
            output = 'SWEEP begin 100\nSWEEP caller 0x8001032\n'
            for pc in points:
                if pc in (0x8001000, 0x8001002, 0x8001032, 0x8001040, 0x8001042):
                    output += f'SWEEP hit {pc:#x} 150\n'
            output += 'SWEEP end 0x8001010 200\n'
            return subprocess.CompletedProcess(command, 0, stdout=output)

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/'source.elf'
            source.write_bytes(b'original ELF')
            output = Path(tmp)/'collection'
            argv = ['sweep.py', str(source), '--board', 'h750', '--output', str(output),
                    '--control-every', '2']
            server = mock.Mock()
            server.poll.return_value = None
            with (mock.patch.object(sweep.subprocess, 'check_output', side_effect=check_output),
                  mock.patch.object(sweep.subprocess, 'run', side_effect=run),
                  mock.patch.object(sweep.subprocess, 'Popen', return_value=server) as popen,
                  mock.patch.object(sweep.time, 'sleep'), mock.patch('builtins.print')):
                with mock.patch('sys.argv', argv), self.assertRaisesRegex(RuntimeError, 'timed out'):
                    sweep.main()
                checkpoint = json.loads((output/'checkpoint.json').read_text())
                self.assertEqual(checkpoint['completed_batches'], fail_on-1)
                interrupted = f'{fail_on-1:06d}'
                self.assertEqual((output/'gdb'/f'{interrupted}.log').read_text(), 'partial GDB output')
                with (output/'results.jsonl').open('a') as stream:
                    stream.write(f'{{"batch":{fail_on-1},"kind":"begin"}}\n'
                                 f'{{"batch":{fail_on-1},')
                source.write_bytes(b'rebuilt source ELF must not replace snapshot')
                fail = False
                with mock.patch('sys.argv', [*argv, '--resume']):
                    sweep.main()
                metadata = json.loads((output/'plan.json').read_text())
                complete = json.loads((output/'checkpoint.json').read_text())['completed_batches']
                self.assertEqual(complete, len(metadata['batches']))
                records = [json.loads(line) for line in (output/'results.jsonl').read_text().splitlines()]
                for batch in range(complete):
                    self.assertEqual(sum(r['batch'] == batch and r['kind'] == 'begin' for r in records), 1)
                    self.assertEqual(sum(r['batch'] == batch and r['kind'] == 'end' for r in records), 1)
                for batch in metadata['batches']:
                    if batch['phase'].startswith('instructions/'):
                        self.assertEqual(len(batch['pairs']), 1)
                        self.assertLessEqual(len(batch['points']), 2)
                        self.assertTrue(all(p['pc'] < 0x8001050 for p in batch['points']))
                self.assertEqual((output/'firmware.elf').read_bytes(), b'original ELF')
                self.assertIn('verify_image', (output/'gdb'/f'{interrupted}.gdb').read_text())
                placements = [json.loads(line) for line in (output/'breakpoints.jsonl').read_text().splitlines()]
                self.assertTrue(any(r['role'] == 'guard' for r in placements))
                self.assertEqual(len(list((output/'gdb').glob('*.log'))), complete)
                popen.reset_mock()
                with mock.patch('sys.argv', [*argv, '--resume']):
                    sweep.main()
                popen.assert_not_called()

    def test_counter_wrap_and_repeated_hits(self):
        events = sweep.parse_measurement('SWEEP begin 4294967290\n'
                                         'SWEEP hit 0x1000 4\n'
                                         'SWEEP hit 0x1000 14\n'
                                         'SWEEP end 0x2000 24\n')
        self.assertEqual([e['cycles'] for e in events], [10, 20, 30])
        self.assertEqual([e['pc'] for e in events], [0x1000, 0x1000, 0x2000])
        self.assertEqual(events[-1]['kind'], 'end')
        with self.assertRaises(RuntimeError):
            sweep.parse_measurement('SWEEP begin 10\nSWEEP hit 0x1000 20\n')


if __name__ == '__main__':
    unittest.main()
