# Additional external dataset validation: SAGE physical SO-101 command recordings

Executed December 27, 2026 UTC. This is an independent real recorded-data test, additional to [the LeRobot public recording audit](lerobot-public-recordings.md).

## Pinned sources

- [isaac-sim2real/sage at commit 5b31cfa](https://github.com/isaac-sim2real/sage/tree/5b31cfa35416d1300b5099557049bd8e9cb4507d/output/real/so101/custom), Apache-2.0 project. Three actual real-robot experiments `pick_place`, `circular_motion`, `slow_precision`.
- [RoboDatasetDoctor tested commit](https://github.com/Saldwais/RoboDatasetDoctor/commit/a3ab1cb06538d459271482fb7ac512aec28f5c84). Python 3.12.16.
- [Full reproducible download, mapping, command-line test script, and separate response replay report](https://github.com/Saldwais/SimRealAudit/blob/9e86abd2a1bb9b2d9819ebc1be591bd4c640c4c2/validation/sage-so101-heldout-replay.md).

The source `control.csv` has timestamped arrays of six commanded positions. We exported the original row order unchanged, episode name as the episode ID, generated a zero-based row enumeration (the source does not contain explicit frame IDs), subtracted each recorded motion-start timestamp, converted microseconds to seconds, and expanded the six position values to `action.joint_1_rad` through `action.joint_6_rad`. Source timestamps were also independently compared with the corresponding measured motor-state timestamps; all rows matched exactly. Vectors were checked for six finite values, and event timestamps matched first/last rows. No physical action bounds were assumed. Max-gap threshold = 0.04 seconds (diagnostic, not a robot safety criterion). The declared real-recording results are:

| Real episode | Rows | Nominal observed median timestep (s) |
|---|---:|---:|
| pick_place | 4,840 | 0.0200593 |
| circular_motion | 4,700 | 0.0200591 |
| slow_precision | 2,000 | 0.0200588 |
| Total | **11,540** | |

| CLI run | Rows | Errors | Warnings | Exit | Findings |
|---|---:|---:|---:|---:|---|
| Original exported command manifest | 11,540 | 0 | 0 | 0 | None under selected checks |
| Delete one interior row after export (control) | 11,539 | 0 | 2 | 1 | FRAME_GAP, TIMESTAMP_GAP |
| Blank an action after export (control) | 11,540 | 1 | 0 | 1 | MISSING_ACTION |

Both controlled alterations were detected; these are intentionally introduced manifest faults, **not defects in SAGE's original data**. The frame gap is interpretable only after export, because row enumeration was created during export. A source-level missing frame might be detected by the chosen timestamp-gap threshold, but cannot be established from generated frame IDs. No cameras were present in these selected logs, so no image/camera checks, image quality, calibration, grasp success or hardware safety were assessed. This test does not actuate a robot.

No raw source data or row values republished; all outputs can be reproduced through the pinned source links and linked script. No paid API or GPU used.
