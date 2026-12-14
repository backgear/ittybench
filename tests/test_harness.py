"""Optional integration checks for the reusable Cortex-M3 trace scaffold."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
QB = ROOT / 'harness'
TC = Path(os.environ['QB_TOOLCHAIN']) if os.environ.get('QB_TOOLCHAIN') else None
HAS_CC = (TC / 'arm-none-eabi-gcc').exists() if TC else bool(shutil.which('arm-none-eabi-gcc'))


@unittest.skipUnless(shutil.which('qemu-system-arm') and HAS_CC,
                     'optional QEMU and ARM toolchain required')
class QemuBenchTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc') and shutil.which('pkg-config') and Path('/usr/include/qemu-plugin.h').exists(),
                         'optional QEMU plugin development headers required')
    def test_m3_sram_plugin_text_and_replay_agree(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            elf = directory/'ram.elf'
            env = dict(os.environ, QB_CPU='m3', QB_PC_TRACE=str(directory/'ram.pcs'))
            subprocess.run(['bash', '-c',
                '. "$1/harness/env.sh"; "$QB_CC" $QB_CFLAGS -T "$1/examples/drdro-isr/link.ld" '
                '-nostartfiles --specs=nano.specs -Wl,--gc-sections "$QB/start.c" '
                '"$1/tests/fixtures/m3_ram.c" -o "$2" -lm',
                'bash', str(ROOT), str(elf)], env=env, check=True, capture_output=True)
            for ws in ('0', '1', '2'):
                with self.subTest(ws=ws):
                    env['QB_WS'] = ws
                    results = []
                    for runner in ('run.sh', 'run_fast.sh'):
                        prefix = directory/runner
                        subprocess.run([str(QB/runner), str(elf), str(prefix)], env=env,
                                       check=True, capture_output=True)
                        results.append(json.loads(Path(str(prefix)+'.json').read_text()))
                    args = ['python3', str(QB/'count.py'), str(elf), '-',
                            str(directory/'run_fast.sh.out'), '--ws', ws,
                            '--pc-trace', env['QB_PC_TRACE'],
                            '--call-events', str(directory/'events.json'), '--event-bands']
                    replay = subprocess.run(args, env=env, check=True, capture_output=True, text=True)
                    self.assertEqual(results[0], results[1])
                    self.assertEqual(results[1], json.loads(replay.stdout))
                    cycles = results[1]['ram']['cycles']
                    self.assertEqual(cycles['model'], 'cortex-m3-system-fetch-v1')
                    self.assertGreater(cycles['mean_sram_fetch_cycles'], 0)
                    historical = subprocess.run(args+['--m3-sram-fetch'], env=env,
                                                check=True, capture_output=True, text=True)
                    old = json.loads(historical.stdout)['ram']
                    self.assertEqual(old['cycles']['model'], 'cortex-m3-sram-fetch-experiment')
                    self.assertEqual([s[0] for s in old['series']],
                                     [s[0] for s in results[1]['ram']['series']])

    def test_compiler_error_is_not_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(['bash', '-c', '. "$1/env.sh"; qb_link "$2/x.elf" "$2/missing.c"',
                                     'bash', str(QB), tmp], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)

    def test_simulator_failure_does_not_publish_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            for runner in ('run.sh', 'run_fast.sh'):
                with self.subTest(runner=runner):
                    prefix = Path(tmp)/'bad'
                    prefix.with_suffix('.json').write_text('stale result')
                    result = subprocess.run([str(QB/runner), str(prefix)+'.elf', str(prefix)],
                                            capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(prefix.with_suffix('.json').exists())

    @unittest.skipUnless(shutil.which('cc') and shutil.which('pkg-config') and Path('/usr/include/qemu-plugin.h').exists(),
                         'optional QEMU plugin development headers required')
    def test_fast_counter_matches_text_tracer(self):
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp)/'check.elf'
            subprocess.run(['bash', '-c', '. "$1/env.sh"; qb_link "$2" -DQB_SELF_CHECK_QEMU "$1/selfcheck.c"',
                            'bash', str(QB), str(elf)], check=True, capture_output=True)
            for ws in ('0', '1', '2'):
                with self.subTest(ws=ws):
                    env = dict(os.environ, QB_WS=ws)
                    results = []
                    for runner in ('run.sh', 'run_fast.sh'):
                        prefix = Path(tmp)/runner
                        subprocess.run([str(QB/runner), str(elf), str(prefix)], env=env,
                                       check=True, capture_output=True)
                        results.append(json.loads(Path(str(prefix)+'.json').read_text()))
                    self.assertEqual(*results)

    @unittest.skipUnless(shutil.which('cc') and shutil.which('pkg-config') and Path('/usr/include/qemu-plugin.h').exists(),
                         'optional QEMU plugin development headers required')
    def test_m4f_and_m7_plugin_text_and_replay_agree(self):
        for cpu in ('m4f', 'm7'):
            with self.subTest(cpu=cpu):
                self.check_fp_profile(cpu)

    @unittest.skipUnless(shutil.which('cc') and shutil.which('pkg-config') and Path('/usr/include/qemu-plugin.h').exists(),
                         'optional QEMU plugin development headers required')
    def test_m7_integer_dependencies_and_division_operands(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp);elf=directory/'integer.elf'
            env=dict(os.environ,QB_CPU='m7',QB_PC_TRACE=str(directory/'integer.pcs'))
            subprocess.run(['bash','-c','. "$1/env.sh"; qb_link "$2" "$3"',
                'bash',str(QB),str(elf),str(ROOT/'tests/fixtures/m7_integer.c')],
                env=env,check=True,capture_output=True)
            results=[]
            for runner in ('run.sh','run_fast.sh'):
                prefix=directory/runner
                subprocess.run([str(QB/runner),str(elf),str(prefix)],env=env,
                    check=True,capture_output=True)
                results.append(json.loads(Path(str(prefix)+'.json').read_text()))
            self.assertEqual(*results)
            args=['python3',str(QB/'count.py'),str(elf),'-',
                  str(directory/'run_fast.sh.out'),'--cpu','m7','--pc-trace',env['QB_PC_TRACE']]
            replay=subprocess.run(args+['--instruction-log',str(directory/'instructions.jsonl')],
                                  check=True,capture_output=True,text=True)
            self.assertEqual(json.loads(replay.stdout),results[0])
            rows=[json.loads(line) for line in (directory/'instructions.jsonl').read_text().splitlines()]
            instructions=[r for r in rows if r['kind']=='instruction']
            self.assertTrue(any(r['load_use'] for r in instructions))
            divs=[r for r in instructions if r['division_operands'] is not None]
            self.assertEqual(len(divs),2)
            self.assertEqual([r['division_operands'] for r in divs],[[0,3],[0,3]])
            self.assertEqual([r['division_bucket'] for r in divs],[1,1025])
            self.assertEqual([r['division_calibrated'] for r in divs],[False,True])
            for previous,current in zip(instructions,instructions[1:]):
                if ': str ' in previous['disassembly'] and ': ldr ' in current['disassembly']:
                    self.assertFalse(current['load_use'])
            bad=directory/'bad.divs';bad.write_bytes(b'\0')
            failed=subprocess.run(args+['--division-trace',str(bad)],capture_output=True,text=True)
            self.assertNotEqual(failed.returncode,0)
            self.assertIn('truncated division operands',failed.stderr)
            bad.write_bytes(b'\0'*12)
            failed=subprocess.run(args+['--division-trace',str(bad)],capture_output=True,text=True)
            self.assertNotEqual(failed.returncode,0)
            self.assertIn('division operands do not match',failed.stderr)
            sidecar=Path(env['QB_PC_TRACE']+'.divs');saved=directory/'saved.divs'
            sidecar.rename(saved)
            try:
                fallback=subprocess.run(args,check=True,capture_output=True,text=True)
                self.assertEqual(json.loads(fallback.stdout)['integer']['cycles']['division_mode'],'fallback')
                self.assertIn('no division operands',fallback.stderr)
            finally:
                saved.rename(sidecar)
            old=directory/'old.regions'
            blob=(directory/'run_fast.sh.regions').read_bytes()
            old.write_bytes(b'2CBQ'+blob[4:])
            failed=subprocess.run(['python3',str(QB/'count.py'),str(elf),'-',
                str(directory/'run_fast.sh.out'),'--cpu','m7','--binary',str(old)],
                capture_output=True,text=True)
            self.assertNotEqual(failed.returncode,0)
            self.assertIn('incompatible plugin result',failed.stderr)

    def check_fp_profile(self, cpu):
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp)/'fp.elf'
            env = dict(os.environ, QB_CPU=cpu)
            subprocess.run(['bash', '-c', '. "$1/env.sh"; qb_link "$2" "$3"',
                            'bash', str(QB), str(elf), str(ROOT/'tests/fixtures/m4f.c')],
                           env=env, check=True, capture_output=True)
            for ws in ('0', '3', '5'):
                with self.subTest(ws=ws):
                    env['QB_WS'] = ws
                    env['QB_PC_TRACE'] = str(Path(tmp)/'fp.pcs')
                    results = []
                    for runner in ('run.sh', 'run_fast.sh'):
                        prefix = Path(tmp)/runner
                        subprocess.run([str(QB/runner), str(elf), str(prefix)], env=env,
                                       check=True, capture_output=True)
                        results.append(json.loads(Path(str(prefix)+'.json').read_text()))
                    replay = subprocess.run(['python3', str(QB/'count.py'), str(elf), '-',
                                             str(Path(tmp)/'run_fast.sh.out'), '--cpu', cpu,
                                             '--ws', ws, '--pc-trace', env['QB_PC_TRACE'],
                                             '--flamegraph', str(Path(tmp)/'fp.html'),
                                             '--instruction-log', str(Path(tmp)/'instructions.jsonl'),
                                             '--instruction-sample', '17',
                                             '--call-events', str(Path(tmp)/'events.json'),
                                             '--event-sample', '1', '--event-bands'],
                                            env=env, check=True, capture_output=True, text=True)
                    self.assertEqual(results[0], results[1])
                    self.assertEqual(results[1], json.loads(replay.stdout))
                    metadata, *instructions = [json.loads(line) for line in
                        (Path(tmp)/'instructions.jsonl').read_text().splitlines()]
                    events = json.loads((Path(tmp)/'events.json').read_text())['events']
                    sample = results[1]['fp']['series'][1]
                    self.assertEqual(events, [dict(name='mark_begin', cycles=0, cycles_lo=0, cycles_hi=0),
                                             dict(name='mark_end', cycles=sample[2],
                                                  cycles_lo=sample[1], cycles_hi=sample[3])])
                    self.assertEqual(metadata['sample'], 17)
                    self.assertEqual(metadata['cpu'], cpu)
                    series = results[1]['fp']['series'][17]
                    self.assertEqual(sum(row['kind'] == 'instruction' for row in instructions), series[0])
                    self.assertEqual([sum(row[key] for row in instructions)
                                      for key in ('low', 'estimated', 'high')], series[1:])
                    for row in instructions:
                        if row['kind'] == 'instruction':
                            for key in ('low', 'estimated', 'high'):
                                self.assertEqual(row[key], row['base_'+key]+row['memory_stall'])
                            self.assertEqual(len(row['memory_stats']), 5)
                            self.assertIsInstance(row['nonsequential_next'], bool)
                    self.assertEqual(instructions[-1]['cycles'], series[2])
                    self.assertEqual(instructions[0]['kind'], 'begin')
                    self.assertEqual(instructions[-1]['kind'], 'end')
                    self.assertIn('Cortex-M4F' if cpu == 'm4f' else 'Cortex-M7',
                                  (Path(tmp)/'fp.html').read_text())
                    cycles = results[1]['fp']['cycles']
                    self.assertEqual(cycles['model'], 'stm32f411-estimate-v1' if cpu == 'm4f'
                                     else 'stm32h7-dependency-v4')
                    self.assertGreater(cycles['mean_icache_hits'], 0)
                    self.assertEqual(cycles['mean_sram_fetch_cycles'], 0)

    def test_selfcheck_regions_and_cycle_bands(self):
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / 'check.elf'
            subprocess.run(['bash', '-c', '. "$1/env.sh"; qb_link "$2" -DQB_SELF_CHECK_QEMU "$1/selfcheck.c"',
                            'bash', str(QB), str(elf)], check=True, capture_output=True)
            prefix = Path(tmp) / 'counts'
            subprocess.run([str(QB / 'run.sh'), str(elf), str(prefix)], check=True, capture_output=True)
            result = json.loads(prefix.with_suffix('.json').read_text())
            self.assertEqual(set(result), {'udiv', 'flash_lines'})
            for group in result.values():
                self.assertEqual(group['n'], 32)
                self.assertEqual(group['cycles']['ws'], 2)
                for insns, low, estimate, high in group['series']:
                    self.assertGreater(insns, 0)
                    self.assertLessEqual(low, estimate)
                    self.assertLessEqual(estimate, high)
            self.assertFalse(prefix.with_suffix('.log').exists())


if __name__ == '__main__':
    unittest.main()
