"""Command line interface for RoboDatasetDoctor."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .audit import Config, InputError, audit, human_report, load_bounds, load_manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="robodatasetdoctor",
        description="Audit exported robot demonstration metadata without accessing robot hardware.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("manifest", type=Path, help="CSV or JSON manifest")
    parser.add_argument("--camera", action="append", default=[], metavar="NAME",
                        help="required camera reference, repeat for each camera")
    parser.add_argument("--action", action="append", default=[], metavar="NAME",
                        help="required numeric action channel, repeat for each channel")
    parser.add_argument("--max-gap", type=float, metavar="SECONDS",
                        help="warn for timestamp gaps above the threshold")
    parser.add_argument("--bounds", type=Path, help="JSON object of channel names to [lower, upper]")
    parser.add_argument("--json", action="store_true", help="print JSON instead of the human report")
    parser.add_argument("--report", type=Path, help="also write the JSON report to a new file")
    args = parser.parse_args(argv)
    try:
        config = Config(tuple(args.camera), tuple(args.action), args.max_gap,
                        load_bounds(args.bounds) if args.bounds else {})
        report = audit(load_manifest(args.manifest), config)
        serialized = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
        if args.report:
            # Avoid clobbering a source file or a previous audit.
            with args.report.open("x", encoding="utf-8") as stream:
                stream.write(serialized + "\n")
    except (InputError, OSError) as exc:
        print(f"robodatasetdoctor: {exc}", file=sys.stderr)
        return 2
    print(serialized if args.json else human_report(report))
    return 1 if report["summary"]["total"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
