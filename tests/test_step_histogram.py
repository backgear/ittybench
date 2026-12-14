"""Check histogram grouping without treating identical runs as new input visits."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'harness/device'))
from step_histogram import build_histograms, mnemonic, register_list, summarize, variant


def row(index, raw, estimate=1, low=1, high=1):
    return dict(index=index, pc=0x100+2*index, next_pc=0x102+2*index, size=2,
                label=f'function+{2*index}', assembly='adds r0, r1', raw=raw,
                model=dict(estimated=estimate, low=low, high=high,
                           base_estimated=estimate, base_low=low, base_high=high,
                           memory_stall=0, previous_ls=False, in_it=False))


class HistogramTests(unittest.TestCase):
    def test_width_merge_preserves_fp_precision_and_conditions(self):
        self.assertEqual(mnemonic('ldr.w r0, [r1]'), 'ldr')
        self.assertEqual(mnemonic('bne.n 100 <function>'), 'bne')
        self.assertEqual(mnemonic('vsubge.f64 d0, d1, d2'), 'vsubge.f64')
        self.assertEqual(mnemonic('vcvt.f64.f32 d0, s0'), 'vcvt.f64.f32')

    def test_register_count_and_pc_are_separate_from_words(self):
        self.assertEqual(register_list('pop {r4-r7, pc}'),
                         dict(count=5, words=5, pc=True, bank='GPR'))
        self.assertEqual(register_list('vpush {d8-d15}'),
                         dict(count=8, words=16, pc=False, bank='D'))
        self.assertEqual(register_list('stmdb sp!, {r4, sl, lr}')['count'], 3)

    def test_one_histogram_visit_per_repeated_execution_position(self):
        group = summarize('adds', [row(0, [12, 12, 12]), row(1, [13, 13, 13])], 11)
        self.assertEqual(group['visits'], 2)
        self.assertEqual(group['histogram'], [dict(cycles=1, visits=1), dict(cycles=2, visits=1)])
        self.assertEqual(group['modes'], [1, 2])
        self.assertEqual(group['mode_share'], 0.5)
        self.assertEqual(group['range'], [1, 2])

    def test_bands_are_checked_per_visit_not_against_envelope(self):
        rows = [row(0, [1], 4, 3, 5), row(1, [4], 1, 1, 1)]
        group = summarize('adds', rows, 0)
        self.assertEqual(group['base']['band'], [1, 5])
        self.assertEqual((group['base']['below'], group['base']['above']), (1, 1))
        self.assertEqual(group['range'], [1, 4])

    def test_branch_variant_uses_transition_not_condition_name(self):
        branch = row(0, [1])
        branch.update(assembly='bne.n 200 <function>', next_pc=0x200)
        self.assertEqual(variant(branch), 'bne · taken')
        branch['next_pc'] = branch['pc']+branch['size']
        self.assertEqual(variant(branch), 'bne · fall-through')

    def test_report_retains_board_and_zero_correction(self):
        source = dict(subtract=0, runs=[0], model={'cpu': 'm4f'}, board='l431', sample=0,
                      hardware_elf_sha256='test', rows=[row(0, [1])])
        result = build_histograms(source)
        self.assertEqual(result['board'], 'l431')
        self.assertEqual(result['subtract'], 0)
        self.assertTrue(result['repeat_deltas_identical'])
        self.assertEqual(result['groups']['mnemonic'][0]['range'], [1, 1])


if __name__ == '__main__':
    unittest.main()
