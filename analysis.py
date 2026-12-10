"""Summarize SNT path measurements and export an auditable report."""

import numpy as np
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
    info = pd.DataFrame({"Notes": [
        f"Input length unit: {unit}. No unit conversion applied.",
        "Each input row represents one included path.",
        "Neuron identity is scoped to its source file; dots represent neurons.",
        "Horizontal bars are means. Overlapping observations may share a dot.",
        "Welch tests require independent neurons and exactly two groups."
        if independent else "Inferential tests were disabled.",
    ]})
    with pd.ExcelWriter(destination / "neurite_report.xlsx", engine="openpyxl") as writer:
        for title, table in [
            ("Notes", info), ("Paths", paths), ("Neurons", neurons),
            ("Group summary", summary), ("Welch tests", tests),
        ]:
            if table.empty:
                continue
            table.to_excel(writer, sheet_name=title, index=False)
            sheet = writer.sheets[title]
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
            for column in sheet.columns:
                for cell in column:
                    if cell.data_type == "f" or isinstance(cell.value, str):
                        cell.data_type = "s"
                column[0].font = column[0].font.copy(bold=True)
                sheet.column_dimensions[column[0].column_letter].width = min(
                    90, max(14, max(len(str(cell.value or "")) for cell in column) + 2)
                )
    figure.savefig(destination / "neurite_comparison.png", dpi=160)
