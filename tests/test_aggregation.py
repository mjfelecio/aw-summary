import unittest
from collections import Counter
from datetime import UTC, date, datetime

from aw_summary.activitywatch import Bucket, device_groups
from aw_summary.aggregate import (
    COVERAGE_DISPLAY_LIMIT,
    coverage_sample,
    event_times,
    health_state,
    summary,
)
from aw_summary.config import boundaries, timezone
from aw_summary.intervals import SECOND, instant, overlap, partition, subtract, tick, union
from aw_summary.privacy import Disclosure

ORIGIN = datetime(2025, 3, 1, tzinfo=UTC)
ZERO = tick(ORIGIN)
WINDOW = Bucket("window-fixture", "window", "device-fixture", None)
AFK = Bucket("afk-fixture", "afk", "device-fixture", None)
BROWSER = Bucket("browser-fixture", "browser", "device-fixture", "firefox")
BUCKETS = [WINDOW, AFK, BROWSER]


def event(start, duration, **data):
    return {
        "timestamp": instant(ZERO + round(start * SECOND)).isoformat(),
        "duration": duration,
        "data": data,
    }


def summarize(events, buckets=BUCKETS, end=60, now=600, disclosure=None, **options):
    return summary(
        buckets,
        events,
        (ZERO, ZERO + end * SECOND),
        UTC,
        ZERO + now * SECOND,
        disclosure or Disclosure(),
        **options,
    )


class DateTests(unittest.TestCase):
    def test_civil_day_and_cutoff(self):
        zone = timezone("Asia/Tokyo")
        (start, end), observed = boundaries(date(2025, 3, 1), date(2025, 3, 1), zone, ORIGIN)
        self.assertEqual(start, ZERO - 9 * 3600 * SECOND)
        self.assertEqual(end - start, 86400 * SECOND)
        self.assertEqual(observed, ZERO)

    def test_dst_short_and_long_days(self):
        zone = timezone("America/New_York")
        for day, expected in [(date(2025, 3, 9), 23), (date(2025, 11, 2), 25)]:
            with self.subTest(day=day):
                (start, end), observed = boundaries(
                    day, day, zone, datetime(2026, 1, 1, tzinfo=UTC)
                )
                self.assertEqual(end - start, expected * 3600 * SECOND)
                self.assertEqual(observed, end)

    def test_range_validation_and_inclusive_end(self):
        (start, end), _ = boundaries(date(2025, 2, 28), date(2025, 3, 1), UTC, ORIGIN)
        self.assertEqual(end - start, 2 * 86400 * SECOND)
        for first, last in [
            (date(2025, 3, 2), date(2025, 3, 1)),
            (date(2025, 3, 1), date(2025, 4, 1)),
            (date.max, date.max),
        ]:
            with self.subTest(first=first, last=last), self.assertRaises(ValueError):
                boundaries(first, last, UTC, ORIGIN)

    def test_midnight_clip_both_sides(self):
        window = {"timestamp": "2025-02-28T23:59:55Z", "duration": 100, "data": {"app": "code"}}
        result = summarize(
            {WINDOW.id: [window], AFK.id: [event(0, 100, status="not-afk")]},
            end=10,
        )
        self.assertEqual(result["applications"], {"Visual Studio Code": 10})
        self.assertEqual(result["first_observed"], "2025-03-01T00:00:00+00:00")
        self.assertEqual(result["last_observed"], "2025-03-01T00:00:10+00:00")


class IntervalTests(unittest.TestCase):
    def test_union_overlap_difference_and_labels(self):
        self.assertEqual(union([(7, 9), (0, 3), (2, 5), (5, 7)]), [(0, 9)])
        self.assertEqual(
            list(overlap([(1, 4), (4, 6)], [(3, 5)])), [((3, 4), 0, 0), ((4, 5), 1, 0)]
        )
        self.assertEqual(subtract([(0, 5), (6, 10)], [(1, 8), (9, 10)]), [(0, 1), (8, 9)])
        self.assertEqual(
            partition([((0, 4), "a"), ((1, 3), "a"), ((2, 6), "b")]),
            [((0, 2), {"a"}), ((2, 4), {"a", "b"}), ((4, 6), {"b"})],
        )


