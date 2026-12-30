import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from robodatasetdoctor.audit import Config, InputError, audit, load_manifest
from robodatasetdoctor.export import clean_export

ROOT = Path(__file__).resolve().parents[1]

class ExportTests(unittest.TestCase):
    def rows(self):
        return [
            {"episode": "good", "frame": 0, "timestamp": 0, "actions": {"j": 0}},
            {"episode": "bad", "frame": 0, "timestamp": 0, "actions": {"j": 0}},
            {"episode": "good", "frame": 1, "timestamp": .1, "actions": {"j": .1}},
            {"episode": "bad", "frame": 1, "timestamp": .1, "actions": {}},
            {"episode": "gap", "frame": 0, "timestamp": 0, "actions": {"j": 0}},
            {"episode": "gap", "frame": 2, "timestamp": .1, "actions": {"j": 0}},
            {"episode": "", "frame": 0, "timestamp": 0, "actions": {"j": 0}},
        ]

    def test_excludes_whole_episodes_and_unassigned_rows(self):
        rows = self.rows()
        config = Config((), ("j",), None, {})
        text, info = clean_export(rows, audit(rows, config))
        self.assertEqual(json.loads(text)["frames"], [rows[0], rows[2]])
        self.assertEqual(info["retained_episodes"], ["good"])
        self.assertEqual(info["excluded_rows"], 5)
        self.assertEqual(info["unassigned_rows_excluded"], [7])

    def test_warning_policy_never_retains_errors(self):
        rows = self.rows()
        _, info = clean_export(rows, audit(rows, Config((), ("j",), None, {})),
                               allow_warnings=True)
        self.assertEqual(info["retained_episodes"], ["gap", "good"])
        self.assertEqual([e["episode"] for e in info["excluded_episodes"]], ["bad"])

    def test_nonfinite_extra_data_is_rejected(self):
        rows = [{"episode": "a", "frame": 0, "timestamp": 0, "extra": float("nan")}]
        with self.assertRaises(InputError):
            clean_export(rows, audit(rows, Config((), (), None, {})))

    def test_cli_roundtrip_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            out, report = tmp / "clean.json", tmp / "report.json"
            cmd = [sys.executable, "-m", "robodatasetdoctor", "examples/clean.csv",
                   "--camera", "front", "--camera", "side",
                   "--export-clean", str(out), "--report", str(report), "--json"]
            p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(load_manifest(out), load_manifest(ROOT / "examples/clean.csv"))
            self.assertEqual(json.loads(report.read_text())["clean_export"]["retained_rows"], 4)
            before = out.read_bytes()
            p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(out.read_bytes(), before)

    def test_original_findings_still_fail_and_invalid_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "clean.json"
            base = [sys.executable, "-m", "robodatasetdoctor", "examples/problematic.json"]
            p = subprocess.run(base + ["--export-clean", str(out), "--json"],
                               cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(p.returncode, 1, p.stderr)
            self.assertEqual(json.loads(out.read_text()), {"frames": []})
            p = subprocess.run(base + ["--export-allow-warnings"],
                               cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(p.returncode, 2)
