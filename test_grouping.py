"""Tests for graph-based grouping."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
from grouping import suggest_groups, compare_assignments, COORDS


class GroupingTests(unittest.TestCase):
    """Check transitive connections, isolated paths and invalid inputs."""

    def test_components(self):
        """A-B-C chain joins even when A and C are not directly adjacent."""
        with TemporaryDirectory() as folder:
            file = Path(folder) / 'raw.csv'
            rows = [['1', 0, 0, 0, 1, 0, 0], ['2', 2, 0, 0, 3, 0, 0],
                    ['3', 4, 0, 0, 5, 0, 0], ['4', 100, 0, 0, 101, 0, 0]]
            pd.DataFrame(rows, columns=['PathID', *COORDS]).to_csv(file, index=False)
            mapping, edges = suggest_groups(file, 1)
            self.assertEqual(mapping.Neuron.tolist(), ['S1', 'S1', 'S1', 'S2'])
            self.assertEqual(len(edges), 2)
            with self.assertRaises(ValueError):
                suggest_groups(file, 0)
            rows[0][1] = 'bad'
            pd.DataFrame(rows, columns=['PathID', *COORDS]).to_csv(file, index=False)
            with self.assertRaisesRegex(ValueError, 'Invalid coordinates'):
                suggest_groups(file, 1)

    def test_comparison(self):
        """Group names do not affect pairwise agreement."""
        a = pd.DataFrame({'PathID': ['1', '2', '3'], 'Neuron': ['A', 'A', 'B']})
        b = pd.DataFrame({'PathID': ['1', '2', '3'], 'Neuron': ['X', 'X', 'Y']})
        self.assertEqual(compare_assignments(a, b), dict(true_positive=1,
                         false_positive=0, false_negative=0, true_negative=2))
