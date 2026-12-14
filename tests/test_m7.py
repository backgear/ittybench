"""Check the H723 estimate's cache geometry and costs without QEMU."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'harness'))
from m7 import (SCALE, CONDS, Cache, FetchModel, cost, fp_cost, classify,
                register_info, division_key, division_cost)


class M7Tests(unittest.TestCase):
    def test_four_way_lru_and_32_byte_lines(self):
        cache = Cache()
        self.assertFalse(cache.access(0))
        self.assertTrue(cache.access(31))
        for n in range(1, 4):
            self.assertFalse(cache.access(n * 8192))
        self.assertTrue(cache.access(0))
        self.assertFalse(cache.access(4 * 8192))
        self.assertTrue(cache.access(0))
        self.assertFalse(cache.access(8192))

    def test_flash_and_cached_ram_fills(self):
        model = FetchModel(3)
        self.assertEqual(model.access(0, 2), (8, [0, 1, 0, 0, 0]))
        self.assertEqual(model.access(30, 4), (8, [1, 1, 0, 0, 0]))
        self.assertEqual(model.access(0x20000000, 4), (8, [0, 1, 0, 0, 8]))
        self.assertEqual(model.access(0x20000004, 4), (0, [1, 0, 0, 0, 0]))

    def test_fpu_profile(self):
        # H750 f64 and H723 f32 means, +2%, in 1/16 cycles.
        # Shared mov/status classes retain the original H750 measurements.
        self.assertEqual(fp_cost('vdiv.f64', 'd0, d1, d2'), (30, 31, 32))
        self.assertEqual(fp_cost('vsqrt.f64', 'd0, d1'), (30, 31, 32))
        self.assertEqual(fp_cost('vdiv.f32', 's0, s1, s2'), (6, 15.6875, 20))
        self.assertEqual(fp_cost('vfma.f32', 's0, s1, s2'), (3, 5.625, 7))
        self.assertEqual(fp_cost('vmul.f32', 's0, s1, s2'), (1, 1.6875, 4))
        self.assertEqual(fp_cost('vadd.f32', 's0, s1, s2'), (1, 1, 5))
        self.assertEqual(fp_cost('vldr', 's0, [r0]'), (1, 1.4375, 4))
        self.assertEqual(fp_cost('vcvt.s32.f32', 's0, s1'), (1, 2.1875, 3))
        self.assertEqual(fp_cost('vnmul.f32', 's0, s1, s2'), (3, 4.0625, 5))
        self.assertEqual(fp_cost('vmul.f64', 'd0, d1, d2'), (4, 5.875, 8))
        self.assertEqual(fp_cost('vmrs', 'APSR_nzcv, fpscr'), (1, 1.375, 2))
        self.assertEqual(fp_cost('vpop', '{d8-d15}'), (8, 8.75, 17))
        self.assertIsNone(fp_cost('add', 'r0, r1'))

    def test_integer_means(self):
        self.assertEqual(cost('bne.n', '8000 <x>', True, False, False), (1, 2, 5))
        self.assertEqual(cost('bne.n', '8000 <x>', False, False, False), (1, 1.1875, 1.1875))
        self.assertEqual(cost('bl', '8000 <x>', True, False, False), (1, 3.125, 5))
        self.assertEqual(cost('bx', 'lr', True, False, False), (4, 4.25, 5))
        self.assertEqual(cost('ldr', 'r0, [r1]', False, True, False), (2, 2.0625, 3))
        self.assertEqual(cost('ldr', 'r0, [r1]', False, False, False), (1, 1, 2))
        self.assertEqual(cost('push', '{r4, r5, r6, r7, lr}', False, False, False), (3, 3.4375, 5))
        self.assertEqual(cost('pop', '{r4, r5, r6, r7, pc}', True, False, False), (3, 6.8125, 10))
        self.assertEqual(cost('movgt', 'r0, #1', False, False, True), (1, 1.0625, 2))

    def test_conditional_branches_are_not_calls(self):
        # BLE, BLT, and BLS start with "bl" but do not write the link register.
        for condition in CONDS:
            for suffix in ('', '.n', '.w'):
                mn = 'b' + condition + suffix
                with self.subTest(mn=mn):
                    self.assertEqual(classify(mn, '8000 <x>', True, False, False)[0],
                                     'branch.taken')
                    self.assertEqual(cost(mn, '8000 <x>', True, False, False), (1, 2, 5))
                    self.assertEqual(classify(mn, '8000 <x>', False, False, False)[0],
                                     'branch.fallthrough')

    def test_link_branches_remain_calls(self):
        for mn, in_it in (('bl', False), ('bl.w', False), ('blx', False),
                          ('bleq', True), ('blne', True), ('blxeq', True)):
            with self.subTest(mn=mn):
                self.assertEqual(classify(mn, '8000 <x>', True, False, in_it)[0],
                                 'call.taken')
                self.assertEqual(cost(mn, '8000 <x>', True, False, in_it), (1, 3.125, 5))
        self.assertEqual(classify('blx', 'r3', True, False, False)[0], 'indirect')

    def test_load_address_dependencies_not_memory_adjacency(self):
        self.assertEqual(register_info('str.w', 'r2, [r3]')[:2], (0, 0))
        addr, dest, *_ = register_info('ldr', 'r2, [r3, r4, lsl #2]')
        self.assertEqual(addr, (1 << 3) | (1 << 4))
        self.assertEqual(dest, 1 << 2)
        independent, *_ = register_info('ldr', 'r1, [r5]')
        dependent, *_ = register_info('ldr', 'r1, [r2]')
        self.assertFalse(dest & independent)
        self.assertTrue(dest & dependent)
        self.assertEqual(register_info('ldr', 'pc, [pc]')[1], 0)
        self.assertEqual(register_info('ldr', 'fp, [sl], ip')[:2],
                         ((1 << 10) | (1 << 12), 1 << 11))

    def test_operand_sensitive_division_and_fallback(self):
        self.assertEqual(division_key(True, 0, 3), 1025)
        self.assertEqual(division_cost(1025), (2, 8.1875, 13))
        self.assertEqual(division_cost(division_key(False, 1, 1)), (2, 5.125, 13))
        self.assertEqual(division_key(True, -100, 3), division_key(True, 100, 3))
        self.assertEqual(division_key(True, 0x80000000, -1), 1537)
        self.assertEqual(division_cost(0), (2, 12.125, 13))
        self.assertEqual(register_info('sdiv', 'r0, sl, fp')[2:], (2, 10, 11))
        self.assertEqual(register_info('udiv', 'r0, r1, r2')[2:], (1, 1, 2))

    def test_short_and_wide_multiply_classes(self):
        for mn in ('mul.w', 'mla', 'mls', 'smulbb'):
            self.assertEqual(classify(mn, 'r0, r1, r2', False, False, False)[0], 'mul.short')
            self.assertEqual(cost(mn, 'r0, r1, r2', False, False, False)[1], 1.75)
        for mn in ('umull', 'smull', 'smlal', 'smlaldx', 'umaal'):
            self.assertEqual(classify(mn, 'r0, r1, r2, r3', False, False, False)[0], 'mul.long')
            self.assertEqual(cost(mn, 'r0, r1, r2, r3', False, False, False)[1], 2.0625)
        self.assertEqual(cost('muls', 'r0, r1', False, False, False)[1], 1)

    def test_costs_are_sixteenth_cycles_within_bands(self):
        cases = [('add', 'r0, r1'), ('vadd.f32', 's0, s1, s2'), ('vstr', 'd0, [r0]'),
                 ('stmdb', 'sp!, {r4-r11}'), ('vpush', '{s16-s19}'), ('tbb', '[pc, r0]')]
        for mn, ops in cases:
            for taken in (False, True):
                lo, est, hi = cost(mn, ops, taken, False, False)
                self.assertTrue(lo <= est <= hi)
                self.assertEqual(est * SCALE, int(est * SCALE))
