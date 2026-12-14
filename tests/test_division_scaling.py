"""Check that the repeat report subtracts only its explicit zero-work baseline."""
import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1]/'examples/division/scaling.py'
spec = importlib.util.spec_from_file_location('division_scaling', path)
scaling = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scaling)


class DivisionScalingTests(unittest.TestCase):
    def test_exact_linear_timings_preserve_raw_values_and_remove_fixed_cost(self):
        groups = []
        for repeats in scaling.REPEATS:
            rows = [dict(input=i, instructions=3+8*repeats,
                         hardware_median=19+cost*repeats, model=5+19*repeats)
                    for i, cost in enumerate((16, 17, 19, 23))]
            groups.append(dict(name=f'division-repeat-{repeats}', inputs=rows))
        text = scaling.render(dict(groups=groups))
        self.assertIn('| division-repeat-0 | 0 | 1 / 1 | 3 | 19 | 5.000 | — |', text)
        self.assertIn('| division-repeat-4 | 0 | 1 / 1 | 35 | 83 | 81.000 | 16.000 |', text)
        self.assertIn('|  | 3 | 4294967295 / 3 | 35 | 111 | 81.000 | 23.000 |', text)
        self.assertEqual(text.count('| Fixture |'), 1)
        self.assertEqual(text.count('| | | | | | | |'), 2)
        self.assertIn('loop setup/exit and measurement overhead', text)
        self.assertIn('remain unsubtracted', text)
        groups[0]['inputs'].pop()
        with self.assertRaises(ValueError):
            scaling.render(dict(groups=groups))


if __name__ == '__main__':
    unittest.main()
