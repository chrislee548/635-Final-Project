# Neurite Morphology Analyzer

A Python desktop application that summarizes path-level measurements exported from Fiji SNT. It connects each path to its neuron ID, compares experimental groups, and exports an Excel workbook and a PNG plot.

## Setup

Use a Python installation with Tkinter available. From this directory, install the dependencies and launch the application:

```sh
python3 -m pip install -r requirements.txt
python3 app.py
```

## Prepare and analyze files

1. Use UTF-8, comma-delimited CSV files with one row per path. Each file needs a neuron ID column, a path ID column and a numeric path length column. If the export lacks a neuron ID, add one using your tracing records before analysis. Use the same column names and length units across the selected files.
2. In the app, enter the exact headers and unit. Click **Add CSVs by group** once for each group, select its files and enter the group name.
3. Leave Welch tests unchecked unless there are exactly two groups and the neurons are independent experimental observations. If neurons share an animal or culture that served as the experimental unit, use the descriptive results and analyze inference at the appropriate experimental level.
4. Click **Analyze and export**, select an output directory, and open the newly created report folder. Excel contains the path records, per-neuron metrics, group means and standard deviations, and optional tests. The plot displays individual neurons and group means.

A neuron ID is local to its source file. Combine paths upstream if a single neuron spans multiple CSVs. The program counts each included SNT path once. Decide which paths to include before importing, particularly if an export mixes branches, entire traces or other path types. Lengths are reported in the input unit without conversion. Neurons with no recorded paths are absent from path-only exports. Optional two-sided Welch tests report raw p-values and Bonferroni-adjusted p-values across the four metrics.

## Import a raw SNT export with a separate assignment table

Click **Add raw SNT + mapping**. First select a raw SNT CSV containing
`PathID`, `PathLength`, and `PathLengthUnits`. Then select a CSV with
headers `PathID,Neuron` and enter the experimental group. Use one mapping
per raw file. Each path must appear exactly once in both files. Assign
the same neuron ID to all paths belonging to that neuron. The app reports
missing or unknown IDs, duplicate IDs, blank values, and mismatched units.
The Paths worksheet records the mapping file used.

For the real-data demo, pair your original `CSV_15.csv` with
`examples/CSV_15_mapping.csv`, choose the group name `CSV_15`, keep the
unit at µm, and leave Welch tests disabled for this one-group sample.
Expect 32 paths across 10 neurons. N1 has four paths totaling 881.508 µm
when rounded to three decimals.

## Demo and tests

The files in `examples/` are synthetic and illustrate the expected input shape. Run the example with or without the GUI:

```sh
python3 app.py --demo .
python3 -m unittest -v
```

In the GUI, import `examples/control.csv` into Control and `examples/treatment.csv` into Treatment. The default headers match both files. Open the **Neurons** worksheet and find C1. Its three paths measure 10, 20 and 30 µm, so its path count, total, mean and maximum are 3, 60 µm, 20 µm and 30 µm respectively.

## Code layout

- `app.py` implements the Tkinter form and command-line demo.
- `analysis.py` validates the CSV data, aggregates measurements, compares groups, and exports the report.
- `test_analysis.py` checks aggregation, group comparisons, and invalid column mapping.

Dependencies are listed in `requirements.txt`. Record any additional external code used in the project here and at the relevant code location, and follow your course's rules for disclosing assistance.

## Semi-automatic neuron grouping

Click **Suggest neuron groups**, select a raw SNT CSV, and enter a positive
endpoint-distance threshold in the coordinate units. The default of 20 is
illustrative, not biologically validated. The algorithm compares all four
endpoint pairs for each pair of paths, creates an undirected adjacency list,
and uses iterative depth-first search to find connected components. Isolated
paths become individual groups. Double-click a row to correct its assignment,
save the reviewed mapping, then import it with **Add raw SNT + mapping**.
Review against the original image before interpreting results. Endpoint proximity
can miss interior connections or merge unrelated nearby paths; transitive links
can merge distant paths. Coordinate units must be consistent across axes.
The pairwise search takes O(n²) time and up to O(n²) graph storage.

`grouping.py` implements grouping and label-independent pairwise comparison;
`test_grouping.py` tests the new logic. To compare suggestions with the supplied
manual mapping, run from the project directory:

```python
import pandas as pd
from grouping import suggest_groups, compare_assignments
mapping, edges = suggest_groups('examples/CSV_15.csv', 20)
manual = pd.read_csv('examples/CSV_15_mapping.csv', dtype=str)
print(compare_assignments(mapping, manual))
```

The control and treatment examples are synthetic; CSV_15 is the supplied real
example. At threshold 20 the algorithm suggests 14 groups versus 10 manual
neurons, with 48 correctly grouped pairs, 17 incorrectly grouped pairs and 15
missed same-neuron pairs relative to the manual reference. This is not an
independent validation dataset.

Development disclosure: the grouping module, GUI integration and new tests
were drafted with ChatGPT assistance. Review and disclose this assistance
according to the instructors' academic integrity requirements before submission.
