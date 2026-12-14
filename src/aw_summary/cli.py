"""Command-line entry point for health checks and bounded activity reports."""

import argparse
import re
import sys
from datetime import UTC, date, datetime, timedelta
from importlib.metadata import version
from pathlib import Path

import requests

from . import activitywatch, aggregate, config
from .activitywatch import RetrievalError
from .intervals import tick
from .output import render_json, render_text

SCHEMA_VERSION = "1.1"


def civil_date(value: str) -> date:
    try:
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            return date.fromisoformat(value)
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("expected a calendar date in YYYY-MM-DD format")


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        description="Read and summarize ActivityWatch activity on loopback."
    )
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--health", action="store_true", help="check API and watcher freshness")
    mode.add_argument("--date", type=civil_date, metavar="DATE", help="retrieve one civil date")
    mode.add_argument(
        "--today", action="store_true", help="retrieve today through the retrieval time"
    )
    mode.add_argument("--yesterday", action="store_true", help="retrieve the previous civil date")
    mode.add_argument(
        "--range",
        nargs=2,
        type=civil_date,
        metavar=("START", "END"),
        help="retrieve an inclusive range of up to 31 civil dates",
    )
    cli.add_argument("--timezone", metavar="ZONE", help="override the configured IANA timezone")
    cli.add_argument("--config", type=Path, metavar="FILE", help="read settings from a TOML file")
    cli.add_argument("--json", action="store_true", help="emit a JSON report or runtime error")
    cli.add_argument(
        "--details", action="store_true", help="include all coverage intervals in JSON"
    )
    cli.add_argument(
        "--block-websites", action="store_true", help="include per-block website breakdowns in JSON"
    )
    cli.add_argument("--version", action="version", version=f"%(prog)s {version('aw-summary')}")
    return cli


def build_report(args, client: activitywatch.ReadClient, now: datetime) -> dict:
    settings = config.load(args.config)
    zone = config.timezone(args.timezone if args.timezone is not None else settings.timezone)
    as_of = tick(now)
    method = "aw-client/query_bucket"
    if args.health:
        method = "aw-client/health"
    else:
        today = now.astimezone(zone).date()
        selected = args.date or today - timedelta(days=int(args.yesterday))
        first, last = args.range or (selected, selected)
        (start, end), cutoff = config.boundaries(first, last, zone, now)

    version, buckets, warnings = activitywatch.inventory(client)
    if settings.legacy_approval:
        warnings.append(
            aggregate.warning("legacy_approved_domains_ignored", affects=["browser", "blocks"])
        )
    groups = activitywatch.device_groups(buckets)
    report = {
        "schema_version": SCHEMA_VERSION,
        "status": "ok",
        "kind": "health" if args.health else "activity",
        "timezone": zone.key,
        "retrieved_at": now.astimezone(zone).isoformat(),
        "source": {"name": "ActivityWatch", "method": method, "server_version": version},
        "devices": [],
        "warnings": warnings,
    }
    if args.health:
        latest = {}
        for bucket in buckets:
            result = activitywatch.latest(client, bucket)
            if result == []:
                latest[bucket.id] = None
                continue
            times = aggregate.event_times(result[0]) if result else None
            latest[bucket.id] = times[1] if times is not None else "invalid"
        for index, group in enumerate(groups, 1):
            report["devices"].append(
                {"id": f"device-{index}"} | aggregate.health_state(group, latest, now, zone)
            )
        return report

    report["interval"] = {
        "first_date": first.isoformat(),
        "last_date": last.isoformat(),
        "start": aggregate.stamp(start, zone),
        "end": aggregate.stamp(end, zone),
        "observed_through": aggregate.stamp(min(end, as_of), zone) if as_of >= start else None,
        "elapsed_seconds": (cutoff - start) / aggregate.SECOND,
        "has_unelapsed_time": cutoff < end,
        "coverage_interval_limit": None if args.details else aggregate.COVERAGE_DISPLAY_LIMIT,
    }
    if cutoff < end:
        warnings.append(aggregate.warning("interval_not_elapsed", affects=["coverage"]))
    raw = activitywatch.records(client, buckets, (start, cutoff))
    for index, group in enumerate(groups, 1):
        report["devices"].append(
            {"id": f"device-{index}"}
            | aggregate.summary(
                group,
                raw,
                (start, cutoff),
                zone,
                as_of,
                settings.disclosure,
                details=args.details,
                block_websites=args.block_websites,
            )
        )
    return report


def error_report(code: str, message: str) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "error",
        "error": {"code": code, "message": message},
    }


def main(argv: list[str] | None = None) -> int:
    cli = parser()
    args = cli.parse_args(argv)
    if args.block_websites and (not args.json or args.health):
        cli.error("--block-websites requires --json and an activity report")
    exit_code = 0
    try:
        with requests.Session() as session:
            report = build_report(args, activitywatch.ReadClient(session), datetime.now(UTC))
    except RetrievalError as error:
        report = error_report(error.code, str(error))
        exit_code = 1
    except requests.exceptions.JSONDecodeError:
        report = error_report("invalid_response", "ActivityWatch returned invalid JSON")
        exit_code = 1
    except ValueError as error:
        report = error_report("invalid_input", str(error))
        exit_code = 2
    if args.json:
        print(render_json(report))
    else:
        print(render_text(report), file=sys.stderr if exit_code else sys.stdout)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
