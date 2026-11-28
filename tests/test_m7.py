"""Check the H723 estimate's cache geometry and costs without QEMU."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'harness'))
from m7 import Cache, FetchModel, fp_cost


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
        self.assertEqual(fp_cost('vdiv.f32', 's0, s1, s2'), (14, 16, 20))
        self.assertEqual(fp_cost('vfma.f32', 's0, s1, s2'), (1, 3, 5))
        self.assertEqual(fp_cost('vpush', '{d8}'), (3, 3, 4))
        self.assertIsNone(fp_cost('add', 'r0, r1'))
