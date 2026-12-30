# Verification results — December 30, 2026

Recorded: 2026-12-30 15:57 CST (America/Chicago, local clock).
Base commit: `58b1955b9030f8d73414ed2ddfa8efeca8e238ca`. Tests cover the working changes on branch `grok/develop-and-evidence`, before the evidence commit.

## Change

Added `--export-clean` to write whole episodes without findings to a new JSON manifest, with an optional setting to retain warning-only episodes.

## Results

| Command (from repository root) | Tests | Result | Exit code |
|---|---:|---|---:|
| `python3 -m unittest discover -s tests -v` | 71 | 71 passed, 0 skipped, 0 failed | 0 |

The final run used optional PyArrow 27.0.0. The baseline run had skipped the native Parquet test because PyArrow was absent; that test passed in the final run.

Baseline: 66 tests. Final: 71 tests (5 added).

## Environment and limitations

- Linux; Python 3.13.5.
- The export checks metadata only; it does not inspect image contents or control a robot.
- No paid API calls were made.
