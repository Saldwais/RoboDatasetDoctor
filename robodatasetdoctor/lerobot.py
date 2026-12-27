"""Read-only preflight of a complete, single-shard LeRobot v3 dataset.

This adapter does not open or decode image/video files.
"""
from __future__ import annotations

from hashlib import sha256
import math
from pathlib import Path
from typing import Any

from .audit import Config, InputError, audit, _load_json, _number


def _natural(value, name, minimum=0):
    if type(value) is not int or not minimum <= value <= 2**63-1:
        raise InputError(f"{name} must be an integer >= {minimum}")
    return value


def _names(spec, label):
    if not isinstance(spec, dict):
        raise InputError(f"missing feature {label}")
    shape, names = spec.get("shape"), spec.get("names")
    # Legacy-converted ALOHA datasets group motor names under a single
    # "motors" key. Accept exactly this unambiguous variant; do not infer
    # ordering across arbitrary groups, unnamed features or nested dimensions.
    if isinstance(names, dict) and set(names) == {"motors"}:
        names = names["motors"]
    if (not isinstance(shape, list) or len(shape) != 1
        or type(shape[0]) is not int or shape[0] <= 0
        or not isinstance(names, list) or len(names) != shape[0]
        or any(not isinstance(n,str) or not n.strip() or n != n.strip() for n in names)
        or len(set(names)) != len(names)):
        raise InputError(f"{label} must declare a unique named 1D vector")
    return names


def preflight(frames, episodes, info, *, max_gap=None, bounds=None):
    """Audit supplied loaded rows; provenance and Parquet reader are separate."""
    if not isinstance(info, dict) or info.get("codebase_version") != "v3.0":
        raise InputError("only explicit LeRobot codebase_version v3.0 is supported")
    total = _natural(info.get("total_frames"), "total_frames", 1)
    num_episodes = _natural(info.get("total_episodes"), "total_episodes", 1)
    fps = _number(info.get("fps"))
    if fps is None or fps <= 0 or not math.isfinite(1/fps):
        raise InputError("fps must be finite and positive")
    features = info.get("features")
    if not isinstance(features, dict):
        raise InputError("features must be an object")
    actions = _names(features.get("action"), "action")
    states = _names(features.get("observation.state"), "observation.state") if "observation.state" in features else None
    cameras = sorted(k for k,v in features.items() if isinstance(v,dict) and v.get("dtype") == "video")
    if bounds and set(bounds)-set(actions):
        raise InputError("action bounds name an undeclared channel")
    findings = []
    def flag(code, row, episode, frame, field, message):
        findings.append(dict(code=code, severity="error", row=row, episode=episode, frame=frame, field=field, message=message))
    if len(frames) != total:
        flag("FRAME_TOTAL_MISMATCH",0,None,None,"total_frames","full single-shard frame count differs from info metadata")
    if len(episodes) != num_episodes:
        flag("EPISODE_TOTAL_MISMATCH",0,None,None,"total_episodes","full single-shard episode count differs from info metadata")
    converted = []
    by_episode = {}
    for i,r in enumerate(frames):
        if not isinstance(r,dict):
            raise InputError("frame row must be an object")
        e,f,x = r.get("episode_index"),r.get("frame_index"),r.get("index")
        ep = str(e) if type(e) is int and e>=0 else None
        fr = f if type(f) is int and f>=0 else None
        if type(x) is not int or x != i:
            flag("GLOBAL_INDEX_MISMATCH",i+1,ep,fr,"index","expected contiguous zero-based original global index")
        if ep is not None:
            by_episode.setdefault(e, []).append((i, f))
        a = r.get("action")
        if not isinstance(a,list) or len(a)!=len(actions):
            flag("ACTION_VECTOR_SHAPE",i+1,ep,fr,"action",f"expected exactly {len(actions)} values")
            a = [] if not isinstance(a,list) else a
        if states is not None:
            state = r.get("observation.state")
            if not isinstance(state,list) or len(state)!=len(states):
                flag("STATE_VECTOR_SHAPE",i+1,ep,fr,"observation.state",f"expected exactly {len(states)} values")
            elif any(type(v) not in (int,float) or _number(v) is None for v in state):
                flag("INVALID_STATE",i+1,ep,fr,"observation.state","state vector contains a nonnumeric or nonfinite value")
        if any(type(v) not in (int,float) or _number(v) is None for v in a):
            flag("INVALID_ACTION_VECTOR",i+1,ep,fr,"action","action vector contains nonnumeric or nonfinite value")
        ts = r.get("timestamp")
        converted.append({"episode":e if ep is not None else None,"frame":f if fr is not None else None,
            "timestamp":ts if type(ts) in (int,float) else None,"actions":dict(zip(actions,a))})
    seen=set()
    ranges=[]
    checked_video=0
    for i,r in enumerate(episodes,1):
        if not isinstance(r,dict):
            raise InputError("episode row must be an object")
        e=r.get("episode_index")
        if type(e) is not int or e < 0:
            flag("INVALID_EPISODE_METADATA",i,None,None,"episode_index","expected nonnegative integer")
            continue
        ep=str(e)
        if e in seen:
            flag("DUPLICATE_EPISODE_METADATA",i,ep,None,"episode_index","duplicate episode metadata row")
        seen.add(e)
        lo,hi,length = (r.get(x) for x in ("dataset_from_index","dataset_to_index","length"))
        valid_range=(all(type(v) is int for v in (lo,hi,length)) and 0<=lo<hi<=total and hi-lo==length)
        if not valid_range:
            flag("INVALID_EPISODE_RANGE",i,ep,None,"dataset_from_index","expected [from,to) range and matching length within dataset")
        else:
            ranges.append((lo,hi))
            observed=by_episode.get(e,[])
            if len(observed)!=length or any(g!=lo+k or f!=k for k,(g,f) in enumerate(observed)):
                flag("EPISODE_RANGE_MISMATCH",i,ep,None,"dataset_from_index","data rows do not match declared contiguous episode range/frame indices")
        for cam in cameras:
            prefix="videos/"+cam+"/"
            start,stop = (_number(r.get(prefix+k)) for k in ("from_timestamp","to_timestamp"))
            ids = [r.get(prefix+k) for k in ("chunk_index","file_index")]
            valid=(start is not None and stop is not None and 0<=start<stop
                   and all(type(v) is int and v>=0 for v in ids))
            if not valid:
                flag("INVALID_VIDEO_METADATA",i,ep,None,cam,"missing/invalid declared video indices or time range")
            else:
                checked_video+=1
                if valid_range and (not math.isfinite(length/fps) or abs((stop-start)-length/fps) > 1/fps+1e-9):
                    flag("VIDEO_DURATION_MISMATCH",i,ep,None,cam,"declared duration differs from length/fps by over one nominal frame")
    if seen != set(by_episode) or len(seen)!=num_episodes or min(seen,default=-1)!=0 or max(seen,default=-1)!=num_episodes-1:
        flag("EPISODE_SET_MISMATCH",0,None,None,"episode_index","expected same contiguous episode IDs in data and metadata")
    cursor=0
    for lo,hi in sorted(ranges):
        if lo!=cursor:
            flag("EPISODE_RANGE_COVERAGE",0,None,None,"dataset_from_index","episode ranges overlap or leave a gap")
            break
        cursor=hi
    if cursor!=total:
        flag("EPISODE_RANGE_COVERAGE",0,None,None,"dataset_to_index","episode ranges do not cover full declared dataset")
    report=audit(converted,Config(actions=tuple(actions),max_gap=max_gap,bounds=bounds or {}))
    report["findings"].extend(findings)
    from collections import Counter
    all_findings=report["findings"]
    report["summary"]={"errors":sum(f["severity"]=="error" for f in all_findings),
        "warnings":sum(f["severity"]=="warning" for f in all_findings),
        "total":len(all_findings),"by_code":dict(sorted(Counter(f["code"] for f in all_findings).items()))}
    report["lerobot_v3"]={"manifest_scope":"complete single-shard dataset only",
        "declared_frames":total,"declared_episodes":num_episodes,"fps":fps,
        "declared_action_channels":actions,"state_vector_channels":states,
        "declared_video_streams":cameras,"valid_video_metadata_ranges":checked_video,
        "video_metadata_duration_tolerance_seconds":1/fps,
        "camera_files_verified":False,"image_content_verified":False}
    report["scope"]="Offline single-shard LeRobot v3 preflight: numeric/frame/episode and declared video range metadata only. No actual robot motion, video file existence, decoded frames or camera synchronization validated."
    return report


