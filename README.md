# RoboDatasetDoctor

[![RoboDatasetDoctor project showcase and documented evidence](docs/marketing/project-evidence.jpg)](https://github.com/Saldwais/RoboDatasetDoctor/blob/main/validation/aloha-static-battery.md)

**[Explore the documented evidence](https://github.com/Saldwais/RoboDatasetDoctor/blob/main/validation/aloha-static-battery.md)** · [View original project artwork](docs/marketing/project-cover.jpg)

**Catch bad robot demonstration metadata before training.**

Robotic demonstration data can look complete while containing repeated
frames, missing camera references, broken action rows or irregular timing.
RoboDatasetDoctor is a lightweight, deterministic command-line audit
for **exported** CSV and JSON demonstration manifests. It makes such
data-quality problems explicit before a researcher hands a dataset to a
training pipeline.

Built by Saleh Aldwais. MIT licensed. Python 3.10+; standard-library runtime,
no cloud credentials or robot drivers required.

## Quick start

Clone this repository and run from its root:

```bash
python -m robodatasetdoctor examples/clean.csv \
  --camera front --camera side \
  --max-gap 0.15 --bounds examples/bounds.json
```

Expected summary:

```text
RoboDatasetDoctor — offline manifest audit
Rows: 4 | Episodes: 2
Errors: 0 | Warnings: 0
  Episode 'demo-01': 3 row(s)
  Episode 'demo-02': 1 row(s)
No findings with the selected checks.
Offline metadata integrity only; no validation of actual robot motion or image contents.
```

Try the intentionally flawed toy manifest:

```bash
python -m robodatasetdoctor examples/problematic.json \
  --camera front --camera side --max-gap 0.15 \
  --bounds examples/bounds.json --json
```

The example yields **8 findings**: 5 errors, 3 warnings. The errors
are duplicate frame, non-increasing timestamp, missing camera,
missing action and non-numeric action. The warnings are a skipped frame ID,
timestamp gap and out-of-bounds action. Exit code 1 is expected.

Use `--report audit.json` to write the same structured report to a new file
while printing the human-readable report. Existing files are not overwritten.
Optional local installation: `python -m pip install .`, then invoke
`robodatasetdoctor` directly. Running from the checkout does not need
installation.

## Input contract

Supply a UTF-8 CSV file with three required columns: `episode`, `frame`,
`timestamp`. Timestamps are elapsed seconds within an episode; frames
are nonnegative integer IDs. Camera and action columns are named explicitly:

```csv
episode,frame,timestamp,camera.front,action.joint_a
demo-01,0,0.000,front/000.png,0.1
demo-01,1,0.100,front/001.png,0.2
```

JSON supports a list of frame objects, or an object with a `frames` list:

```json
{
  "frames": [
    {
      "episode": "demo-01",
      "frame": 0,
      "timestamp": 0.0,
      "cameras": {"front": "front/000.png"},
      "actions": {"joint_a": 0.1}
    }
  ]
}
```

The optional bounds file maps action names to finite inclusive
`[minimum, maximum]` pairs. The toy example uses arbitrary unitless values;
choose bounds based on **your data schema**, not on these examples.

```json
{"joint_a": [-1.0, 1.0]}
```

Pass `--camera NAME` and `--action NAME` once per required stream.
Every bounded action is also required. Unlisted channels are not checked.
Use `--max-gap SECONDS` to enable timing-gap warnings. No threshold is
chosen silently on your behalf.

## Audits

| Check | Severity |
|:---|:---|
| Missing or invalid episode/frame/timestamp | Error |
| Duplicate frame in an episode | Error |
| Decreasing frame IDs | Error |
| Non-increasing timestamps | Error |
| Skipped frame IDs | Warning |
| Timestamp gap above provided threshold | Warning |
| Missing required camera reference or malformed camera map | Error |
| Missing, nonnumeric, or nonfinite required action | Error |
| Outside user-supplied action bounds | Warning |
| Empty manifest | Error |

Frame order is taken from the export, not sorted away. Interleaved
episodes are tracked independently, and no assumption is made that an
episode starts at frame or time zero. Row numbers in findings are one-based
data-row indices (0 denotes an empty manifest). An invalid coordinate
is not used as the previous valid value. A later valid row is compared
with the last valid coordinate in its episode.

The JSON report includes schema version, per-episode row counts, selected
configuration, error/warning totals, counts by diagnostic code, individual
findings with episode/frame/field and the audit scope. It is deterministic
for the same input order and configuration.

**Exit codes**: 0 = no findings for selected checks; 1 = findings (including
warnings); 2 = invalid input/configuration or report write failure.

## Scope and limits

- This is an offline metadata tool. It cannot verify that referenced image
  files exist, decode images, establish cross-camera synchronization, or
  establish sensor calibration.
- This is not a robot controller or a safety monitor. It never opens camera
  paths, sends actions to devices, connects to a robot, or recommends physical
  motion. Passing checks does not demonstrate a successful robot movement.
- CSV/JSON exports must first be mapped to the documented schema; this
  package is not an adapter for a native robotics framework or a ROS bag.
- The auditor currently loads the manifest into memory. For very large
  exports, audit bounded batches; frame gaps across separate invocations
  will not be evaluated.
- Example data consists only of synthetic placeholder paths and arbitrary
  numeric values; it contains no captured image data or actual robot actions.

## Test locally

```bash
python -m unittest discover -s tests -v
```

The repository includes a GitHub Actions configuration to repeat tests and
exercise the two CLI examples on Python 3.10–3.13.

## LeRobot v3 native data preflight (v0.2.0)

Optional PyArrow support: `python -m pip install '.[lerobot]'`. The existing CSV/JSON audit has no new required dependency.

For a **complete single-shard** LeRobot v3 dataset, supply the frame and episode metadata Parquet files and its info.json, for example:

```sh
python -m robodatasetdoctor frames.parquet --lerobot-v3-info info.json --lerobot-v3-episodes episodes.parquet --max-gap .05 --json
```

The read-only preflight derives the required action-vector names and optional state-vector dimensions from explicitly declared features. Supports a flat ordered names list or the exact single `{"motors": [...]}` group seen in legacy-converted ALOHA datasets, with the same width and uniqueness checks. See [ALOHA validation](validation/aloha-static-battery.md). It checks vector width and finite values, contiguous global indices, per-episode frame ordering, total frame/episode counts, exact episode range membership, and declared video index/time-range metadata; duration tolerance is one nominal frame (length/fps). Input SHA-256 values are reported for reproducibility. `--bounds` may supply bounds for declared action channels. `--action` and `--camera` are rejected in this mode; no implied camera file or footage checks. Multi-shard/partial datasets are not supported by this complete single-shard preflight. No video files, images, drivers or hardware are opened; synchronization and actual motion remain unverified. See the older [LeRobot validation](validation/lerobot-public-recordings.md) for pinned public artifacts.

## Export whole clean episodes

```sh
python -m robodatasetdoctor examples/clean.csv --camera front --camera side --export-clean clean-episodes.json --report clean-audit.json
```

Writes CSV/JSON input as a new JSON manifest, retaining original row order and values for episodes with no findings. An episode with any finding is excluded entirely so the export does not create gaps inside a demonstration. Add `--export-allow-warnings` to retain episodes whose findings are all warnings; errors still exclude an episode. Rows without a valid episode ID are excluded. Existing files are never overwritten. The exit code still describes the original audit, so it remains 1 when the original input has findings. Camera files are not copied. This option does not support LeRobot Parquet preflight.

## Latest verification

On December 30, 2026, `python3 -m unittest discover -s tests -v`: **71/71 tests passed**. See [verification results](validation/2026-12-30-development.md). The export checks metadata only; it does not inspect image contents or control a robot.