class AggregationTests(unittest.TestCase):
    def test_afk_filter_and_gaps_between_identical_titles(self):
        result = summarize(
            {
                WINDOW.id: [
                    event(0, 10, app="code", title="Same"),
                    event(15, 10, app="code", title="Same"),
                ],
                AFK.id: [event(0, 20, status="not-afk"), event(20, 20, status="afk")],
            }
        )
        self.assertEqual(result["durations"]["confirmed_active_foreground_seconds"], 15)
        self.assertEqual(result["durations"]["observed_afk_seconds"], 20)
        self.assertEqual(result["durations"]["foreground_unknown_afk_seconds"], 0)
        self.assertEqual(result["blocks"][0]["active_seconds"], 15)
        self.assertEqual(result["blocks"][0]["active_interval_count"], 2)
        self.assertEqual(result["coverage"]["window"]["gaps"][0]["seconds"], 5)
        self.assertFalse(result["coverage_complete"])

    def test_coverage_sample_retains_unmodified_longest_intervals(self):
        spans = [(ZERO + i * SECOND, ZERO + i * SECOND + i) for i in range(1, 24)]
        shown = coverage_sample(spans, UTC, False)
        self.assertEqual(shown, coverage_sample(spans[-COVERAGE_DISPLAY_LIMIT:], UTC, True))
        self.assertEqual(len(coverage_sample(spans, UTC, True)), len(spans))

    def test_gap_bands_and_longest_use_all_spans(self):
        gap_lengths = [4_999_999] * 13 + [5 * SECOND, 59_999_999, 60 * SECOND, 60 * SECOND]
        windows = [event(0, 1, app="code")]
        cursor = SECOND
        for gap in gap_lengths:
            cursor += gap
            windows.append(event(cursor / SECOND, 1, app="code"))
            cursor += SECOND
        scope = cursor / SECOND
        records = {WINDOW.id: windows, AFK.id: [event(0, scope, status="not-afk")]}
        device = summarize(records, end=scope)
        coverage = device["coverage"]["window"]
        self.assertEqual(len(coverage["gaps"]), COVERAGE_DISPLAY_LIMIT)
        self.assertEqual(
            coverage["gap_bands"],
            {
                "under_5_seconds": {"count": 13, "seconds": 64.999987},
                "5_to_under_60_seconds": {"count": 2, "seconds": 64.999999},
                "60_seconds_or_more": {"count": 2, "seconds": 120},
            },
        )
        self.assertEqual(
            sum(band["count"] for band in coverage["gap_bands"].values()), coverage["gap_count"]
        )
        self.assertAlmostEqual(
            sum(band["seconds"] for band in coverage["gap_bands"].values()),
            coverage["gap_seconds"],
            places=6,
        )
        start = cursor - 122 * SECOND
        self.assertEqual(
            coverage["longest_gap"],
            {
                "start": instant(ZERO + start).isoformat(),
                "end": instant(ZERO + start + 60 * SECOND).isoformat(),
                "seconds": 60,
            },
        )
        detailed = summarize(records, end=scope, details=True)["coverage"]["window"]
        self.assertEqual(detailed["longest_gap"], coverage["longest_gap"])
        self.assertEqual(detailed["gap_bands"], coverage["gap_bands"])
        self.assertEqual(len(detailed["gaps"]), 17)
        self.assertIsNone(device["coverage"]["afk"]["longest_gap"])
        self.assertIsNone(device["coverage"]["browser"]["longest_gap"])

    def test_overlaps_and_conflicts(self):
        result = summarize(
            {
                WINDOW.id: [
                    event(0, 30, app="code"),
                    event(3, 10, app="code"),
                    event(10, 10, app="discord"),
                ],
                AFK.id: [event(0, 40, status="not-afk"), event(5, 3, status="afk")],
            }
        )
        self.assertEqual(result["durations"]["confirmed_active_foreground_seconds"], 27)
        self.assertEqual(result["durations"]["observed_afk_seconds"], 0)
        self.assertEqual(result["durations"]["foreground_unknown_afk_seconds"], 3)
        self.assertEqual(
            result["applications"], {"Ambiguous application": 10, "Visual Studio Code": 17}
        )
        codes = {warning["code"] for warning in result["warnings"]}
        self.assertTrue({"conflicting_afk", "conflicting_windows"} <= codes)

    def test_browser_requires_active_compatible_foreground(self):
        edge_tab = Bucket("edge-fixture", "browser", "device-fixture", "edge")
        result = summarize(
            {
                WINDOW.id: [
                    event(0, 10, app="firefox"),
                    event(10, 10, app="code"),
                    event(20, 10, app="msedge"),
                ],
                AFK.id: [event(0, 25, status="not-afk"), event(25, 5, status="afk")],
                BROWSER.id: [event(0, 30, url="https://example.org/page")],
                edge_tab.id: [
                    event(10, 20, url="https://sample.example.net/path"),
                    event(22, 2, url="https://example.org/other"),
                ],
            },
            [*BUCKETS, edge_tab],
            disclosure=Disclosure(blocked_domains=()),
        )
        self.assertEqual(result["durations"]["confirmed_active_foreground_seconds"], 25)
        self.assertEqual(result["durations"]["reconciled_browser_seconds"], 15)
        self.assertEqual(
            result["websites"], {"example.org": 10, "Ambiguous website": 2, "example.net": 3}
        )

    def test_website_blocks_reconcile_across_midnight_and_half_hour_boundaries(self):
        records = {
            WINDOW.id: [
                event(86390, 20, app="firefox"),
                event(89990, 20, app="firefox"),
                event(91800, 10, app="code"),
            ],
            AFK.id: [
                event(86390, 18, status="not-afk"),
                event(86408, 2, status="afk"),
                event(89990, 1820, status="not-afk"),
            ],
            BROWSER.id: [
                event(86390, 25, url="https://example.org/page"),
                event(86400, 3, url="https://sample.example.net/overlap"),
                event(89995, 10, url="https://restricted.example.com/path"),
                event(91800, 10, url="https://example.org/background"),
            ],
        }
        result = summarize(
            records,
            end=91810,
            now=92000,
            disclosure=Disclosure(blocked_domains=("restricted.example.com",)),
            block_websites=True,
        )
        combined = Counter()
        for block in result["blocks"]:
            combined.update(block["websites"] or {})
            self.assertLessEqual(sum((block["websites"] or {}).values()), block["active_seconds"])
        self.assertEqual(dict(combined), result["websites"])
        self.assertEqual(sum(combined.values()), result["durations"]["reconciled_browser_seconds"])
        self.assertEqual(
            [block["websites"] for block in result["blocks"]],
            [
                {"example.org": 10},
                {"Ambiguous website": 3, "example.org": 5},
                {"Other website": 5},
                {"Other website": 5},
                {},
            ],
        )
        self.assertEqual(
            [block["browser_gap_seconds"] for block in result["blocks"]], [0, 0, 5, 5, 0]
        )
        self.assertEqual(result["blocks"][1]["slot_start"], "2025-03-02T00:00:00+00:00")
        self.assertEqual(result["blocks"][2]["slot_end"], "2025-03-02T01:00:00+00:00")
        self.assertEqual(
            sum(block["browser_gap_seconds"] for block in result["blocks"]),
            result["coverage"]["browser"]["gap_seconds"],
        )

    def test_denylist_keeps_blocked_browser_and_application_durations(self):
        raw = {
            WINDOW.id: [
                event(0, 10, app="firefox"),
                event(10, 10, app="firefox-bin"),
                event(20, 10, app="tool-example"),
                event(30, 10, app="another-tool"),
            ],
            AFK.id: [event(0, 40, status="not-afk")],
            BROWSER.id: [
                event(0, 8, url="https://deep.blocked.example.org/path"),
                event(8, 12, url="https://unblocked.example.org/path"),
            ],
        }
        open_policy = Disclosure(blocked_domains=(), blocked_applications=frozenset())
        filtered = Disclosure(("blocked.example.org",), frozenset({"firefox", "tool-example"}))
        full = summarize(raw, disclosure=open_policy, block_websites=True)
        result = summarize(raw, disclosure=filtered, block_websites=True)
        self.assertEqual(full["durations"], result["durations"])
        self.assertEqual(result["durations"]["reconciled_browser_seconds"], 20)
        self.assertEqual(result["applications"], {"Other application": 30, "another-tool": 10})
        self.assertEqual(
            full["applications"], {"Firefox": 20, "tool-example": 10, "another-tool": 10}
        )
        self.assertEqual(result["websites"], {"Other website": 8, "example.org": 12})
        self.assertEqual(result["blocks"][0]["applications"], result["applications"])
        self.assertEqual(result["blocks"][0]["websites"], result["websites"])

    def test_missing_or_stale_afk(self):
        result = summarize({WINDOW.id: [event(0, 10, app="code")]}, [WINDOW])
        self.assertIsNone(result["durations"]["confirmed_active_foreground_seconds"])
        self.assertEqual(result["durations"]["foreground_unknown_afk_seconds"], 10)
        self.assertEqual(result["coverage"]["afk"]["state"], "missing")
        stale = summarize(
            {WINDOW.id: [event(55, 200, app="code")], AFK.id: [event(0, 10, status="not-afk")]},
            end=250,
            now=250,
        )
        self.assertTrue(
            any(
                item["code"] == "watcher_stale" and item["watcher"] == "afk"
                for item in stale["warnings"]
            )
        )

    def test_missing_browser_and_empty_data(self):
        result = summarize(
            {WINDOW.id: [event(0, 20, app="firefox")], AFK.id: [event(0, 20, status="not-afk")]},
            [WINDOW, AFK],
            block_websites=True,
        )
        self.assertEqual(result["durations"]["confirmed_browser_foreground_seconds"], 20)
        self.assertIsNone(result["websites"])
        self.assertIsNone(result["blocks"][0]["websites"])
        self.assertEqual(result["blocks"][0]["browser_gap_seconds"], 20)
        self.assertEqual(result["coverage"]["browser"]["gaps"][0]["seconds"], 20)
        self.assertEqual(
            result["coverage"]["browser"]["longest_gap"], result["coverage"]["browser"]["gaps"][0]
        )
        empty = summarize({})
        self.assertEqual(empty["coverage"]["window"]["state"], "no_records")
        self.assertTrue(all(value is None for value in empty["durations"].values()))
        self.assertIsNone(empty["first_observed"])
        self.assertFalse(empty["coverage_complete"])

    def test_zero_with_known_afk(self):
        result = summarize(
            {WINDOW.id: [event(0, 20, app="code")], AFK.id: [event(0, 20, status="afk")]}
        )
        self.assertEqual(result["durations"]["confirmed_active_foreground_seconds"], 0)
        self.assertEqual(result["applications"], {})

    def test_device_separation_and_missing_hostname(self):
        another = Bucket("browser-elsewhere", "browser", "other-fixture", "firefox")
        unknown = Bucket("window-unknown", "window", None, None)
        groups = device_groups([WINDOW, AFK, another, unknown])
        self.assertEqual(groups, [[WINDOW, AFK], [another], [unknown]])
        raw = {
            WINDOW.id: [event(0, 20, app="firefox")],
            AFK.id: [event(0, 20, status="not-afk")],
            another.id: [event(0, 20, url="https://example.org")],
        }
        primary = summarize(raw, groups[0], block_websites=True)
        self.assertIsNone(primary["websites"])
        self.assertIsNone(primary["blocks"][0]["websites"])
        self.assertIsNone(summarize(raw, groups[1])["applications"])

    def test_invalid_event_data(self):
        for value in [
            None,
            [],
            {},
            {"timestamp": "tomorrow", "duration": 5},
            event(0, -5),
            event(0, float("nan")),
            event(0, True),
            event(0, 10**1000),
            {"timestamp": "2025-03-01T00:00:00", "duration": 5},
        ]:
            with self.subTest(value=type(value)):
                self.assertIsNone(event_times(value))
        result = summarize(
            {
                WINDOW.id: [event(0, 10, app="code"), event(10, 5, app=[]), None],
                AFK.id: [event(0, 20, status="unexpected")],
            },
        )
        warnings = {
            w["watcher"]: w["count"] for w in result["warnings"] if w["code"] == "invalid_events"
        }
        self.assertEqual(warnings, {"window": 2, "afk": 1})

    def test_health_stale_missing_and_invalid(self):
        result = health_state(
            [WINDOW, AFK], {WINDOW.id: ZERO - 181 * SECOND, AFK.id: "invalid"}, ORIGIN, UTC
        )
        self.assertEqual(
            [result["watchers"][watcher]["state"] for watcher in ("window", "afk", "browser")],
            ["stale", "invalid_records", "missing"],
        )
