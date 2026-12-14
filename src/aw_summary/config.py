"""Explicit per-user settings and civil-date boundaries."""

import os
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .intervals import Span, tick
from .privacy import OTHER_APP, Disclosure, application_name, domain

MAX_DAYS = 31


@dataclass(frozen=True)
class Config:
    timezone: str = "UTC"
    disclosure: Disclosure = Disclosure()
    legacy_approval: bool = False


def strings(data: dict, key: str) -> list[str] | None:
    if key not in data:
        return None
    values = data[key]
    if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
        raise ValueError(f"{key} must be an array of strings")
    return values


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
    if data.keys() - {"timezone", "approved_domains", "blocked_domains", "blocked_applications"}:
        raise ValueError("Unknown configuration key")
    timezone = data.get("timezone", "UTC")
    if not isinstance(timezone, str):
        raise ValueError("Expected timezone text")
    legacy = strings(data, "approved_domains") is not None
    hosts = strings(data, "blocked_domains")
    if legacy and hosts is not None:
        raise ValueError("Remove approved_domains before configuring blocked_domains")
    try:
        domains = tuple(sorted({domain(name) for name in hosts})) if hosts is not None else None
    except ValueError:
        raise ValueError("Blocked domains must be DNS names without paths or schemes") from None
    applications = strings(data, "blocked_applications")
    blocked_apps = None
    if applications is not None:
        labels = {application_name(app)[0] for app in applications}
        if OTHER_APP in labels:
            raise ValueError(
                "Blocked applications must be application names or executable identifiers"
            )
        blocked_apps = frozenset(label.lower() for label in labels)
    return Config(timezone, Disclosure(domains, blocked_apps), legacy)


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
