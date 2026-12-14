"""Keep normal self-timing comparisons raw and align inputs before averaging."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'harness/device'))
from compare_normal import compare, markdown


def normal(cycles):
    return dict(status=2, exit_code=0, clock_hz=64000000, count=len(cycles),
                overhead_subtracted=False, cycles=cycles,
                groups=[dict(name='fixture', start=0, count=len(cycles))])


MODEL = {'fixture': dict(n=2, series=[[5, 5, 12, 20], [5, 5, 24, 30]])}


class CompareNormalTests(unittest.TestCase):
    def test_medians_count_each_input_once_without_subtracting_overhead(self):
        runs = [normal([10, 20]), normal([11, 22]), normal([90, 90])]
        report = compare(runs, MODEL)
        group = report['groups'][0]
        self.assertEqual((group['hardware_mean'], group['model_mean']), (16.5, 18))
        self.assertAlmostEqual(group['error_percent'], 100*(18/16.5-1))
        self.assertEqual(group['inputs'][0]['hardware'], [10, 11, 90])
        self.assertIn('+9.09%', markdown(report))
        self.assertIn('boundaries differ', report['semantics'])

    def test_failed_audit_or_subtracted_values_are_rejected(self):
        for field, value in [('status', 3), ('exit_code', 1), ('overhead_subtracted', True)]:
            run = normal([10, 20]); run[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare([run], MODEL)

    def test_group_and_count_mismatches_are_rejected(self):
        for change in ['name', 'start', 'count', 'array']:
            run = normal([10, 20])
            if change == 'name': run['groups'][0]['name'] = 'other'
            if change == 'start': run['groups'][0]['start'] = 1
            if change == 'count': run['groups'][0]['count'] = 1
            if change == 'array': run['count'] = 3
            with self.subTest(change=change), self.assertRaises(ValueError):
                compare([run], MODEL)
        with self.assertRaises(ValueError):
            compare([normal([10, 20]), normal([10])], MODEL)

    def test_clock_mismatch_is_rejected(self):
        first, second = normal([10, 20]), normal([10, 20])
        second['clock_hz'] = 80000000
        with self.assertRaisesRegex(ValueError, 'different core clocks'):
            compare([first, second], MODEL)

    def test_invalid_model_bands_are_rejected(self):
        for series in [[5, 5, float('nan'), 20], [5, 15, 12, 20]]:
            model = deepcopy(MODEL); model['fixture']['series'][0] = series
            with self.subTest(series=series), self.assertRaises(ValueError):
                compare([normal([10, 20])], model)

    def test_zero_hardware_does_not_divide_by_zero(self):
        group = compare([normal([0, 0])], MODEL)['groups'][0]
        self.assertIsNone(group['error_percent'])


if __name__ == '__main__':
    unittest.main()
