"""Deterministic checks for the approximate F411 cost and fetch rules."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'harness'))
from f411 import FetchModel, fp_cost, literal_address, NO_LITERAL


class F411Tests(unittest.TestCase):
    def test_fp_instructions_do_not_fall_back_to_one_cycle(self):
        self.assertEqual(fp_cost('vdiv.f32', 's0, s1, s2'), (14, 14, 16))
        self.assertEqual(fp_cost('vsqrt.f32', 's0, s1'), (14, 14, 16))
        self.assertEqual(fp_cost('vfma.f32', 's0, s1, s2'), (3, 3, 5))
        self.assertEqual(fp_cost('vmul.f32', 's0, s1, s2'), (1, 2, 3))
        self.assertEqual(fp_cost('vcvtle.f32.s32', 's0, s0'), (1, 2, 3))
        self.assertEqual(fp_cost('vpush', '{d8-d10}'), (7, 7, 8))
        self.assertIsNone(fp_cost('add', 'r0, r1'))

    def test_instruction_cache_hit_conflict_and_line_crossing(self):
        model = FetchModel(3)
        self.assertEqual(model.access(0, 2), (3, [0, 1, 0, 0, 0]))
        self.assertEqual(model.access(2, 2), (0, [1, 0, 0, 0, 0]))
        self.assertEqual(model.access(1024, 2), (3, [0, 1, 0, 0, 0]))
        self.assertEqual(model.access(0, 2), (3, [0, 1, 0, 0, 0]))
        self.assertEqual(model.access(14, 4), (3, [1, 1, 0, 0, 0]))

    def test_ram_fetch_and_literal_cache_are_separate(self):
        model = FetchModel(3)
        self.assertEqual(model.access(0x20000000, 2, 0x80), (4, [0, 0, 0, 1, 1]))
        self.assertEqual(model.access(0x20000002, 4, 0x80), (1, [0, 0, 1, 0, 1]))
        self.assertEqual(model.access(0x20000006, 2, 0x100), (3, [0, 0, 0, 1, 0]))
        self.assertEqual(model.access(0x20000008, 2, 0x80), (4, [0, 0, 0, 1, 1]))

    def test_zero_wait_states_still_count_misses_and_ram_words(self):
        model = FetchModel(0)
        self.assertEqual(model.access(0, 2), (0, [0, 1, 0, 0, 0]))
        self.assertEqual(model.access(0x20000000, 4), (1, [0, 0, 0, 0, 1]))

    def test_literal_address_is_pool_location_not_loaded_pointer(self):
        self.assertEqual(literal_address('ldr', 'r0, [pc, #8] @ (80 <main+0x10>)'), 0x80)
        self.assertEqual(literal_address('vldr', 's0, [pc, #8] @ 80 <main+0x10>'), 0x80)
        self.assertEqual(literal_address('ldr', 'r0, [r1]'), NO_LITERAL)
