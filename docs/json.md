# JSON contract for schema 1.1

Pass `--json` for one object on standard output. JSON keys are sorted for predictable parsing. Field order does not carry meaning. Full precision is preserved to the nearest microsecond, and durations are seconds. Parse timestamps as ISO 8601 with explicit offsets. Schema 1.1 adds fields to schema 1.0. Ignore unrecognized fields and warning codes. An absent optional field means that the report did not include the feature. An explicit `null` has the unavailable or inapplicable meaning defined for that field. A numeric zero represents zero in the usable observations over the relevant scope and can coexist with warnings about incomplete coverage.

| Exit status | JSON status | Meaning |
| --- | --- | --- |
| 0 | `ok` | The API operation succeeded. Consult coverage and warnings before interpreting counts. |
| 1 | `error` | The API could not be reached, timed out, returned an error or returned an unexpected payload. |
| 2 | `error` | Runtime input or configuration error. Command syntax errors are reported by the argument parser on standard error. |

An error object contains `schema_version`, `status` and `error` with `code` and a human-readable `message`. Codes include `server_unavailable`, `server_timeout`, `request_failed`, `api_error`, `invalid_response`, `invalid_bucket_metadata` and `invalid_input`. Transport error messages omit server response bodies. A failed report request returns an error without a partial report.

## Report envelope

| Field | Meaning |
| --- | --- |
| `schema_version` | `"1.1"`. Consumers reading schemas 1.0 and 1.1 should tolerate absent additions from 1.1. |
| `status`, `kind` | `"ok"` and either `"activity"` or `"health"`. |
| `timezone`, `retrieved_at` | IANA timezone name and retrieval start timestamp in that zone. |
| `source` | `name` is `ActivityWatch`. `method` is `aw-client/query_bucket` for reports or `aw-client/health` for probes. `server_version` can be null. |
| `devices` | Per-device reports with anonymous `id` values. These aliases can move if the discovery roster changes. |
| `warnings` | Report-wide diagnostics. Devices also have their own `warnings`. |

An activity report adds `interval` with the inclusive `first_date` and `last_date`, exclusive-end timestamps `start` and `end`, and the retrieval cutoff `observed_through`. A wholly future request has a null cutoff. `elapsed_seconds` is elapsed time within the requested interval. `has_unelapsed_time` indicates that the requested end is in the future. `coverage_interval_limit` is the number of spans shown per coverage list, or null for all spans with `--details`.

## Activity device

| Field | Meaning |
| --- | --- |
| `watcher_types` | Supported watcher roles discovered for the device. |
| `first_observed`, `last_observed` | Earliest start and latest end across usable, clipped watcher records, including AFK or background browser observations. Null when no usable interval was observed. |
| `coverage` | An object keyed by `window`, `afk`, and `browser`. |
| `coverage_complete` | True when the elapsed interval has usable window and unambiguous AFK observations throughout and all eligible browsing is covered. For a current day also consult `has_unelapsed_time`. Full watcher coverage still describes computer observations only. |
| `durations` | Seconds or null, using the rules below. |
| `applications` | Map from privacy-filtered application names to confirmed foreground seconds, or null. |
| `websites` | Map from disclosed registrable domains or generic groups to reconciled browser seconds, or null. |
| `blocks` | Chronological half-hour bins with `slot_start`, `slot_end`, `active_seconds`, `active_interval_count`, and an `applications` map. Each bin aggregates its observed fragments. The count preserves the distinction between contiguous and separated active runs, and the timestamps denote bin boundaries. |
| `uncategorized` | `application_seconds` and `website_seconds` currently mean time in `Other application` and `Other website`. Conflicting labels have distinct buckets. No behavioral categories are inferred or read from dashboard settings. |

### Optional block website detail

Pass `--block-websites` with `--json` and a date or range command, including `--today` or `--yesterday`. Without the flag, both of these fields are absent from every block.

| Block field | Meaning |
| --- | --- |
| `websites` | Disclosed registrable domains or generic groups mapped to reconciled seconds within the block. With eligible foreground browser time and no compatible tab evidence, the field is `null`. With no eligible time in a recognized foreground browser, it is `{}`. A populated map can represent partial coverage. |
| `browser_gap_seconds` | Confirmed foreground time in recognized browsers within the block that lacks compatible tab evidence. Zero means none of the recognized foreground browser time in the block lacks tab evidence. |

