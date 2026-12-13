"""Explicit per-user settings and civil-date boundaries."""

import os
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .intervals import Span, tick
from .privacy import domain

MAX_DAYS = 31


@dataclass(frozen=True)
class Config:
    timezone: str = "UTC"
    approved_domains: tuple[str, ...] = ()


def load(path: Path | None) -> Config:
    selected = path or (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        / "aw-summary"
        / "config.toml"
    )
    try:
        with selected.open("rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError:
        if path is None:
            return Config()
        raise ValueError("The requested configuration file does not exist") from None
    except (OSError, ValueError):
        raise ValueError("Could not read the configuration as TOML") from None
    if data.keys() - {"timezone", "approved_domains"}:
        raise ValueError("Unknown configuration key")
    timezone = data.get("timezone", "UTC")
    names = data.get("approved_domains", [])
    if not isinstance(timezone, str) or not isinstance(names, list):
        raise ValueError("Expected timezone text and an array of approved domains")
    if any(not isinstance(name, str) for name in names):
        raise ValueError("Approved domains must be strings")
    try:
        domains = {domain(name) for name in names}
    except ValueError:
        raise ValueError("Approved domains must be DNS names without paths or schemes") from None
    return Config(timezone, tuple(sorted(domains, key=lambda name: (-len(name), name))))


def timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError("Unknown IANA timezone") from None


def boundaries(first: date, last: date, zone: ZoneInfo, now: datetime) -> tuple[Span, int]:
    days = (last - first).days + 1
    if not 1 <= days <= MAX_DAYS:
        raise ValueError(f"Select an inclusive range of 1 to {MAX_DAYS} calendar days")
    try:
        start = tick(datetime.combine(first, time.min, tzinfo=zone))
        end = tick(datetime.combine(last + timedelta(days=1), time.min, tzinfo=zone))
    except OverflowError:
        raise ValueError("Date is outside the supported calendar range") from None
    if start >= end:
        raise ValueError("The requested date was skipped in this timezone")
    return (start, end), min(end, max(start, tick(now)))