def load_parquet_preflight(frames_path:Path, episodes_path:Path, info_path:Path, **kwargs):
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise InputError("LeRobot v3 preflight needs the optional dependency pyarrow; install robodatasetdoctor[lerobot]") from exc
    info=_load_json(info_path)
    # Restrict loaded columns, rather than decoding unrelated image columns.
    features=info.get("features",{}) if isinstance(info,dict) else {}
    if not isinstance(features,dict): raise InputError("features must be an object")
    frame_cols=["episode_index","frame_index","index","timestamp","action"]
    if "observation.state" in features: frame_cols.append("observation.state")
    episode_cols=["episode_index","dataset_from_index","dataset_to_index","length"]
    for key,value in features.items():
        if isinstance(value,dict) and value.get("dtype")=="video":
            episode_cols.extend("videos/"+key+"/"+x for x in ("chunk_index","file_index","from_timestamp","to_timestamp"))
    try:
        frames=pq.read_table(frames_path,columns=frame_cols).to_pylist()
        episodes=pq.read_table(episodes_path,columns=episode_cols).to_pylist()
    except (OSError,ValueError,TypeError) as exc:
        raise InputError(f"cannot read required Parquet metadata columns: {exc}") from exc
    report=preflight(frames,episodes,info,**kwargs)
    def hash_file(path):
        h=sha256()
        with path.open("rb") as handle:
            for data in iter(lambda:handle.read(1024*1024),b""):h.update(data)
        return h.hexdigest()
    report["lerobot_v3"]["input_sha256"]={k:hash_file(p) for k,p in (("frames",frames_path),("episodes",episodes_path),("info",info_path))}
    return report
