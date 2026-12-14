"""Fit one dynamic visit, not three copies of the repeated measurement."""
import csv
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'harness/device'))
from f32_fit import fit


class F32FitTests(unittest.TestCase):
    def make_capture(self, root, different_path=False):
        folder=root/'fixture/sample-0000'
        folder.mkdir(parents=True)
        (folder/'firmware.elf').write_bytes(b'fixture')
        plan=dict(status='complete',board='h723',completed_runs=3,sample=0,
                  elf_sha256=hashlib.sha256(b'fixture').hexdigest())
        (folder/'plan.json').write_text(json.dumps(plan))
        with (folder/'steps.tsv').open('w') as stream:
            writer=csv.DictWriter(stream,delimiter='\t',fieldnames=[
                'run','previous_pc','previous_instruction','raw_step_cycles'])
            writer.writeheader()
            for run,cycles in enumerate([12,14,12]):
                writer.writerow(dict(run=run,previous_pc='0x1000',
                    previous_instruction='vmul.f32 s0, s1, s2',raw_step_cycles=cycles))
                writer.writerow(dict(run=run,previous_pc='0x1008' if different_path and run==1 else '0x1004',
                    previous_instruction='vmul.f64 d0, d1, d2',raw_step_cycles=17))
        return folder

    def test_median_counts_each_visit_once_and_excludes_fp64(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.make_capture(root)
            data=fit(root)
            self.assertEqual(set(data['classes']), {'fp.mul.f32'})
            row=data['classes']['fp.mul.f32']
            self.assertEqual(row['visits'],1)
            self.assertEqual(row['mean'],1)
            self.assertEqual(row['histogram'],{1:1})
            self.assertEqual(row['fixtures'],{'fixture':dict(visits=1,mean=1)})
            self.assertTrue(data['subtraction_is_assumed'])

    def test_repeated_paths_must_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.make_capture(root,different_path=True)
            with self.assertRaisesRegex(ValueError,'paths differ'):
                fit(root)

    def test_firmware_must_match_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=self.make_capture(root)
            (folder/'firmware.elf').write_bytes(b'wrong firmware')
            with self.assertRaisesRegex(ValueError,'hash differs'):
                fit(root)

    def test_no_silent_empty_fit(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,'no completed'):
                fit(Path(tmp))


if __name__=='__main__':
    unittest.main()
