"""Keep operand timing classes independent of code addresses and workloads."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'harness/device'))
import integer_fit


class IntegerFitTests(unittest.TestCase):
    def test_fit_operand_buckets_and_multiply_widths(self):
        manifest=[dict(elf='elf',trace='trace',samples=[[0,'hardware']])]
        actual=[[(False,1,1,1,2),(True,100,3,3,4)]]
        visits=[('udiv','r0, r1, r2',5),('sdiv','r0, r3, r4',4),
                ('mla','r0, r1, r2, r3',2),('mls','r0, r1, r2, r3',1),
                ('umull','r0, r1, r2, r3',2)]
        with patch.object(integer_fit,'operand_regions',return_value=actual), \
             patch.object(integer_fit,'hardware_visits',return_value=iter(visits)):
            result=integer_fit.fit(manifest)
        self.assertEqual(result['division']['33']['mean'],5)
        self.assertEqual(result['division']['1153']['mean'],4)
        self.assertEqual(result['multiply']['mul.short']['mean'],1.5)
        self.assertEqual(result['multiply']['mul.long']['mean'],2)
        self.assertEqual(result['sources'][0]['divisions'],2)

    def check_mismatch(self, actual, visits, message):
        with patch.object(integer_fit,'operand_regions',return_value=[actual]), \
             patch.object(integer_fit,'hardware_visits',return_value=iter(visits)):
            with self.assertRaisesRegex(ValueError,message):
                integer_fit.fit([dict(elf='elf',trace='trace',samples=[[0,'hardware']])])

    def test_visit_count_must_match(self):
        self.check_mismatch([], [('udiv','r0, r1, r2',5)], 'counts differ')

    def test_signedness_must_match(self):
        self.check_mismatch([(True,1,1,1,2)], [('udiv','r0, r1, r2',5)], 'signedness differs')

    def test_operand_registers_must_match(self):
        self.check_mismatch([(False,1,1,2,3)], [('udiv','r0, r1, r2',5)], 'registers differ')


if __name__=='__main__':unittest.main()
