# Independent real-data preflight: ALOHA Static Battery

Source: [LeRobot / ALOHA static battery](https://huggingface.co/datasets/lerobot/aloha_static_battery/tree/06dc3da83c4fd3d1889b00f1dfd3780da8421f64), Apache-2.0. 49 recorded demonstrations, 600 frames each, 50 Hz. The repository lists the robot type as unknown and provides generic motor names, so this validates supplied numeric and metadata records only. No inference about physical success or exact channel calibration.

Reproduce from the RoboDatasetDoctor checkout (PyArrow 25.0.1 used):

```sh
base=https://huggingface.co/datasets/lerobot/aloha_static_battery/resolve/06dc3da83c4fd3d1889b00f1dfd3780da8421f64
curl -fL "$base/data/chunk-000/file-000.parquet" -o frames.parquet
curl -fL "$base/meta/episodes/chunk-000/file-000.parquet" -o episodes.parquet
curl -fL "$base/meta/info.json" -o info.json
python -m pip install '.[lerobot]'
python -m robodatasetdoctor frames.parquet --lerobot-v3-info info.json --lerobot-v3-episodes episodes.parquet --max-gap .03 --json
python -m unittest discover -s tests -v
```

SHA-256:
- frames: `0e3bd584b8f4f442d84458f3a4f27ed8c6b1fc6557911bcedf55c345ff3a17d4`
- episodes: `b7f0aec971cd4ee4937c9778f05e8a99ff316f82fe32e448ad96b849d040747c`
- info: `7731c3266c8167657303e6d25e824b5a20076ddc800c2f7d9a4eb8704a142a42`

| Actual CLI run | Exit | Findings |
|---|---:|---|
| v0.2.0 at b01174a, original unchanged files | 2 | Rejected action metadata: "action must declare a unique named 1D vector" |
| v0.2.0, temporary derived info where action and state names replaced with names["motors"] | 0 | 0 errors, 0 warnings |
| Updated reader, original unchanged files | 0 | 0 errors, 0 warnings |

The public dataset exposes 14 motor names under the exact single group `{"motors": [...]}` for action and state. The updated reader explicitly accepts that one structure, rejects ambiguous/grouped invalid alternatives, and preserves all existing width, finite-value, unique-name, indexing and timing checks.

29,400 original records, all 49 episodes, 14 action dimensions and 14 observed-state dimensions, 196 declared video index/time ranges, 50 Hz, maximum selected inter-frame gap 0.03 s. 66 local unit/CLI tests pass (three added tests). No camera files were opened or decoded; no synchronization, actual motion, task success, hardware, calibration, or safety verified. No external project was modified and no raw data is redistributed.
