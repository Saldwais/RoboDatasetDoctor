"""Input parsing and deterministic integrity checks.

The manifest is metadata, not executable instructions. No device, image,
network, or robotics driver is accessed by this module.
"""
from __future__ import annotations

import csv
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping


class InputError(ValueError):
    """A file or configuration does not match the supported input format."""


@dataclass(frozen=True)
class Config:
    cameras: tuple[str, ...] = ()
    actions: tuple[str, ...] = ()
    max_gap: float | None = None
    bounds: Mapping[str, tuple[float, float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.max_gap is not None:
            gap = _number(self.max_gap)
            if gap is None or gap <= 0:
                raise InputError("max-gap must be a finite positive number of seconds")
            object.__setattr__(self, "max_gap", gap)
        for name in (*self.cameras, *self.actions):
            if not isinstance(name, str) or not name.strip() or name != name.strip():
                raise InputError("camera/action names must be non-empty strings without surrounding whitespace")
        clean_bounds = validate_bounds(self.bounds)
        object.__setattr__(self, "bounds", clean_bounds)
        object.__setattr__(self, "cameras", tuple(dict.fromkeys(self.cameras)))
        object.__setattr__(self, "actions", tuple(dict.fromkeys((*self.actions, *sorted(clean_bounds)))))


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    row: int
    episode: str | None
    frame: int | None
    field: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return dict(vars(self))


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _frame(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def validate_bounds(raw: Any) -> dict[str, tuple[float, float]]:
    if not isinstance(raw, Mapping):
        raise InputError("bounds must be an object of action names to [lower, upper]")
    result = {}
    for name, pair in raw.items():
        if not isinstance(name, str) or not name.strip() or name != name.strip():
            raise InputError("bound names must be non-empty strings without surrounding whitespace")
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise InputError(f"bound for {name!r} must be [lower, upper]")
        lower, upper = map(_number, pair)
        if lower is None or upper is None or lower > upper:
            raise InputError(f"invalid finite ordered bounds for {name!r}")
        result[name] = (lower, upper)
    return result


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8-sig") as stream:
            return json.load(stream, object_pairs_hook=_reject_duplicate_keys)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InputError(f"cannot read JSON {path}: {exc}") from exc


def load_bounds(path: Path) -> dict[str, tuple[float, float]]:
    return validate_bounds(_load_json(path))


def load_manifest(path: Path) -> list[dict[str, Any]]:
    """Read canonical flat CSV rows or a nested JSON manifest."""
    if path.suffix.lower() == ".json":
        data = _load_json(path)
        if isinstance(data, dict):
            data = data.get("frames")
        if not isinstance(data, list):
            raise InputError("JSON manifest must be a list or an object with a frames list")
        if any(not isinstance(row, dict) for row in data):
            raise InputError("every JSON frame must be an object")
        return data
    if path.suffix.lower() == ".csv":
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream, strict=True)
                columns = reader.fieldnames or []
                if not columns or len(set(columns)) != len(columns):
                    raise InputError("CSV must have unique column names")
                missing = {"episode", "frame", "timestamp"} - set(columns)
                if missing:
                    raise InputError("CSV missing required columns: " + ", ".join(sorted(missing)))
                if any(name in ("camera.", "action.") for name in columns):
                    raise InputError("camera./action. columns must name a channel")
                records = []
                for row in reader:
                    if None in row:
                        raise InputError(f"CSV data row {len(records)+1} has extra values")
                    records.append({
                        "episode": row.get("episode"),
                        "frame": row.get("frame"),
                        "timestamp": row.get("timestamp"),
                        "cameras": {k[7:]: v for k, v in row.items() if k.startswith("camera.")},
                        "actions": {k[7:]: v for k, v in row.items() if k.startswith("action.")},
                    })
                return records
        except (OSError, UnicodeError, csv.Error) as exc:
            raise InputError(f"cannot read CSV {path}: {exc}") from exc
    raise InputError("supported manifest file extensions: .csv and .json")


def _episode(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None


def audit(rows: Iterable[Mapping[str, Any]], config: Config) -> dict[str, Any]:
    """Check frame order in exported order, independently per episode.

    Returns a JSON-serializable report; raw camera references are never
    opened, and numeric actions are never sent to any external system.
    """
    findings: list[Finding] = []
    episodes: Counter[str] = Counter()
    last_frames: dict[str, int] = {}
    last_times: dict[str, float] = {}
    seen: dict[str, set[int]] = {}
    row_count = 0
    for i, row in enumerate(rows, 1):
        row_count = i
        if not isinstance(row, Mapping):
            raise InputError(f"row {i} must be an object")
        episode = _episode(row.get("episode"))
        frame = _frame(row.get("frame"))
        timestamp = _number(row.get("timestamp"))
        if timestamp is not None and timestamp < 0:
            timestamp = None

        def add(code: str, field: str, message: str, severity: str = "error") -> None:
            findings.append(Finding(code, severity, i, episode, frame, field, message))

        if episode is None:
            add("INVALID_EPISODE", "episode", "expected a non-empty episode ID")
        else:
            episodes[episode] += 1
        if frame is None:
            add("INVALID_FRAME", "frame", "expected a nonnegative integer frame number")
        if timestamp is None:
            add("INVALID_TIMESTAMP", "timestamp", "expected nonnegative finite seconds")
        if episode is not None and frame is not None:
            known = seen.setdefault(episode, set())
            if frame in known:
                add("DUPLICATE_FRAME", "frame", f"frame {frame} already appeared in this episode")
            known.add(frame)
            previous_frame = last_frames.get(episode)
            if previous_frame is not None:
                if frame < previous_frame:
                    add("NON_MONOTONIC_FRAME", "frame", f"frame decreased from {previous_frame} to {frame}")
                elif frame > previous_frame + 1:
                    add("FRAME_GAP", "frame", f"{frame - previous_frame - 1} frame ID(s) skipped", "warning")
            last_frames[episode] = frame
        if episode is not None and timestamp is not None:
            previous_time = last_times.get(episode)
            if previous_time is not None:
                delta = timestamp - previous_time
                if delta <= 0:
                    add("NON_MONOTONIC_TIMESTAMP", "timestamp", "timestamp did not increase")
                elif config.max_gap is not None and delta > config.max_gap and not math.isclose(
                    delta, config.max_gap, rel_tol=1e-12, abs_tol=0.0
                ):
                    add("TIMESTAMP_GAP", "timestamp",
                        f"{delta:.9g} s exceeds {config.max_gap:.9g} s threshold", "warning")
            last_times[episode] = timestamp

        cameras = row.get("cameras", {})
        if not isinstance(cameras, Mapping):
            add("INVALID_CAMERA_MAP", "cameras", "expected an object of camera names to references")
            cameras = {}
        for name in config.cameras:
            value = cameras.get(name)
            if _missing(value):
                add("MISSING_CAMERA", f"cameras.{name}", f"missing reference for {name}")
            elif not isinstance(value, str):
                add("INVALID_CAMERA_REFERENCE", f"cameras.{name}", f"reference for {name} must be a string")
        actions = row.get("actions", {})
        if not isinstance(actions, Mapping):
            add("INVALID_ACTION_MAP", "actions", "expected an object of action names to numeric values")
            actions = {}
        for name in config.actions:
            value = actions.get(name)
            if _missing(value):
                add("MISSING_ACTION", f"actions.{name}", f"missing value for {name}")
                continue
            number = _number(value)
            if number is None:
                add("INVALID_ACTION", f"actions.{name}", f"non-finite or non-numeric value for {name}")
                continue
            if name in config.bounds:
                lower, upper = config.bounds[name]
                if not lower <= number <= upper:
                    add("OUT_OF_BOUNDS", f"actions.{name}", f"{number:.9g} outside [{lower:.9g}, {upper:.9g}]", "warning")

    if not row_count:
        findings.append(Finding("EMPTY_DATASET", "error", 0, None, None, "frames", "manifest has no frames"))
    counts = Counter(f.code for f in findings)
    severity = Counter(f.severity for f in findings)
    return {
        "schema_version": 1,
        "rows": row_count,
        "episodes": dict(sorted(episodes.items())),
        "config": {
            "required_cameras": list(config.cameras),
            "required_actions": list(config.actions),
            "max_timestamp_gap_seconds": config.max_gap,
            "action_bounds": {k: list(v) for k, v in sorted(config.bounds.items())},
        },
        "summary": {
            "errors": severity["error"],
            "warnings": severity["warning"],
            "total": len(findings),
            "by_code": dict(sorted(counts.items())),
        },
        "findings": [f.as_dict() for f in findings],
        "scope": "Offline metadata integrity only; no validation of actual robot motion or image contents.",
    }


def human_report(report: Mapping[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "RoboDatasetDoctor — offline manifest audit",
        f"Rows: {report['rows']} | Episodes: {len(report['episodes'])}",
        f"Errors: {summary['errors']} | Warnings: {summary['warnings']}",
    ]
    for key, count in report["episodes"].items():
        lines.append(f"  Episode {key!r}: {count} row(s)")
    if report["findings"]:
        lines.append("Findings:")
        for finding in report["findings"]:
            lines.append(
                f"  [{finding['severity'].upper()}] {finding['code']} "
                f"row {finding['row']} episode={finding['episode']!r} frame={finding['frame']!r} "
                f"({finding['field']}): {finding['message']}"
            )
    else:
        lines.append("No findings with the selected checks.")
    lines.append(report["scope"])
    return "\n".join(lines)
