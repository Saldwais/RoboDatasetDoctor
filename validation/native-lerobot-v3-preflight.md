# Native LeRobot v3 Parquet preflight, v0.2.0

Executed 2026-12-27 UTC using the exact public artifacts from [the initial validation](lerobot-public-recordings.md). Local CPU, no paid service. This mode avoids manual export for the complete single-shard dataset and preserves the earlier audit.

Input SHA-256:
- frames.parquet: `579ad57e2454359fa9f2c0e83525991bd2e0305b7b2914d0b1181da3c6ad9949`
- episodes.parquet: `191998bffd2680c477a4000270cf943bc423ba5fb54ee8b8244b57db062c5209`
- info.json: `254909942a6cbfb4692a239e4d0aa5c68ec8eb16f81b6593985ea7f2bb2823e3`

All are pinned to the public LeRobot revision f641879e22172be7e8161d5e6c1503c2d2feb657; source paths and attribution appear in the linked prior validation.

```sh
python -m pip install '.[lerobot]'
python -m robodatasetdoctor frames.parquet --lerobot-v3-info info.json --lerobot-v3-episodes episodes.parquet --max-gap .05 --json
```

| Actual CLI run | Rows | Exit | Result |
|---|---:|---:|---|
| Unmodified real source | 11,939 | 0 | 0 findings; 50 episodes; 6 declared action channels, 6 state channels, 100 declared video index/time ranges |
| Copy with action vector shortened at row index 10 | 11,939 | 1 | ACTION_VECTOR_SHAPE and MISSING_ACTION |
| Copy with first episode up-video end-time increased by 5 seconds | 11,939 | 1 | VIDEO_DURATION_MISMATCH |

Controlled variants preserve unrelated values, and are generated with PyArrow: for the first copy shorten `pq.read_table(frames_path).to_pylist()[10]["action"]` by one element; for the second increase `episodes[0]["videos/observation.images.up/to_timestamp"]` by 5. Write separate Parquet files with `pq.write_table(pa.Table.from_pylist(rows), output)`, then invoke the same CLI swapping one source file. No source modifications or raw data redistribution.

The CLI compares exact episode IDs/ranges/global indices and finite declared action/state vectors. The 100 video range entries are metadata only; files/video content, actual sync and motion were not checked. A multi-shard dataset is not supported by this complete single-shard mode.

63 distinct local tests passed, including 16 added preflight and optional-Parquet CLI tests; existing standard-library CSV/JSON interface unchanged aside from version reporting.
