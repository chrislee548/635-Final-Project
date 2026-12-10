"""Run the neurite analysis desktop application."""

import argparse
from pathlib import Path
from tempfile import mkdtemp

import pandas as pd

from analysis import export_report, read_paths, read_snt_paths
from grouping import suggest_groups


def run(sources, destination, columns, unit, independent, mappings=None):
    """Validate inputs and export reports into a new folder."""
    if not unit.strip():
        raise ValueError("Enter the length unit used in all input files.")
    mappings = mappings or {}
    paths = pd.concat(
        [
            read_snt_paths(file, mappings[file], group, unit)
            if file in mappings else read_paths(file, group, *columns)
            for file, group in sources.items()
        ],
        ignore_index=True,
    )
    if independent and paths["group"].nunique() != 2:
        raise ValueError("Welch tests require exactly two experimental groups.")
    folder = Path(mkdtemp(prefix="neurite-report-", dir=destination))
    export_report(paths, folder, unit.strip(), independent)
    return folder


def desktop():
    """Show a desktop form for selecting files and mapping their columns."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    root = tk.Tk()
    root.title("Neurite Morphology Analyzer")
    panel = ttk.Frame(root, padding=16)
    panel.grid(sticky="nsew")
    fields = []
    for row, (label, default) in enumerate([
        ("Neuron ID column", "Neuron"),
        ("Path ID column", "Path"),
        ("Length column", "Length"),
        ("Length unit", "µm"),
    ]):
        ttk.Label(panel, text=label).grid(row=row, column=0, sticky="w", pady=4)
        entry = ttk.Entry(panel, width=30)
        entry.insert(0, default)
        entry.grid(row=row, column=1, sticky="ew", padx=8)
        fields.append(entry)

    sources = {}
    mappings = {}
    files = tk.Listbox(panel, width=68, height=7, exportselection=False)
    files.grid(row=5, column=0, columnspan=2, sticky="ew", pady=8)

    def refresh():
        """Show the current file-to-group assignments."""
        files.delete(0, tk.END)
        for file, group in sources.items():
            mapping = mappings.get(file)
            detail = f" + {mapping.name}" if mapping else ""
            files.insert(tk.END, f"{group} | {file.name}{detail} | {file.parent}")

    def add_files():
        """Assign selected CSV files to a named group."""
        chosen = filedialog.askopenfilenames(
            parent=root, filetypes=[("CSV files", "*.csv")]
        )
        if not chosen:
            return
        group = simpledialog.askstring("Experimental group", "Group name:", parent=root)
        if group and group.strip():
            for filename in chosen:
                file = Path(filename).resolve()
                sources[file] = group.strip()
                mappings.pop(file, None)
            refresh()

    def add_snt():
        """Queue a raw SNT export with its companion assignment CSV."""
        options = dict(parent=root, filetypes=[("CSV files", "*.csv")])
        raw = filedialog.askopenfilename(title="Select the raw SNT export", **options)
        if not raw:
            return
        mapping = filedialog.askopenfilename(
            title="Select the assignment CSV (PathID, Neuron)", **options
        )
        if not mapping:
            return
        group = simpledialog.askstring("Experimental group", "Group name:", parent=root)
        if group and group.strip():
            file = Path(raw).resolve()
            sources[file] = group.strip()
            mappings[file] = Path(mapping).resolve()
            refresh()

    def generate_mapping():
        """Preview and save a suggested mapping for manual review."""
        raw = filedialog.askopenfilename(
            parent=root, title="Select raw SNT CSV",
            filetypes=[("CSV files", "*.csv")],
        )
        if not raw:
            return
        threshold = simpledialog.askfloat(
            "Grouping threshold", "Maximum endpoint distance (coordinate units):",
            initialvalue=20.0, parent=root,
        )
        if threshold is None:
            return
        try:
            mapping, edges = suggest_groups(raw, threshold)
        except (ValueError, OSError) as error:
            messagebox.showerror("Grouping failed", str(error), parent=root)
            return
        preview = tk.Toplevel(root)
        preview.title("Suggested groups — review before analysis")
        ttk.Label(preview, text=(
            f"{len(mapping)} paths, {mapping.Neuron.nunique()} suggested groups, "
            f"{len(edges)} proximity links. Double-click a row to edit its group."
        ), wraplength=550).pack(padx=10, pady=8)
        tree = ttk.Treeview(preview, columns=("path", "neuron"), show="headings")
        tree.heading("path", text="Path ID")
        tree.heading("neuron", text="Suggested neuron")
        for row in mapping.itertuples(index=False):
            tree.insert("", "end", values=(row.PathID, row.Neuron))
        tree.pack(fill="both", expand=True, padx=10)

        def edit(event):
            """Allow a user to correct an individual assignment."""
            item = tree.identify_row(event.y)
            if item:
                path, old = tree.item(item, "values")
                name = simpledialog.askstring(
                    "Neuron assignment", f"Neuron for path {path}:",
                    initialvalue=old, parent=preview,
                )
                if name and name.strip():
                    tree.item(item, values=(path, name.strip()))

        def save():
            """Save reviewed assignments without changing the raw CSV."""
            target = filedialog.asksaveasfilename(
                parent=preview, defaultextension=".csv",
                initialfile=Path(raw).stem + "_suggested_mapping.csv",
                filetypes=[("CSV files", "*.csv")],
            )
            if not target:
                return
            if Path(target).resolve() == Path(raw).resolve():
                messagebox.showerror("Invalid output", "Do not overwrite raw data.",
                                     parent=preview)
                return
            reviewed = pd.DataFrame(
                [tree.item(item, "values") for item in tree.get_children()],
                columns=["PathID", "Neuron"],
            )
            try:
                reviewed.to_csv(target, index=False)
            except OSError as error:
                messagebox.showerror("Save failed", str(error), parent=preview)
                return
            messagebox.showinfo("Mapping saved", "Import using Add raw SNT + mapping.",
                                parent=preview)

        tree.bind("<Double-1>", edit)
        ttk.Button(preview, text="Save reviewed mapping", command=save).pack(pady=10)

    def remove_file():
        """Remove the selected source from the analysis."""
        selection = files.curselection()
        if selection:
            file = list(sources)[selection[0]]
            del sources[file]
            mappings.pop(file, None)
            refresh()

    independent = tk.BooleanVar()
    ttk.Checkbutton(
        panel, text="Run two-group Welch tests (neurons are independent)",
        variable=independent,
    ).grid(row=6, column=0, columnspan=2, sticky="w")

    def analyze():
        """Run the selected analysis and show its output location."""
        if not sources:
            messagebox.showerror("Missing input", "Choose at least one CSV.", parent=root)
            return
        destination = filedialog.askdirectory(parent=root)
        if not destination:
            return
        *columns, unit = [field.get().strip() for field in fields]
        try:
            folder = run(sources, destination, columns, unit, independent.get(), mappings)
        except (ValueError, OSError, OverflowError) as error:
            messagebox.showerror("Analysis failed", str(error), parent=root)
        else:
            messagebox.showinfo("Analysis complete", str(folder), parent=root)

    ttk.Button(panel, text="Add CSVs by group", command=add_files).grid(row=4, column=0)
    ttk.Button(panel, text="Remove selected", command=remove_file).grid(row=4, column=1)
    ttk.Button(panel, text="Add raw SNT + mapping", command=add_snt).grid(
        row=8, column=0, columnspan=2
    )
    ttk.Button(panel, text="Analyze and export", command=analyze).grid(
        row=7, column=0, columnspan=2, pady=12
    )
    ttk.Button(panel, text="Suggest neuron groups", command=generate_mapping).grid(
        row=9, column=0, columnspan=2, pady=8
    )
    root.mainloop()


def main():
    """Launch the GUI or analyze the bundled synthetic sample."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", type=Path, metavar="OUTPUT_DIRECTORY")
    args = parser.parse_args()
    if args.demo is None:
        desktop()
    else:
        examples = Path(__file__).resolve().parent / "examples"
        sources = {examples / "control.csv": "Control",
                   examples / "treatment.csv": "Treatment"}
        print(run(sources, args.demo, ["Neuron", "Path", "Length"], "µm", True))


if __name__ == "__main__":
    main()
