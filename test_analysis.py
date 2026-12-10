"""Regression checks for path aggregation and group comparison."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from analysis import compare, read_paths, read_snt_paths, summarize


class AnalysisTests(unittest.TestCase):
    """Exercise the bundled sample and an invalid column mapping."""

    def setUp(self):
        """Read the sample files using their documented columns."""
        self.samples = Path(__file__).parent / "examples"
        self.columns = ("Neuron", "Path", "Length")
        self.control = read_paths(self.samples / "control.csv", "Control", *self.columns)
        self.treatment = read_paths(
            self.samples / "treatment.csv", "Treatment", *self.columns
        )

    def test_metrics(self):
        """C1 has three paths with lengths of 10, 20, and 30."""
        c1 = summarize(self.control).set_index("neuron").loc["C1"]
        self.assertEqual(
            list(c1[["path_count", "total_length", "mean_length", "max_length"]]),
            [3, 60, 20, 30],
        )

    def test_welch(self):
        """Compare both groups and adjust the four raw p-values."""
        neurons = summarize(pd.concat([self.control, self.treatment]))
        summary, tests = compare(neurons, independent=True)
        self.assertEqual(len(summary), 8)
        self.assertEqual(len(tests), 4)
        self.assertTrue(tests["p_raw"].between(0, 1).all())
        self.assertTrue((tests["p_bonferroni"] >= tests["p_raw"]).all())
        self.assertTrue(compare(neurons, independent=False)[1].empty)

    def test_missing_column(self):
        """Reject mappings to absent CSV headers."""
        with self.assertRaisesRegex(ValueError, "missing columns"):
            read_paths(self.samples / "control.csv", "Control", "Cell", "Path", "Length")

    def test_snt_mapping(self):
        """Join by ID regardless of row order and reject invalid assignments."""
        with TemporaryDirectory() as folder:
            raw = Path(folder) / "raw.csv"
            mapping = Path(folder) / "mapping.csv"
            raw.write_text("PathID,PathLength,PathLengthUnits\n1,12,µm\n2,24,µm\n")
            mapping.write_text("PathID,Neuron\n2,N2\n1,N1\n")
            paths = read_snt_paths(raw, mapping, "Test", "µm").set_index("neuron")
            self.assertEqual(paths.loc["N1", "length"], 12)
            self.assertEqual(paths.loc["N2", "length"], 24)
            with self.assertRaisesRegex(ValueError, "PathLengthUnits"):
                read_snt_paths(raw, mapping, "Test", "mm")
            for records, message in [
                ("1,N1\n1,N2\n", "duplicate PathID"),
                ("1,N1\n", "Missing assignments"),
                ("1,N1\n2,N2\n3,N3\n", "Unknown PathID"),
                ("1,N1\n2,\n", "blank neuron"),
            ]:
                with self.subTest(message=message):
                    mapping.write_text("PathID,Neuron\n" + records)
                    with self.assertRaisesRegex(ValueError, message):
                        read_snt_paths(raw, mapping, "Test", "µm")
