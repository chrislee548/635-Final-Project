"""Summarize SNT path measurements and export an auditable report."""

import re
from pathlib import Path

import numpy as np
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
import pandas as pd
from matplotlib.figure import Figure
from scipy.stats import ttest_ind


METRICS = ("path_count", "total_length", "mean_length", "max_length")


def read_paths(file, group, neuron_column, path_column, length_column):
    """Read one path-level CSV and validate identifiers and lengths."""
    columns = [neuron_column, path_column, length_column]
    if len(set(columns)) != 3 or not all(columns):
        raise ValueError("Enter three distinct CSV column names.")
    table = pd.read_csv(file, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    missing = set(columns) - set(table.columns)
    if missing:
        raise ValueError(f"{file.name}: missing columns {', '.join(sorted(missing))}")
    paths = table[columns].set_axis(["neuron", "path", "length"], axis=1)
    return validate_paths(paths, file, group)


def read_snt_paths(file, mapping_file, group, unit):
    """Join a raw SNT export with a complete one-to-one PathID mapping."""
    raw = pd.read_csv(file, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    mapping = pd.read_csv(
        mapping_file, dtype=str, keep_default_na=False, encoding="utf-8-sig"
    )
    for frame, required, source in [
        (raw, ["PathID", "PathLength", "PathLengthUnits"], file),
        (mapping, ["PathID", "Neuron"], mapping_file),
    ]:
        missing = set(required) - set(frame.columns)
        if missing:
            raise ValueError(f"{source.name}: missing columns {', '.join(sorted(missing))}")
        frame["PathID"] = frame["PathID"].str.strip()
        if frame.empty or frame["PathID"].eq("").any():
            raise ValueError(f"{source.name}: empty file or blank PathID.")
        duplicates = frame.loc[frame["PathID"].duplicated(), "PathID"].unique()
        if len(duplicates):
            raise ValueError(f"{source.name}: duplicate PathID: {', '.join(duplicates)}")
    raw_ids = set(raw["PathID"])
    mapped_ids = set(mapping["PathID"])
    issues = []
    if raw_ids - mapped_ids:
        issues.append("Missing assignments: " + ", ".join(sorted(raw_ids - mapped_ids)))
    if mapped_ids - raw_ids:
        issues.append("Unknown PathID: " + ", ".join(sorted(mapped_ids - raw_ids)))
    if issues:
        raise ValueError(f"{mapping_file.name}: " + "; ".join(issues))
    units = set(raw["PathLengthUnits"].str.strip().str.replace("μ", "µ"))
    if units != {unit.strip().replace("μ", "µ")}:
        raise ValueError(f"{file.name}: PathLengthUnits must match the selected unit.")
    joined = raw[["PathID", "PathLength"]].merge(
        mapping[["PathID", "Neuron"]], on="PathID", validate="one_to_one"
    )
    paths = joined[["Neuron", "PathID", "PathLength"]].set_axis(
        ["neuron", "path", "length"], axis=1
    )
    return validate_paths(paths, file, group).assign(mapping_source=str(mapping_file))


def validate_paths(paths, file, group):
    """Validate canonical path rows and retain their source and group."""
    paths = paths.apply(lambda col: col.str.strip())
    if paths.empty or paths[["neuron", "path"]].eq("").any().any():
        raise ValueError(f"{file.name}: empty file or blank neuron/path identifier.")
    if paths.duplicated(["neuron", "path"]).any():
        raise ValueError(f"{file.name}: duplicate neuron/path pair. Use one row per path.")
    lengths = pd.to_numeric(paths["length"], errors="coerce")
    if not np.isfinite(lengths).all() or (lengths < 0).any():
        raise ValueError(f"{file.name}: lengths must be finite, nonnegative numbers.")
    return paths.assign(length=lengths, source=str(file), group=group)


def summarize(paths):
    """Calculate four path metrics per neuron within each source file."""
    return paths.groupby(["group", "source", "neuron"], as_index=False).agg(
        path_count=("length", "size"),
        total_length=("length", "sum"),
        mean_length=("length", "mean"),
        max_length=("length", "max"),
    )


def compare(neurons, independent):
    """Report group summaries and optional two-group Welch tests."""
    groups = list(neurons.groupby("group"))
    summary = []
    tests = []
    for metric in METRICS:
        for group, rows in groups:
            values = rows[metric]
            summary.append(dict(group=group, metric=metric, n=len(values),
                                mean=values.mean(), sd=values.std()))
        if independent and len(groups) == 2:
            (group_a, a), (group_b, b) = groups
            x, y = a[metric], b[metric]
            p = np.nan
            status = "At least two neurons per group required"
            if min(len(x), len(y)) >= 2:
                status = "Both groups have zero variance"
                if x.var() > 0 or y.var() > 0:
                    p = ttest_ind(x, y, equal_var=False).pvalue
                    status = "Welch two-sided"
            tests.append(dict(metric=metric, group_a=group_a, group_b=group_b,
                              mean_a_minus_b=x.mean() - y.mean(), p_raw=p,
                              p_bonferroni=min(1.0, p * len(METRICS))
                              if np.isfinite(p) else np.nan, status=status))
    return pd.DataFrame(summary), pd.DataFrame(tests)


def export_report(paths, destination, unit, independent=False):
    """Write a formatted Excel workbook and a four-panel neuron-level plot."""
    neurons = summarize(paths)
    summary, tests = compare(neurons, independent)
    figure = Figure(figsize=(10, 7), layout="constrained")
    groups = list(neurons.groupby("group"))
    for ax, metric in zip(figure.subplots(2, 2).flat, METRICS):
        for i, (group, rows) in enumerate(groups):
            values = rows[metric]
            ax.scatter(np.full(len(values), i), values, alpha=0.5)
            ax.hlines(values.mean(), i - .18, i + .18, color="black")
        ax.set_xticks(range(len(groups)), [name for name, _ in groups], rotation=15)
        ax.set_ylabel("Paths" if metric == "path_count" else unit)
        ax.set_title(metric.replace("_", " ").capitalize())
    # Match the original three-table Excel layout, one block per image.
    def natural_key(value):
        return tuple((1, int(part)) if part.isdigit() else (0, part.lower())
                     for part in re.split(r"(\d+)", str(value)))

    unit = unit.replace("μ", "µ")
    with pd.ExcelWriter(destination / "neurite_report.xlsx", engine="openpyxl") as writer:
        sheet = writer.book.create_sheet("Neurite analysis")
        headers = {
            1: ["Image", "Neuron", "Path", f"Length ({unit})"],
            6: ["Image", "Neuron", "Neurite number", f"Total neurite length ({unit})",
                f"Average neurite length ({unit})", f"Longest neurite ({unit})"],
            13: ["Metric", "Value"],
        }
        def put(row, col, value, bold=False, numeric=False):
            cell = sheet.cell(row, col, value)
            cell.font = Font(name="Times New Roman", size=12, bold=bold)
            if isinstance(value, str):
                cell.data_type = "s"
            if numeric:
                cell.number_format = "0.###"
            return cell

        start = 1
        for (group, source), rows in paths.groupby(["group", "source"], sort=False):
            image = Path(source).stem
            local = summarize(rows)
            for col, labels in headers.items():
                for offset, label in enumerate(labels):
                    put(start, col + offset, label, bold=True)
            records = sorted(rows.itertuples(index=False),
                             key=lambda r: (natural_key(r.neuron), natural_key(r.path)))
            for i, record in enumerate(records, start + 1):
                path = str(record.path)
                if path.isdigit():
                    path = "Path " + path
                for col, value in enumerate([image, record.neuron, path, float(record.length)], 1):
                    put(i, col, value, numeric=(col == 4))
            for i, record in enumerate(sorted(local.itertuples(index=False),
                                              key=lambda r: natural_key(r.neuron)), start + 1):
                values = [image, record.neuron, int(record.path_count), float(record.total_length),
                          float(record.mean_length), float(record.max_length)]
                for col, value in enumerate(values, 6):
                    put(i, col, value, numeric=(col >= 9))
            metrics = [("Number of neurites", len(rows)), ("Number of neurons", len(local)),
                       (f"Total neurite length ({unit})", float(rows.length.sum())),
                       (f"Average neurite length ({unit})", float(rows.length.mean())),
                       (f"Longest neurite ({unit})", float(rows.length.max()))]
            for i, (label, value) in enumerate(metrics, start + 1):
                put(i, 13, label)
                put(i, 14, value, numeric=(i >= start + 3))
            start += max(len(rows), len(local), len(metrics)) + 2
        widths = [12, 12, 12, 18, 12, 12, 12, 22, 31, 36, 26, 12, 31, 12]
        for col, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(col)].width = width
        # Keep optional statistical output only when explicitly enabled.
        if independent and not tests.empty:
            tests.to_excel(writer, sheet_name="Welch tests", index=False)
    figure.savefig(destination / "neurite_comparison.png", dpi=160)
