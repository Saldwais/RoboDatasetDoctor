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
    parser.add_argument("--lerobot-v3-info", type=Path, help="LeRobot v3 info.json, complete single-shard preflight")
    parser.add_argument("--lerobot-v3-episodes", type=Path, help="LeRobot v3 complete episode metadata Parquet")
    parser.add_argument("--camera", action="append", default=[], metavar="NAME",
                        help="required camera reference, repeat for each camera")
    parser.add_argument("--action", action="append", default=[], metavar="NAME",
                        help="required numeric action channel, repeat for each channel")
    parser.add_argument("--max-gap", type=float, metavar="SECONDS",
                        help="warn for timestamp gaps above the threshold")
    parser.add_argument("--bounds", type=Path, help="JSON object of channel names to [lower, upper]")
    parser.add_argument("--json", action="store_true", help="print JSON instead of the human report")
    parser.add_argument("--report", type=Path, help="also write the JSON report to a new file")
    parser.add_argument("--export-clean", type=Path, metavar="JSON",
                        help="write whole episodes without findings to a new JSON manifest (CSV/JSON input only)")
    parser.add_argument("--export-allow-warnings", action="store_true",
                        help="with --export-clean, retain episodes that have warnings but no errors")
    args = parser.parse_args(argv)
    try:
        config = Config(tuple(args.camera), tuple(args.action), args.max_gap,
                        load_bounds(args.bounds) if args.bounds else {})
        if args.export_allow_warnings and args.export_clean is None:
            raise InputError("--export-allow-warnings requires --export-clean")
        if args.export_clean is not None:
            if args.lerobot_v3_info or args.lerobot_v3_episodes:
                raise InputError("--export-clean supports CSV/JSON manifests, not LeRobot Parquet preflight")
            if args.export_clean.exists() or args.export_clean.is_symlink():
                raise InputError(f"export already exists: {args.export_clean}")
            if args.report is not None:
                if args.report.resolve() == args.export_clean.resolve():
                    raise InputError("--report and --export-clean must be different files")
                if args.report.exists() or args.report.is_symlink():
                    raise InputError(f"report already exists: {args.report}")
        exported = None
        if args.lerobot_v3_info or args.lerobot_v3_episodes:
            from .lerobot import load_parquet_preflight
            if not args.lerobot_v3_info or not args.lerobot_v3_episodes or args.manifest.suffix.lower() != ".parquet":
                raise InputError("LeRobot preflight requires a frame .parquet file and both --lerobot-v3-info/--lerobot-v3-episodes")
            if args.camera or args.action:
                raise InputError("LeRobot preflight derives named action/video metadata from info.json; camera file checks are not supported")
            report = load_parquet_preflight(args.manifest,args.lerobot_v3_episodes,args.lerobot_v3_info,max_gap=config.max_gap,bounds=config.bounds)
        else:
            rows = load_manifest(args.manifest)
            report = audit(rows, config)
            if args.export_clean is not None:
                from .export import clean_export
                exported, report["clean_export"] = clean_export(
                    rows, report, allow_warnings=args.export_allow_warnings)
        serialized = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
        if exported is not None:
            with args.export_clean.open("x", encoding="utf-8") as stream:
                stream.write(exported)
        if args.report:
            # Avoid clobbering a source file or a previous audit.
            with args.report.open("x", encoding="utf-8") as stream:
                stream.write(serialized + "\n")
    except (InputError, OSError) as exc:
        print(f"robodatasetdoctor: {exc}", file=sys.stderr)
        return 2
    output = serialized if args.json else human_report(report)
    if not args.json and "lerobot_v3" in report:
        output += "\nDeclared video metadata ranges checked: " + str(report["lerobot_v3"]["valid_video_metadata_ranges"])
    if not args.json and "clean_export" in report:
        info = report["clean_export"]
        output += ("\n" + f"Export: {len(info['retained_episodes'])} episode(s), "
                   f"{info['retained_rows']} row(s) retained; {info['excluded_rows']} row(s) excluded.")
    print(output)
    return 1 if report["summary"]["total"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
