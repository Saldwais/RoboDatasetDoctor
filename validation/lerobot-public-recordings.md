# External recording audit: public LeRobot pick-and-place data

**Executed December 27, 2026 (UTC).** This is an independent real-data **manifest audit**, not a live robot experiment, success-rate measurement, or safety certification.

## Sources and reproducibility

- [LeRobot public pick-and-place dataset, pinned revision](https://huggingface.co/datasets/lerobot/svla_so101_pickplace/tree/f641879e22172be7e8161d5e6c1503c2d2feb657), dataset card identifies Apache-2.0. Repository name includes SO-101; `meta/info.json` identifies the recorded `robot_type` as `so100_follower`. We retain that distinction and do not infer the physical model independently.
- RoboDatasetDoctor source commit [19119e7](https://github.com/Saldwais/RoboDatasetDoctor/commit/19119e768bd1339f0eb8e4cc716b829c6c3cf852).
- Python 3.12.16, PyArrow 25.0.1, LeRobot layout v3.0, nominal 30 Hz.
- Three downloaded files (445,904 bytes total), SHA-256:

| File | SHA-256 |
|---|---|
| meta/info.json | `254909942a6cbfb4692a239e4d0aa5c68ec8eb16f81b6593985ea7f2bb2823e3` |
| data/chunk-000/file-000.parquet | `579ad57e2454359fa9f2c0e83525991bd2e0305b7b2914d0b1181da3c6ad9949` |
| meta/episodes/chunk-000/file-000.parquet | `191998bffd2680c477a4000270cf943bc423ba5fb54ee8b8244b57db062c5209` |

## Observed results

The unchanged external recording contains **11,939 frames from 50 episodes**. We exported original row order, timestamps, episode/frame IDs and the six numeric action fields, without sorting, filling data, or inventing camera paths. The diagnostic gap threshold was 0.050 s (1.5 nominal frame periods); no physical action limits were assumed.

| Case | Frames | CLI exit | Errors | Warnings | Observed finding |
|---|---:|---:|---:|---:|---|
| Unchanged original | 11,939 | 0 | 0 | 0 | No findings under selected tabular checks |
| Delete one interior row, controlled alteration | 11,938 | 1 | 0 | 2 | `FRAME_GAP`, `TIMESTAMP_GAP` (0.0666666701 s) |
| Duplicate one row, controlled alteration | 11,940 | 1 | 2 | 0 | `DUPLICATE_FRAME`, `NON_MONOTONIC_TIMESTAMP` |
| Blank one required action, controlled alteration | 11,939 | 1 | 1 | 0 | `MISSING_ACTION` |

All three deliberately altered copies were detected. They are **not defects in the source dataset**. Separately, the script checked episode metadata counts, source ranges and 100 declared video time-range entries (2 cameras × 50 episodes), with no inconsistencies found. This is **metadata-only**: no videos were downloaded or decoded, no image quality, synchronization, physical pickup success or safety was evaluated. Commanded actions are not simulation results. No API calls to AI models, paid GPU resources, or private robot recordings were used.

## Reproduce

Use a fresh working directory; dependencies are free and locally installed. The following downloads only the three data files and the pinned source snapshot. No dataset content is redistributed here.

```sh
DATASET_REV=f641879e22172be7e8161d5e6c1503c2d2feb657
TOOL_REV=19119e768bd1339f0eb8e4cc716b829c6c3cf852
BASE="https://huggingface.co/datasets/lerobot/svla_so101_pickplace/resolve/$DATASET_REV"
curl -fsSL "$BASE/meta/info.json" -o info.json
curl -fsSL "$BASE/data/chunk-000/file-000.parquet" -o frames.parquet
curl -fsSL "$BASE/meta/episodes/chunk-000/file-000.parquet" -o episodes.parquet
curl -fsSL "https://codeload.github.com/Saldwais/RoboDatasetDoctor/tar.gz/$TOOL_REV" -o tool.tar.gz
mkdir tool
tar -xzf tool.tar.gz --strip-components=1 -C tool
python -m pip install pyarrow==25.0.1
sha256sum info.json frames.parquet episodes.parquet
```

Save the following as `run_audit.py` in that directory and run `python run_audit.py`. Four distinct CSV exports and their JSON reports are saved locally. Use a fresh directory to preserve the originals.

```python
import csv,json,collections,math,sys,subprocess
from pathlib import Path
import pyarrow.parquet as pq
p=Path(__file__).parent.resolve(); info=json.loads((p/'info.json').read_text()); names=info['features']['action']['names']; channels=['action.'+x for x in names]
raw=pq.read_table(p/'frames.parquet',columns=['episode_index','frame_index','timestamp','action','index']).to_pylist(); data=[]
for i,r in enumerate(raw):
    a=r['action']; assert isinstance(a,list) and len(a)==len(names), f'bad vector at source row {i}'
    data.append([r['episode_index'],r['frame_index'],r['timestamp'],*a])
assert len(data)==info['total_frames']; assert len({r[0] for r in data})==info['total_episodes']
header=['episode','frame','timestamp',*channels]
variants={'unchanged':data,'removed_row':data[:1]+data[2:],'duplicate_row':data[:2]+[data[1][:]]+data[2:],'missing_action':[r[:] for r in data]}
assert data[0][0]==data[1][0]==data[2][0] and data[2][1]-data[0][1]==2
variants['missing_action'][1][3]=''
for n,rows in variants.items():
    f=p/(n+'.csv')
    with f.open('w',newline='') as h: w=csv.writer(h);w.writerow(header);w.writerows(rows)
    cmd=[sys.executable,'-m','robodatasetdoctor',str(f),'--max-gap','0.050','--json']
    for channel in names: cmd+=['--action',channel]
    res=subprocess.run(cmd,cwd=p/'tool',capture_output=True,text=True)
    print(n,res.returncode,res.stderr)
    if res.returncode not in (0,1): raise SystemExit(res.stderr)
    o=json.loads(res.stdout); (p/(n+'.json')).write_text(res.stdout)
    print(o['summary']); print(list(o.get('findings',[]))[:4])
# independent, metadata-only checks of episode range, lengths, and per-camera declared range
meta=pq.read_table(p/'episodes.parquet').to_pylist(); counts=collections.Counter(r['episode_index'] for r in raw); prev=0; meta_errors=[]; video_checked=0
for m in meta:
    epi=m['episode_index']; count=counts[epi]; start=m['dataset_from_index']; end=m['dataset_to_index']
    if start!=prev or end-start!=count or count!=m['length'] or any(r['episode_index']!=epi or r['index']!=i for i,r in enumerate(raw[start:end],start)): meta_errors.append(('frame_range',epi))
    prev=end
    for cam in ('side','up'):
        base='videos/observation.images.'+cam+'/'
        start_t,end_t=m[base+'from_timestamp'],m[base+'to_timestamp']; video_checked+=1
        if not (math.isfinite(start_t) and math.isfinite(end_t) and 0<=start_t<end_t and math.isclose(end_t-start_t,count/info['fps'],abs_tol=1e-6) and isinstance(m[base+'chunk_index'],int) and isinstance(m[base+'file_index'],int)): meta_errors.append(('video_metadata',epi,cam))
assert prev==len(raw)
print('episode metadata count',len(meta),'video range metadata checks',video_checked,'errors',meta_errors)
```
