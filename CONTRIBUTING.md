# Contributing

Use Python 3.11 or later and uv.

```sh
uv sync --locked
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked python -m unittest discover -s tests -v
uv build
```

Use synthetic fixtures in tests, examples and bug reports. Keep personal configuration, logs and activity outputs outside the checkout. Use Conventional Commits and describe any change to the JSON contract in the changelog.

`activitywatch.py` owns discovery and the narrow transport around the official client. When updating `aw-client`, inspect its read-method dependencies and rerun the transport and real-server checks. `intervals.py` owns UTC interval operations, `aggregate.py` projects those onto per-device durations, `privacy.py` maps untrusted fields onto small sets of disclosed labels, and `output.py` and `cli.py` own the command contract. Keep changes to browser aliases and watcher roles evidence-based, with synthetic regressions for any new source format.

A maintainer with a local ActivityWatch instance can run `aw-summary --health` and query a bounded day. Compare those totals locally against `query_bucket`, `filter_keyvals`, `filter_period_intersect`, and `sum_durations` via ActivityWatch's query API. Record which dashboard policies are enabled when comparing with its user interface. Keep actual results private.

For a new release, update the version, changelog, and tagged install command, then run the package build and CI before tagging the reviewed commit. Upstream dependencies retain their own licenses. In particular, the MPL-2.0 ActivityWatch client and core packages are installed as independent dependencies.
