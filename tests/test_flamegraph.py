"""Call counts count entries; inclusive costs are finalized once, not per tick."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location(
    'flamegraph', Path(__file__).resolve().parents[1]/'harness/flamegraph.py')
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def children(n):
    return {c['name']: c for c in n['children']}


class FlameGraphTests(unittest.TestCase):
    def test_repeated_calls_and_instruction_executions(self):
        graph = MODULE.FlameGraph()
        for _ in range(2):
            graph.add(0, 0x100, 0x200, 'caller', 'callee', 'bl', '', 4, 3)
            graph.add(0, 0x200, 0x202, 'callee', 'callee', 'adds', '', 2, 1)
            graph.add(0, 0x202, 0x104, 'callee', 'caller', 'bx', 'lr', 2, 3)
            graph.add(0, 0x104, 0x100, 'caller', 'caller', 'b', '', 2, 3)
        packed = graph.packed_regions()[0]
        caller = children(packed)['caller']
        callee = children(caller)['callee']
        self.assertEqual(caller['count'], 1)
        self.assertEqual(callee['count'], 2)
        self.assertEqual(callee['value'], 8)
        self.assertTrue(all(n['count'] == 2 for n in callee['children']))
        self.assertEqual(packed['value'], 20)

    def test_tail_call_keeps_return_address(self):
        graph = MODULE.FlameGraph()
        graph.add(0, 0x100, 0x200, 'caller', 'callee', 'bl', '', 4, 3)
        graph.add(0, 0x200, 0x300, 'callee', 'tail', 'b', '', 2, 3)
        graph.add(0, 0x300, 0x104, 'tail', 'caller', 'bx', 'lr', 2, 3)
        graph.add(0, 0x104, 0x106, 'caller', 'caller', 'adds', '', 2, 1)
        caller = children(graph.packed_regions()[0])['caller']
        self.assertEqual(caller['count'], 1)
        self.assertEqual(children(caller)['callee']['count'], 1)
        self.assertEqual(children(caller)['tail']['count'], 1)

    def test_new_sample_counts_another_entry_without_another_tree(self):
        graph = MODULE.FlameGraph([2, 1])
        for region in range(3):
            graph.add(region, 0x100, 0x102, 'f', 'f', 'adds', '', 2, 1)
        self.assertEqual(len(graph.regions), 2)
        first, second = (graph.packed_regions()[i] for i in range(2))
        self.assertEqual(first['count'], 2)
        self.assertEqual(children(first)['f']['count'], 2)
        self.assertEqual(first['value'], 2)
        self.assertEqual(second['count'], 1)
        self.assertEqual(second['value'], 1)

    def test_recursive_calls_match_deepest_return_address(self):
        graph = MODULE.FlameGraph([1])
        graph.add(0, 0x100, 0x100, 'f', 'f', 'bl', '', 4, 3)
        graph.add(0, 0x100, 0x100, 'f', 'f', 'bl', '', 4, 3)
        graph.add(0, 0x100, 0x104, 'f', 'f', 'bx', '', 2, 3)
        graph.add(0, 0x104, 0x104, 'f', 'f', 'bx', '', 2, 3)
        graph.add(0, 0x104, 0x106, 'f', 'f', 'adds', '', 2, 1)
        root = children(graph.packed_regions()[0])['f']
        middle = children(root)['f']
        inner = children(middle)['f']
        self.assertEqual((root['value'], middle['value'], inner['value']), (13, 9, 3))
        self.assertEqual((root['count'], middle['count'], inner['count']), (1, 1, 1))

    def test_return_can_skip_frames(self):
        graph = MODULE.FlameGraph([1])
        graph.add(0, 0x100, 0x200, 'a', 'b', 'bl', '', 4, 3)
        graph.add(0, 0x200, 0x300, 'b', 'c', 'bl', '', 4, 3)
        graph.add(0, 0x300, 0x104, 'c', 'a', 'bx', '', 2, 3)
        graph.add(0, 0x104, 0x106, 'a', 'a', 'adds', '', 2, 1)
        root = children(graph.packed_regions()[0])['a']
        self.assertEqual(root['count'], 1)
        self.assertEqual(root['value'], 10)
        self.assertEqual(children(root)['0x00000104: adds ']['value'], 1)

    def test_unexecuted_frame_is_not_displayed(self):
        graph = MODULE.FlameGraph([1])
        graph.add(0, 0x100, 0x200, 'caller', 'mark_end', 'bl', '', 4, 3)
        caller = children(graph.packed_regions()[0])['caller']
        self.assertNotIn('mark_end', children(caller))

    def test_final_totals_are_memoized_and_invalidated_on_add(self):
        graph = MODULE.FlameGraph([1])
        graph.add(0, 0x100, 0x102, 'f', 'f', 'adds', '', 2, 1)
        packed = graph.packed_regions()
        self.assertIs(packed, graph.packed_regions())
        graph.add(0, 0x102, 0x104, 'f', 'f', 'adds', '', 2, 2)
        self.assertIsNot(packed, graph.packed_regions())
        self.assertEqual(graph.packed_regions()[0]['value'], 3)
        self.assertEqual(packed[0]['value'], 1)

    def test_implicit_counts_and_repeated_write(self):
        graph = MODULE.FlameGraph()
        for region in range(4):
            graph.add(region, 0x100, 0x102, 'f', 'f', 'adds', '', 2, 1)
        names = [['one'], ['two']]
        results = {name: dict(n=2, series=[[1, 1, 1, 1]] * 2) for name in ('one', 'two')}
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp)/'fake.elf'
            elf.write_bytes(b'test')
            output = Path(tmp)/'graph.html'
            graph.write(output, names, results, elf, 1)
            first = output.read_text()
            graph.write(output, names, results, elf, 1)
            self.assertEqual(first, output.read_text())
        self.assertEqual(len(graph.regions), 2)
        self.assertEqual(graph.packed_regions()[0]['value'], 2)


if __name__ == '__main__':
    unittest.main()
