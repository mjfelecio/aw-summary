"""Reconcile window, AFK and tab evidence on a single device."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, tzinfo

from .intervals import SECOND, Span, instant, overlap, partition, seconds, subtract, tick, union
from .privacy import CONFLICT_APP, CONFLICT_SITE, OTHER_APP, OTHER_SITE, Disclosure

STALE_AFTER = 180 * SECOND
BLOCK_LENGTH = 30 * 60 * SECOND
COVERAGE_DISPLAY_LIMIT = 12
GAP_BANDS = ("under_5_seconds", "5_to_under_60_seconds", "60_seconds_or_more")
WATCHERS = ("window", "afk", "browser")
AFFECTS = {
    "window": ["coverage", "activity", "applications", "browser", "blocks"],
    "afk": ["coverage", "activity", "afk", "applications", "browser", "blocks"],
    "browser": ["browser", "uncategorized_web"],
}


@dataclass
class Event:
    span: Span
    value: str
    family: str | None = None


def event_times(raw: object) -> Span | None:
    if not isinstance(raw, dict):
        return None
    stamp, duration = raw.get("timestamp"), raw.get("duration")
    if not isinstance(stamp, str) or type(duration) not in (int, float) or duration < 0:
        return None
    try:
        start = tick(datetime.fromisoformat(stamp))
        end = start + round(duration * SECOND)
        instant(end)
    except (ValueError, OverflowError):
        return None
    return start, end


def collect_events(buckets, records, bounds, disclosure: Disclosure):
    events: dict[str, list[Event]] = defaultdict(list)
    invalid: Counter[str] = Counter()
    for bucket in buckets:
        kind = bucket.watcher
        for raw in records.get(bucket.id, []):
            span = event_times(raw)
            if span is None or not isinstance(raw.get("data"), dict):
                invalid[kind] += 1
                continue
            start, end = max(span[0], bounds[0]), min(span[1], bounds[1])
            if start >= end:
                continue
            field = {"window": "app", "afk": "status", "browser": "url"}[kind]
            value = raw["data"].get(field)
            if not isinstance(value, str) or not value.strip():
                invalid[kind] += 1
                continue
            family = None
            if kind == "afk" and value not in {"afk", "not-afk"}:
                invalid[kind] += 1
                continue
            if kind == "window":
                value, family = disclosure.application(value, bucket.device)
            if kind == "browser":
                value, family = disclosure.site(value), bucket.family
            events[kind].append(Event((start, end), value, family))
    return events, invalid


def stamp(value: int | None, zone: tzinfo) -> str | None:
    return instant(value).astimezone(zone).isoformat() if value is not None else None


def span_json(span: Span, zone: tzinfo) -> dict:
    return {"start": stamp(span[0], zone), "end": stamp(span[1], zone), "seconds": seconds([span])}


def span_list(spans: Iterable[Span], zone: tzinfo) -> list[dict]:
    return [span_json(span, zone) for span in spans]


def coverage_sample(spans: list[Span], zone: tzinfo, details: bool) -> list[dict]:
    if not details and len(spans) > COVERAGE_DISPLAY_LIMIT:
        longest = sorted(spans, key=lambda span: (span[0] - span[1], span[0]))
        spans = sorted(longest[:COVERAGE_DISPLAY_LIMIT])
    return span_list(spans, zone)


def gap_bands(gaps: list[Span]) -> dict:
    counts: Counter[str] = Counter()
    durations: Counter[str] = Counter()
    for start, end in gaps:
        duration = end - start
        if duration < 5 * SECOND:
            band = GAP_BANDS[0]
        elif duration < 60 * SECOND:
            band = GAP_BANDS[1]
        else:
            band = GAP_BANDS[2]
        counts[band] += 1
        durations[band] += duration
    return {
        band: {"count": counts[band], "seconds": durations[band] / SECOND} for band in GAP_BANDS
    }


def totals(counts: Counter[str]) -> dict[str, float]:
    return {name: duration / SECOND for name, duration in sorted(counts.items())}


def slot_pieces(span: Span) -> Iterator[tuple[int, Span]]:
    low, high = span
    while low < high:
        slot = (low // BLOCK_LENGTH) * BLOCK_LENGTH
        end = min(high, slot + BLOCK_LENGTH)
        yield slot, (low, end)
        low = end


def blocks(
    active: list[Event],
    zone: tzinfo,
    *,
    browser: list[Event] | None = None,
    browser_gaps: Iterable[Span] = (),
) -> list[dict]:
    spans: dict[int, list[Span]] = defaultdict(list)
    applications: dict[int, Counter[str]] = defaultdict(Counter)
    for event in active:
        for slot, (start, end) in slot_pieces(event.span):
            spans[slot].append((start, end))
            applications[slot][event.value] += end - start
    result = {
        slot: {
            "slot_start": stamp(slot, zone),
            "slot_end": stamp(slot + BLOCK_LENGTH, zone),
            "active_seconds": seconds(pieces),
            "active_interval_count": len(union(pieces)),
            "applications": totals(applications[slot]),
        }
        for slot, pieces in sorted(spans.items())
    }
    if browser is not None:
        websites: dict[int, Counter[str]] = defaultdict(Counter)
        gaps: Counter[int] = Counter()
        for event in browser:
            for slot, (start, end) in slot_pieces(event.span):
                websites[slot][event.value] += end - start
        for gap in browser_gaps:
            for slot, (start, end) in slot_pieces(gap):
                gaps[slot] += end - start
        for slot, block in result.items():
            counts = websites.get(slot)
            block["websites"] = None if not counts and gaps[slot] else totals(counts or Counter())
            block["browser_gap_seconds"] = gaps[slot] / SECOND
    return list(result.values())


def window_activity(windows: list[Event], afk: list[Event]):
    states = partition((event.span, event.value) for event in afk)
    away = [span for span, labels in states if labels == {"afk"}]
    present = [span for span, labels in states if labels == {"not-afk"}]
    conflicting = [span for span, labels in states if len(labels) > 1]
    foreground = partition((event.span, (event.value, event.family)) for event in windows)
    window_spans = [span for span, _ in foreground]
    active = []
    ambiguous = sum(len(labels) > 1 for _, labels in foreground)
    for span, index, _ in overlap(window_spans, present):
        labels = foreground[index][1]
        label, family = next(iter(labels)) if len(labels) == 1 else (CONFLICT_APP, None)
        active.append(Event(span, label, family))

    # AFK conflicts are unknown, even if one of the records reports non-AFK.
    known_afk = union(away + present)
    unknown = subtract(window_spans, known_afk)
    covered = next(overlap(window_spans, known_afk), None) is not None
    return active, away, unknown, known_afk, covered, conflicting, ambiguous


def browser_activity(active: list[Event], tabs: list[Event]):
    eligible = [event.span for event in active if event.family is not None]
    browser = []
    windows: dict[str, list[Span]] = defaultdict(list)
    for event in active:
        if event.family is not None:
            windows[event.family].append(event.span)
    by_family: dict[str, list[Event]] = defaultdict(list)
    for tab in tabs:
        if tab.family is not None:
            by_family[tab.family].append(tab)

    conflicting = 0
    for family, spans in windows.items():
        segments = partition((tab.span, tab.value) for tab in by_family[family])
        for span, _, index in overlap(spans, [span for span, _ in segments]):
            labels = segments[index][1]
            conflicting += len(labels) > 1
            browser.append(Event(span, next(iter(labels)) if len(labels) == 1 else CONFLICT_SITE))
    missing = subtract(union(eligible), union(event.span for event in browser))
    return browser, missing, conflicting, eligible


def labeled_seconds(events: Iterable[Event]) -> dict[str, float]:
    counts: Counter[str] = Counter()
    for event in events:
        counts[event.value] += event.span[1] - event.span[0]
    return totals(counts)


def warning(code, watcher=None, **details):
    affects = details.pop("affects", AFFECTS.get(watcher, []))
    return {
        "code": code,
        **({"watcher": watcher} if watcher else {}),
        "affects": affects,
        **details,
    }


def summary(
    buckets,
    records,
    bounds: Span,
    zone: tzinfo,
    now: int,
    disclosure: Disclosure,
    *,
    details: bool = False,
    block_websites: bool = False,
):
    events, invalid = collect_events(buckets, records, bounds, disclosure)
    active, away, unknown, known_afk, covered, afk_conflicts, ambiguous = window_activity(
        events["window"], events["afk"]
    )
    browser, browser_gaps, browser_conflicts, eligible = browser_activity(active, events["browser"])
    warnings = []
    if buckets[0].device is None:
        warnings.append(warning("unattributed_device", affects=["activity", "browser"]))
    if any(bucket.watcher == "browser" and bucket.family is None for bucket in buckets):
        warnings.append(warning("unknown_browser_family", "browser"))

    scope = [bounds] if bounds[0] < bounds[1] else []
    coverage = {}
    for kind in WATCHERS:
        watcher_count = sum(bucket.watcher == kind for bucket in buckets)
        observed = union(event.span for event in events[kind])
        expected = union(eligible) if kind == "browser" else scope
        usable = known_afk if kind == "afk" else observed
        gaps = browser_gaps if kind == "browser" else subtract(expected, usable)
        if not watcher_count:
            state = "missing"
            warnings.append(warning("watcher_missing", kind))
        elif not scope:
            state = "outside_observation"
        elif not observed:
            state = "no_records"
            if kind != "browser" or eligible:
                warnings.append(warning("no_usable_records", kind))
        else:
            state = "observed"
        if invalid[kind]:
            warnings.append(warning("invalid_events", kind, count=invalid[kind]))
        if gaps:
            warnings.append(warning("coverage_gaps", kind))
        if kind in {"window", "afk"} and scope and bounds[1] == now and observed:
            if now - observed[-1][1] > STALE_AFTER:
                warnings.append(warning("watcher_stale", kind))
        longest_gap = max(gaps, key=lambda gap: (gap[1] - gap[0], -gap[0]), default=None)
        coverage[kind] = {
            "state": state,
            "buckets": watcher_count,
            "observed_seconds": seconds(observed),
            "gap_seconds": seconds(gaps),
            "observed_interval_count": len(observed),
            "gap_count": len(gaps),
            "gap_bands": gap_bands(gaps),
            "longest_gap": span_json(longest_gap, zone) if longest_gap is not None else None,
            "observed": coverage_sample(observed, zone, details),
            "gaps": coverage_sample(gaps, zone, details),
        }
    if afk_conflicts:
        warnings.append(warning("conflicting_afk", "afk", seconds=seconds(afk_conflicts)))
    if ambiguous:
        warnings.append(warning("conflicting_windows", "window", spans=ambiguous))
    if browser_conflicts:
        warnings.append(warning("conflicting_tabs", "browser", spans=browser_conflicts))

    observed = union(event.span for records in events.values() for event in records)
    app_usage = labeled_seconds(active) if covered else None
    # Zero is meaningful if the confirmed window evidence has no eligible browser time.
    has_web_evidence = bool(browser) or (covered and not eligible)
    web_usage = labeled_seconds(browser) if has_web_evidence else None
    return {
        "watcher_types": sorted({bucket.watcher for bucket in buckets}),
        "first_observed": stamp(observed[0][0] if observed else None, zone),
        "last_observed": stamp(observed[-1][1] if observed else None, zone),
        "coverage": coverage,
        "coverage_complete": bool(scope) and not any(coverage[kind]["gaps"] for kind in WATCHERS),
        "durations": {
            "confirmed_active_foreground_seconds": seconds(item.span for item in active)
            if covered
            else None,
            "observed_afk_seconds": seconds(away) if known_afk else None,
            "foreground_unknown_afk_seconds": seconds(unknown) if events["window"] else None,
            "confirmed_browser_foreground_seconds": seconds(eligible) if covered else None,
            "reconciled_browser_seconds": seconds(item.span for item in browser)
            if has_web_evidence
            else None,
        },
        "applications": app_usage,
        "websites": web_usage,
        "blocks": blocks(
            active, zone, browser=browser if block_websites else None, browser_gaps=browser_gaps
        ),
        "uncategorized": {
            "application_seconds": app_usage.get(OTHER_APP, 0) if app_usage is not None else None,
            "website_seconds": web_usage.get(OTHER_SITE, 0) if web_usage is not None else None,
        },
        "warnings": warnings,
    }


def health_state(buckets, last_by_id, now: datetime, zone: tzinfo):
    watchers = {}
    warnings = []
    for kind in WATCHERS:
        selected = [bucket for bucket in buckets if bucket.watcher == kind]
        timestamps = [last_by_id.get(bucket.id) for bucket in selected]
        ends = [end for end in timestamps if type(end) is int]
        freshest = max(ends, default=None)
        if not selected:
            state = "missing"
            warnings.append(warning("watcher_missing", kind))
        elif all(end == "invalid" for end in timestamps):
            state = "invalid_records"
        elif freshest is None:
            state = "no_records"
            warnings.append(warning("no_usable_records", kind))
        elif freshest < tick(now) - STALE_AFTER:
            state = "stale_or_idle" if kind == "browser" else "stale"
            warnings.append(warning("watcher_" + state, kind))
        else:
            state = "recent"
        if "invalid" in timestamps:
            warnings.append(warning("invalid_events", kind, count=timestamps.count("invalid")))
        if any(type(end) is int and end < tick(now) - STALE_AFTER for end in timestamps):
            if state == "recent":
                warnings.append(warning("some_buckets_stale_or_idle", kind))
        watchers[kind] = {
            "buckets": len(selected),
            "state": state,
            "last_observed": stamp(freshest, zone),
        }
    if buckets[0].device is None:
        warnings.append(warning("unattributed_device", affects=["activity", "browser"]))
    if any(bucket.watcher == "browser" and bucket.family is None for bucket in buckets):
        warnings.append(warning("unknown_browser_family", "browser"))
    return {"watchers": watchers, "warnings": warnings}
