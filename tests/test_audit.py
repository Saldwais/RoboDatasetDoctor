import json
import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from robodatasetdoctor.audit import Config, InputError, audit, load_bounds, load_manifest, human_report


def row(episode="a", frame=0, timestamp=0, cameras=None, actions=None):
    return {
        "episode": episode,
        "frame": frame,
        "timestamp": timestamp,
        "cameras": {"front": "dummy.png"} if cameras is None else cameras,
        "actions": {"joint": 0.1} if actions is None else actions,
    }


def codes(report):
    return [finding["code"] for finding in report["findings"]]


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.config = Config(("front",), ("joint",), 0.15, {"joint": (-1, 1)})

    def test_clean_and_scope(self):
        result = audit([row(frame=0), row(frame=1, timestamp=0.1)], self.config)
        self.assertEqual(result["summary"]["total"], 0)
        self.assertEqual(result["episodes"], {"a": 2})
        self.assertIn("no validation of actual robot motion", result["scope"])

    def test_interleaved_episodes_restart_frame_and_clock(self):
        result = audit([row("a", 0, 0), row("b", 0, 0), row("a", 1, .1), row("b", 1, .1)], self.config)
        self.assertEqual(codes(result), [])
        self.assertEqual(result["episodes"], {"a": 2, "b": 2})

    def test_duplicate_frame_in_same_episode(self):
        result = audit([row(), row(frame=0, timestamp=.1)], self.config)
        self.assertEqual(codes(result), ["DUPLICATE_FRAME"])

    def test_nonmonotonic_frame(self):
        result = audit([row(frame=2), row(frame=1, timestamp=.1)], self.config)
        self.assertEqual(codes(result), ["NON_MONOTONIC_FRAME"])

    def test_frame_gap_warning(self):
        result = audit([row(), row(frame=4, timestamp=.1)], self.config)
        self.assertEqual(codes(result), ["FRAME_GAP"])
        self.assertIn("3 frame ID(s)", result["findings"][0]["message"])
        self.assertEqual(result["summary"]["warnings"], 1)

    def test_nonmonotonic_timestamp_equal(self):
        result = audit([row(), row(frame=1)], self.config)
        self.assertEqual(codes(result), ["NON_MONOTONIC_TIMESTAMP"])

    def test_nonmonotonic_timestamp_decreases(self):
        result = audit([row(timestamp=1.), row(frame=1, timestamp=.9)], self.config)
        self.assertEqual(codes(result), ["NON_MONOTONIC_TIMESTAMP"])

    def test_timestamp_gap(self):
        result = audit([row(), row(frame=1, timestamp=.25)], self.config)
        self.assertEqual(codes(result), ["TIMESTAMP_GAP"])

    def test_gap_threshold_equality_float_rounding(self):
        result = audit([row(timestamp=.2), row(frame=1, timestamp=.35)], self.config)
        self.assertEqual(codes(result), [])
        result = audit([row(timestamp=.15), row(frame=1, timestamp=.30)], self.config)
        self.assertEqual(codes(result), [])

    def test_missing_camera_and_action(self):
        result = audit([row(cameras={}, actions={})], self.config)
        self.assertEqual(codes(result), ["MISSING_CAMERA", "MISSING_ACTION"])

    def test_empty_camera_and_action_strings(self):
        result = audit([row(cameras={"front": "  "}, actions={"joint": ""})], self.config)
        self.assertEqual(codes(result), ["MISSING_CAMERA", "MISSING_ACTION"])

    def test_invalid_camera_ref_type(self):
        result = audit([row(cameras={"front": 123})], self.config)
        self.assertEqual(codes(result), ["INVALID_CAMERA_REFERENCE"])

    def test_maps_with_wrong_type(self):
        result = audit([row(cameras=[], actions=0)], self.config)
        self.assertEqual(codes(result), ["INVALID_CAMERA_MAP", "MISSING_CAMERA", "INVALID_ACTION_MAP", "MISSING_ACTION"])

    def test_reference_is_metadata_only(self):
        result = audit([row(cameras={"front": "file:///path/does-not-exist.png"})], self.config)
        self.assertEqual(codes(result), [])

    def test_action_boolean_is_invalid(self):
        result = audit([row(actions={"joint": True})], self.config)
        self.assertEqual(codes(result), ["INVALID_ACTION"])

    def test_nonfinite_actions(self):
        for v in (math.inf, math.nan, "-inf", "NaN", "invalid"):
            with self.subTest(value=v):
                result = audit([row(actions={"joint": v})], self.config)
                self.assertEqual(codes(result), ["INVALID_ACTION"])
                json.dumps(result, allow_nan=False)

    def test_bounds_inclusive(self):
        result = audit([row(actions={"joint": -1}), row(frame=1, timestamp=.1, actions={"joint": 1})], self.config)
        self.assertEqual(codes(result), [])

    def test_out_of_bounds(self):
        result = audit([row(actions={"joint": 1.01})], self.config)
        self.assertEqual(codes(result), ["OUT_OF_BOUNDS"])
        self.assertEqual(result["summary"]["warnings"], 1)

    def test_bounds_imply_required_actions(self):
        result = audit([row(actions={})], Config(bounds={"joint": (0, 1)}))
        self.assertEqual(codes(result), ["MISSING_ACTION"])

    def test_invalid_timestamp(self):
        for v in (-1, math.nan, False, "bad", None):
            with self.subTest(timestamp=v):
                self.assertIn("INVALID_TIMESTAMP", codes(audit([row(timestamp=v)], self.config)))

    def test_invalid_frame(self):
        for v in (-1, 1.5, True, "1.0", ""):
            with self.subTest(frame=v):
                self.assertIn("INVALID_FRAME", codes(audit([row(frame=v)], self.config)))

    def test_invalid_episode(self):
        for v in (None, " ", False, [], 1.5):
            with self.subTest(episode=v):
                self.assertIn("INVALID_EPISODE", codes(audit([row(episode=v)], self.config)))

    def test_valid_numeric_strings(self):
        result = audit([row(frame="0", timestamp="0.1", actions={"joint": "0.5"})], self.config)
        self.assertEqual(codes(result), [])

    def test_invalid_row_does_not_poison_other_episode_state(self):
        result = audit([row("a", 0, 0), row("b", "bad", "bad"), row("a", 1, .1)], self.config)
        self.assertEqual(codes(result), ["INVALID_FRAME", "INVALID_TIMESTAMP"])

    def test_empty_dataset_error(self):
        result = audit([], self.config)
        self.assertEqual(codes(result), ["EMPTY_DATASET"])
        self.assertEqual(result["rows"], 0)

    def test_order_is_deterministic_and_human_summary_consistent(self):
        rows = [row(), row(frame=3, timestamp=.5, actions={"joint": 2}, cameras={})]
        a = audit(rows, self.config)
        self.assertEqual(a, audit(rows, self.config))
        self.assertEqual(a["summary"]["total"], len(a["findings"]))
        self.assertIn("TIMESTAMP_GAP", human_report(a))
        self.assertIn("Errors: 1 | Warnings: 3", human_report(a))

    def test_configuration_rejects_bad_thresholds(self):
        for v in (0, -1, math.nan, math.inf, True):
            with self.subTest(threshold=v):
                with self.assertRaises(InputError):
                    Config(max_gap=v)

    def test_configuration_rejects_bad_bounds(self):
        for bounds in ({"joint": [2, 1]}, {"joint": [1]}, {"joint": [math.nan, 1]},
                       {"joint": [True, 1]}, {" ": [0, 1]}, []):
            with self.subTest(bounds=bounds):
                with self.assertRaises(InputError):
                    Config(bounds=bounds)


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def write(self, filename, content):
        path = self.directory / filename
        path.write_text(content, encoding="utf-8")
        return path

    def test_json_object_and_array(self):
        manifest = [row()]
        for obj in (manifest, {"frames": manifest}):
            self.assertEqual(load_manifest(self.write("dataset.json", json.dumps(obj))), manifest)

    def test_json_duplicate_keys_rejected(self):
        with self.assertRaisesRegex(InputError, "duplicate JSON key"):
            load_manifest(self.write("dataset.json", '[{"episode":"a","episode":"b"}]'))

    def test_json_wrong_root_rejected(self):
        for obj in ({"data": []}, "word", 1):
            with self.subTest(obj=obj):
                with self.assertRaises(InputError):
                    load_manifest(self.write("dataset.json", json.dumps(obj)))

    def test_json_nonobject_row_rejected(self):
        with self.assertRaisesRegex(InputError, "every JSON frame"):
            load_manifest(self.write("dataset.json", "[3]"))

    def test_csv_parses_channel_prefixes(self):
        data = load_manifest(self.write("dataset.csv",
            "episode,frame,timestamp,camera.front,action.joint,notes\na,0,0,img.png,0.5,ignore\n"))
        self.assertEqual(data[0]["cameras"], {"front": "img.png"})
        self.assertEqual(data[0]["actions"], {"joint": "0.5"})

    def test_csv_empty_cell_is_audited(self):
        data = load_manifest(self.write("dataset.csv", "episode,frame,timestamp,camera.front\na,0,0,\n"))
        self.assertEqual(codes(audit(data, Config(cameras=("front",)))), ["MISSING_CAMERA"])

    def test_csv_duplicate_columns(self):
        with self.assertRaises(InputError):
            load_manifest(self.write("dataset.csv", "episode,frame,timestamp,frame\na,0,0,0\n"))

    def test_csv_missing_header(self):
        with self.assertRaisesRegex(InputError, "missing required"):
            load_manifest(self.write("dataset.csv", "episode,timestamp\na,0\n"))

    def test_csv_extra_column_value(self):
        with self.assertRaisesRegex(InputError, "extra values"):
            load_manifest(self.write("dataset.csv", "episode,frame,timestamp\na,0,0,extra\n"))

    def test_csv_empty_channel_name(self):
        with self.assertRaises(InputError):
            load_manifest(self.write("dataset.csv", "episode,frame,timestamp,camera.\na,0,0,img\n"))

    def test_load_bounds(self):
        self.assertEqual(load_bounds(self.write("bounds.json", '{"joint":[-1,2]}')), {"joint": (-1.0, 2.0)})

    def test_wrong_file_extension(self):
        with self.assertRaises(InputError):
            load_manifest(self.write("dataset.txt", "nothing"))

    def test_invalid_json_with_helpful_error(self):
        with self.assertRaisesRegex(InputError, "cannot read JSON"):
            load_manifest(self.write("dataset.json", "["))


if __name__ == "__main__":
    unittest.main()
