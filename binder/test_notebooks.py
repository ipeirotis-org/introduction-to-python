#!/usr/bin/env python3
"""Execute notebooks with the course data in isolated, disposable checkouts."""

import argparse
import copy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import nbformat
from nbclient import NotebookClient


def lint_notebook(nb, path):
    """Exclude only intentionally failing teaching cells from strict lint."""
    lint_nb = copy.deepcopy(nb)
    for cell in lint_nb.cells:
        if "raises-exception" in cell.metadata.get("tags", []):
            cell.source = ""
    nbformat.write(lint_nb, path)
    subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--select", "F63,F7,F82", str(path)],
        check=True,
    )


def check_expected_errors(nb):
    for i, cell in enumerate(nb.cells):
        if "raises-exception" in cell.metadata.get("tags", []):
            if not any(o.output_type == "error" for o in cell.get("outputs", [])):
                raise AssertionError(f"Cell {i + 1}: expected an exception")


def validate_notebooks(directory, timeout=600):
    directory = Path(directory).resolve()
    notebooks = sorted(directory.glob("*.ipynb"))
    if not notebooks:
        raise ValueError(f"No notebooks found in {directory}")

    failures = []
    for notebook in notebooks:
        print(f"RUN  {notebook.name}", flush=True)
        notebook_failed = False
        try:
            # File/folder lessons create, move and delete files. Give each
            # notebook its own copy and keep the original checkout unchanged.
            with tempfile.TemporaryDirectory(prefix="course-notebook-") as tmp:
                checkout = Path(tmp) / "introduction-to-python"
                scratch_notes = checkout / directory.name
                shutil.copytree(directory, scratch_notes)
                data = directory.parent / "data"
                if data.is_dir():
                    shutil.copytree(data, checkout / "data")
                nb = nbformat.read(scratch_notes / notebook.name, as_version=4)
                nbformat.validate(nb)
                # Lint a disposable copy; keep all cells for execution.
                try:
                    lint_notebook(nb, Path(tmp) / notebook.name)
                except subprocess.CalledProcessError:
                    notebook_failed = True
                    print(f"LINT FAIL {notebook.name}", file=sys.stderr, flush=True)
                NotebookClient(
                    nb,
                    kernel_name="python3",
                    timeout=timeout,
                    allow_errors=False,
                    resources={"metadata": {"path": str(scratch_notes)}},
                ).execute()
                # The raises-exception tag allows intentional teaching errors;
                # also verify they actually occurred.
                check_expected_errors(nb)
        except Exception as exc:
            notebook_failed = True
            print(f"FAIL {notebook.name}: {exc}", file=sys.stderr, flush=True)
        if notebook_failed:
            failures.append(notebook.name)
        else:
            print(f"PASS {notebook.name}", flush=True)

    print(f"\n{len(notebooks) - len(failures)}/{len(notebooks)} notebooks passed.")
    if failures:
        print("Failed notebooks: " + ", ".join(failures), file=sys.stderr)
    return bool(failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--timeout", type=int, default=600, help="seconds per cell")
    args = parser.parse_args()
    return validate_notebooks(args.directory, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
