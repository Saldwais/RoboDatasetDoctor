import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CLITests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "robodatasetdoctor", *args],
            cwd=ROOT, capture_output=True, text=True, check=False
        )

    def test_clean(self):
        result = self.run_cli("examples/clean.csv", "--camera", "front", "--camera", "side",
                              "--max-gap", "0.15", "--bounds", "examples/bounds.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Rows: 4 | Episodes: 2", result.stdout)
        self.assertIn("No findings", result.stdout)

    def test_problematic_with_json(self):
        result = self.run_cli("examples/problematic.json", "--camera", "front",
                              "--camera", "side", "--bounds", "examples/bounds.json",
                              "--max-gap", "0.15", "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["summary"]["total"], 8)
        self.assertEqual(report["summary"]["by_code"], {
            "DUPLICATE_FRAME": 1, "FRAME_GAP": 1, "INVALID_ACTION": 1,
            "MISSING_ACTION": 1, "MISSING_CAMERA": 1,
            "NON_MONOTONIC_TIMESTAMP": 1, "OUT_OF_BOUNDS": 1, "TIMESTAMP_GAP": 1,
        })

    def test_invalid_file_returns_two_and_stderr(self):
        result = self.run_cli("examples/missing.json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read JSON", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_report_file_matches_stdout_json(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "audit.json"
            result = self.run_cli("examples/clean.csv", "--json", "--report", str(report))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(report.read_text()), json.loads(result.stdout))

    def test_report_will_not_overwrite_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "audit.json"
            report.write_text("keep", encoding="utf-8")
            result = self.run_cli("examples/clean.csv", "--report", str(report))
            self.assertEqual(result.returncode, 2)
            self.assertEqual(report.read_text(), "keep")

    def test_version(self):
        result = self.run_cli("--version")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "0.1.0")