Each block uses the same device and browser-family match, AFK filter and privacy labels as the device website totals. Across all blocks, the website durations sum to the device website totals, and the browser gap seconds sum to `coverage.browser.gap_seconds`. Use `--details` separately to include all coverage spans.

Setting `blocked_domains` or `blocked_applications` enables denylist disclosure for that label type. Excluded durations stay under generic labels, so covered time remains represented. Application display filtering preserves the browser family used in reconciliation. Reports with the retired `approved_domains` configuration carry a `legacy_approved_domains_ignored` warning and group all websites.

### Watcher coverage

Coverage records have a `state` of `missing`, `outside_observation`, `no_records`, or `observed`. They also hold a `buckets` count and two lists, `observed` and `gaps`. Each item has `start`, `end`, and `seconds`. The associated `observed_interval_count`, `gap_count`, `observed_seconds`, and `gap_seconds` always use the full evidence. By default, long lists show the 12 longest spans in chronological order, favoring earlier spans for ties. Use `--details --json` to retrieve every exact span. Browser observations show the raw tab watcher's time coverage, and browser gaps measure missing compatible evidence within confirmed browser foreground time. AFK conflicts count as gaps in usable AFK coverage even when both states were observed.

`gap_bands` gives a `count` and total `seconds` for each of `under_5_seconds`, `5_to_under_60_seconds`, and `60_seconds_or_more`. These bands describe duration without attributing the cause of a gap. `longest_gap` has the same shape as a gap list item, favors the earliest span for equal durations, and is `null` if the watcher has no gap in scope. Both fields use all gaps regardless of the display limit. A missing watcher can have a gap covering the full expected observation period.

## Duration rules

- Interpret dates as local civil midnights, including daylight-saving transitions. Query at most 31 dates. Clip events to the elapsed portion of the half-open requested interval. Convert to integer microseconds on the UTC timeline for arithmetic. Zero-length events contribute no coverage and no duration.
- Discover watchers from ActivityWatch bucket metadata and match devices by hostname. A bucket lacking usable host metadata stays on an anonymous device of its own. Identical hostnames across physically different systems can be ambiguous.
- `confirmed_active_foreground_seconds` is window coverage intersected with unambiguous `not-afk`. It is null when the window and known AFK states never overlap. Window overlap counts once, conflicting application labels use `Ambiguous application`, and genuine gaps are preserved. ActivityWatch's optional event extension, audible-tab overrides and always-active overrides are outside this calculation.
- `observed_afk_seconds` is the union of unambiguous `afk` intervals, including observations with no foreground event. It is null when neither state is known anywhere.
- `foreground_unknown_afk_seconds` is observed window time outside all unambiguous AFK observations. It is null when no window interval was recorded.
- `confirmed_browser_foreground_seconds` is confirmed active time in recognized foreground browser applications. Unsupported browser application names appear in the general application totals.
- `reconciled_browser_seconds` further intersects confirmed browser foreground time with tab records from the same device and browser family. With overlapping different disclosed website labels, the overlap uses `Ambiguous website`. With eligible foreground time and no compatible tab evidence, the result is null. With confirmed foreground evidence but no eligible foreground browser time, the result is zero. Browser time is part of the application total. It must never be added to it.
- Device totals can be simultaneous. They must never be added together to estimate a person's total time without further reconciliation. Queries read the live server and watcher uploads can revise recent intervals between calls.

## Health and warning codes

A health result reports `watchers` per device with a `buckets` count, `last_observed` and `state`. States include `recent`, `missing`, `no_records`, `invalid_records`, `stale` and `stale_or_idle`. Health reads one latest event per bucket. The 180-second freshness heuristic is evidence of recent reporting, and AFK or browser watchers can lag or have idle periods. An old browser timestamp alone cannot establish an extension failure.

Warnings carry `code`, `affects` (metric families), and where relevant `watcher`, `count`, `spans`, or `seconds`. Absence and stale observations use `watcher_missing`, `no_usable_records`, `watcher_stale` or `watcher_stale_or_idle`. Gaps use `coverage_gaps`. Other warnings identify invalid records, unusable bucket metadata, unattributed devices, unsupported browser families, conflicting watcher labels, partial intervals or discovery without supported buckets. An ongoing report uses `interval_not_elapsed` and may flag a late window or AFK watcher. Interpret every warning in the context of the requested period and relevant device.
