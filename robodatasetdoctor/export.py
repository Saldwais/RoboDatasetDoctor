"""Export whole episodes according to the existing audit findings."""
from collections import Counter
import json

from .audit import InputError, _episode


def clean_export(rows, report, *, allow_warnings=False):
    findings = {}
    unassigned = []
    for finding in report["findings"]:
        episode = finding["episode"]
        if episode is None:
            unassigned.append(finding["row"])
        else:
            findings.setdefault(episode, []).append(finding)

    excluded = {}
    for episode, items in findings.items():
        blocking = [f for f in items if not (allow_warnings and f["severity"] == "warning")]
        if blocking:
            excluded[episode] = dict(sorted(Counter(f["code"] for f in blocking).items()))

    retained, dropped_rows = [], []
    for i, row in enumerate(rows, 1):
        episode = _episode(row.get("episode"))
        if episode is None or episode in excluded:
            dropped_rows.append(i)
        else:
            retained.append(row)
    data = {"frames": retained}
    try:
        serialized = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    except (ValueError, TypeError) as exc:
        raise InputError("retained frames contain values that cannot be exported as finite JSON") from exc

    summary = {
        "policy": "exclude_errors" if allow_warnings else "exclude_all_findings",
        "retained_episodes": [e for e in report["episodes"] if e not in excluded],
        "excluded_episodes": [
            {"episode": e, "rows": report["episodes"][e], "reasons": excluded[e]}
            for e in report["episodes"] if e in excluded
        ],
        "unassigned_rows_excluded": sorted(set(
            i for i, row in enumerate(rows, 1) if _episode(row.get("episode")) is None)),
        "retained_rows": len(retained),
        "excluded_rows": len(dropped_rows),
        "scope": "Whole episodes selected using the requested audit checks. Camera files are not copied or opened.",
    }
    return serialized, summary
