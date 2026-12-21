"""Regression tests for discovery, linting, and execution orchestration."""
import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import nbformat

from test_notebooks import check_expected_errors, lint_notebook, validate_notebooks


def notebook(source, tags=()):
    return nbformat.v4.new_notebook(cells=[
        nbformat.v4.new_code_cell(source, metadata={"tags": list(tags)}),
    ])


class ValidationTests(unittest.TestCase):
    def test_discovery_fails_if_empty(self):
        with tempfile.TemporaryDirectory() as path:
            with self.assertRaisesRegex(ValueError, "No notebooks"):
                validate_notebooks(path)

    def test_lint_preserves_expected_error_cells(self):
        nb = notebook("class = 42", ["raises-exception"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lint.ipynb"
            lint_notebook(nb, path)
            self.assertEqual(nb.cells[0].source, "class = 42")
            self.assertEqual(nbformat.read(path, as_version=4).cells[0].source, "")

    def test_lint_rejects_undefined_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(subprocess.CalledProcessError):
                lint_notebook(notebook("print(undefined_name)"), Path(tmp) / "bad.ipynb")

    def test_expected_error_must_occur(self):
        nb = notebook("raise ValueError('example')", ["raises-exception"])
        with self.assertRaisesRegex(AssertionError, "expected an exception"):
            check_expected_errors(nb)
        nb.cells[0].outputs = [nbformat.v4.new_output(
            "error", ename="ValueError", evalue="example", traceback=[],
        )]
        check_expected_errors(nb)

    def test_continues_after_failure_and_isolates_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp)
            notes = checkout / "notes"
            notes.mkdir()
            data = checkout / "data"
            data.mkdir()
            (data / "example.txt").write_text("course data")
            paths = [notes / f"{name}.ipynb" for name in ("a", "b")]
            for path in paths:
                nbformat.write(notebook("print('hello')"), path)
            originals = [path.read_bytes() for path in paths]
            seen = []

            def make_client(nb, **kwargs):
                cwd = Path(kwargs["resources"]["metadata"]["path"])
                self.assertTrue((cwd.parent / "data" / "example.txt").is_file())
                self.assertFalse((cwd / "created.txt").exists())
                (cwd / "created.txt").write_text("temporary")
                seen.append(cwd)

                class Client:
                    def execute(self):
                        if len(seen) == 1:
                            raise RuntimeError("unexpected notebook failure")
                        return nb

                return Client()

            with patch("test_notebooks.NotebookClient", side_effect=make_client):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(io.StringIO()):
                        failed = validate_notebooks(notes)
            self.assertTrue(failed)
            self.assertEqual(len(seen), 2)
            self.assertNotEqual(seen[0], seen[1])
            self.assertEqual([path.read_bytes() for path in paths], originals)
            self.assertFalse((notes / "created.txt").exists())
            self.assertTrue(all(not path.exists() for path in seen))


if __name__ == "__main__":
    unittest.main()
