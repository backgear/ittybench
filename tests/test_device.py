"""Check the hardware comparison without needing a probe."""
import configparser
import io
import importlib.util
import json
import shlex
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    'device_compare', Path(__file__).resolve().parents[1] / 'harness/device/compare.py')
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)

def load_helper(name):
    path = Path(__file__).resolve().parents[1] / f'harness/device/{name}.py'
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module

event_compare = load_helper('compare_events')
trace_trim = load_helper('trim_trace')
pc_trace = load_helper('trace_calls')
example_reports = load_helper('example_reports')


class DeviceComparisonTests(unittest.TestCase):
    def test_mean_band_width_and_paired_coverage(self):
        hardware = {'groups': {'case': [90, 130]}}
        model = {'case': {'n': 2, 'series': [[1, 80, 100, 120], [1, 80, 100, 120]]}}
        row, = compare.rows(hardware, model)
        self.assertIn('110.0 (90–130)', row)
        self.assertIn('100.0 (80.0–120.0)', row)
        self.assertIn('| 40.00% | yes; 1/2 | +10.00% | no |', row)

    def test_one_percent_is_relative_to_measurement(self):
        hardware = {'groups': {'case': [100]}}
        model = {'case': {'n': 1, 'series': [[1, 90, 101, 110]]}}
        self.assertTrue(compare.rows(hardware, model)[0].endswith('| yes |'))
        model['case']['series'][0][2] = 101.01
        self.assertTrue(compare.rows(hardware, model)[0].endswith('| no |'))

    def test_incomplete_or_mismatched_workloads_rejected(self):
        model = {'case': {'n': 2, 'series': [[1, 80, 100, 120]]}}
        with self.assertRaises(ValueError):
            compare.rows({'groups': {'case': [100]}}, model)
        with self.assertRaises(ValueError):
            compare.rows({'groups': {'other': [100]}}, model)

    def test_platformio_keeps_size_optimization(self):
        config = configparser.ConfigParser(interpolation=None)
        config.read(Path(__file__).resolve().parents[1] / 'harness/device/platformio.ini')
        self.assertIn('-Os', shlex.split(config['env']['build_flags']))
        self.assertNotIn('-Os', shlex.split(config['env']['build_unflags']))
        self.assertIn('-frecord-gcc-switches', shlex.split(config['env']['build_flags']))
        for env in ('m4f', 'm4f_f446', 'm7'):
            flags = shlex.split(config[f'env:{env}']['build_flags'])
            self.assertIn('-mfloat-abi=hard', flags)
            self.assertIn('-mfpu=fpv5-d16' if env == 'm7' else '-mfpu=fpv4-sp-d16', flags)

    def test_checked_in_entry_traces_match(self):
        directory = Path(__file__).resolve().parents[1] / 'docs/measurements/l152'
        model = json.loads((directory / 'after-model.json').read_text())
        total = model['random-short-retarget-after']['series'][0][2]
        for part in ('roots', 'detail', 'returns', 'copyloop', 'arithmetic'):
            with self.subTest(part=part):
                hardware = json.loads((directory / f'after-trace-{part}-hardware.json').read_text())
                estimate = json.loads((directory / f'after-trace-{part}-model.json').read_text())
                self.assertEqual([e['name'] for e in hardware['events']],
                                 [e['name'] for e in estimate['events']])
                self.assertEqual(estimate['events'][-1]['cycles'], total)
                for trace in (hardware, estimate):
                    cycles = [e['cycles'] for e in trace['events']]
                    self.assertEqual(cycles, sorted(cycles))

    def test_trim_preserves_prefix_through_selected_end(self):
        source = io.BytesIO(struct.pack('<7I', 1, 2, 99, 3, 4, 99, 5))
        destination = io.BytesIO()
        trace_trim.trim(source, destination, 99, 2)
        self.assertEqual(destination.getvalue(), struct.pack('<6I', 1, 2, 99, 3, 4, 99))
        with self.assertRaises(ValueError):
            trace_trim.trim(io.BytesIO(b'bad'), io.BytesIO(), 99, 1)
        with self.assertRaises(ValueError):
            trace_trim.trim(io.BytesIO(struct.pack('<I', 1)), io.BytesIO(), 99, 1)

    def test_scoped_comparison_ignores_events_after_return(self):
        def event(name, cycles):
            return dict(name=name, cycles=cycles)
        model = dict(sample=0, events=[event('mark_begin', 0), event('Append', 1),
                     event('point', 2), event('return', 3), event('point', 4), event('mark_end', 5)])
        hardware = dict(sample=0, scope='Append', scope_end='return', calls=[0],
                        events=[event('mark_begin', 0), event('Append#0', 1),
                                event('point#0', 2), event('return#0', 3)])
        self.assertEqual(len(event_compare.matched_events(hardware, model)), 4)
        hardware['sample'] = 1
        with self.assertRaises(ValueError):
            event_compare.matched_events(hardware, model)

    def test_checked_in_append_probes_match(self):
        directory = Path(__file__).resolve().parents[1] / 'docs/measurements/l152/append'
        for model_path in directory.glob('*-model.json'):
            hardware_path = model_path.with_name(model_path.name.replace('-model', '-hardware'))
            if hardware_path.exists():
                with self.subTest(probe=model_path.stem):
                    pairs = event_compare.matched_events(json.loads(hardware_path.read_text()),
                                                        json.loads(model_path.read_text()))
                    self.assertGreater(len(pairs), 1)

    def test_generated_example_timings(self):
        for project in ('servo-isr', 'drdro-isr'):
            text = example_reports.render(project)
            path = example_reports.ROOT/'examples'/project/'TIMINGS.md'
            self.assertEqual(path.read_text(), text)
            self.assertIn(compare.POLICY, text)
            self.assertIn('Estimated upper mean cycles', text)

    def test_copy_spot_check_upper_is_not_the_point(self):
        directory = example_reports.RECORDS/'l152'
        row = example_reports.spot_rows(directory)[0]
        self.assertIn('| 891 | 766 | 1,020 | -14.03% | yes |', row)

    def test_shell_render_runs_outside_checkout(self):
        script = example_reports.ROOT/'harness/device/validate.sh'
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([str(script), 'l152', '--render-only'], cwd=tmp,
                           check=True, capture_output=True, timeout=20)

    def test_drdro_group_offsets(self):
        log = 'disabled 64\nfractional-sync 64\nindex-accelerate-cap 64\nnegative-jog 64\njog-stop 64\n'
        self.assertEqual(pc_trace.group_sample(log, 'index-accelerate-cap', 0), 128)
        self.assertEqual(pc_trace.group_sample(log, 'jog-stop', 63), 319)
        with self.assertRaises(ValueError):
            pc_trace.group_sample(log, 'disabled', 64)
        with self.assertRaises(ValueError):
            pc_trace.group_sample(log, 'missing', 0)

    def test_ram_points_use_software_breakpoints(self):
        self.assertEqual(pc_trace.breakpoint_kind(0x20000004), 'break')
        self.assertEqual(pc_trace.breakpoint_kind(0x08000300), 'hbreak')
        self.assertEqual(pc_trace.breakpoint_kind(0x20000004, 'hardware'), 'hbreak')

    def test_h750_ram_points_use_hardware_breakpoints(self):
        self.assertEqual(pc_trace.breakpoint_kind(0x24000008, board='h750'), 'hbreak')
        self.assertEqual(pc_trace.breakpoint_kind(0x24000008, 'software', 'h750'), 'break')

    def test_saved_drdro_probes_match(self):
        directory = example_reports.RECORDS/'f446/drdro-probes'
        for group, sample in [('disabled', 0), ('index-accelerate-cap', 128)]:
            hardware = json.loads((directory/group/'hardware.json').read_text())
            model = json.loads((directory/group/'model.json').read_text())
            self.assertEqual(hardware['sample'], sample)
            self.assertTrue(hardware['image_verified'])
            self.assertEqual(len(event_compare.matched_events(hardware, model)), 4)
            placements = {p['name']: p['kind'] for p in hardware['placements']}
            self.assertEqual(placements, {'mark_begin': 'hbreak', 'mark_end': 'hbreak', 'entry': 'break', 'return': 'break'})

    def test_saved_l152_fetch_experiment_matches_acceptance_window(self):
        directory = example_reports.RECORDS/'l152'
        hardware = json.loads((directory/'drdro.json').read_text())
        baseline = json.loads((directory/'drdro-model.json').read_text())
        experiment = json.loads((directory/'drdro-sram-analysis/experiment.json').read_text())
        for name, measured in hardware['groups'].items():
            self.assertEqual([s[0] for s in baseline[name]['series']],
                             [s[0] for s in experiment[name]['series']])
            for actual, sample in zip(measured, experiment[name]['series']):
                delta = 100*(actual-sample[2])/sample[2]
                self.assertGreaterEqual(delta, -10)
                self.assertLessEqual(delta, 1)

    def test_fetch_experiment_rejects_other_profiles(self):
        result = subprocess.run([sys.executable, str(example_reports.ROOT/'harness/count.py'),
            'unused.elf', '-', 'unused.out', '--cpu', 'm4f', '--m3-sram-fetch'],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('replay-only M3 experiment', result.stderr)

    def test_saved_f446_build_matches_model_abi(self):
        directory = example_reports.RECORDS/'f446'
        for fixture in ('before', 'after', 'drdro'):
            hardware = json.loads((directory/f'{fixture}.json').read_text())
            self.assertIn('-mfloat-abi=hard', hardware['compiler_switches'])
            self.assertIn('-mfpu=fpv4-sp-d16', hardware['compiler_switches'])
            self.assertEqual(hardware['clock_hz'], 100000000)
            self.assertEqual(hardware['registers']['ID'] & 0xfff, 0x421)
            self.assertEqual(hardware['registers']['ACR'] & 0x70f, 0x703)

    def test_checked_in_samples(self):
        directory = Path(__file__).resolve().parents[1] / 'docs/measurements/l152'
        rendered = compare.render(directory)
        self.assertIn('1/7 regions meet', rendered)
        self.assertEqual((directory / 'README.md').read_text(), rendered)
