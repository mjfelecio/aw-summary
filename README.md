# aw-summary

Read-only ActivityWatch summaries for a local terminal or other tools. The CLI reports what each device recorded, where coverage is missing, and how much browser activity coincided with a compatible foreground window and a recorded non-AFK state. It provides activity evidence without productivity scores or inferred intent.

## Install

You need a running desktop [ActivityWatch](https://activitywatch.net/) installation and [uv](https://docs.astral.sh/uv/). The CLI uses Python 3.11 or later. `uv` can provision the interpreter in an isolated tool environment.

```sh
uv tool install 'git+https://github.com/mjfelecio/aw-summary@v0.3.0'
aw-summary --health
```

For a newer release, run `uv tool install --force 'git+https://github.com/mjfelecio/aw-summary@NEW_TAG'` with the reviewed tag. For a non-interactive caller, use the absolute executable path under the directory printed by `uv tool dir --bin`. Source-based development uses `uv sync --locked`. The project lockfile pins the full development dependency graph. A Git tool install pins the package revision and the direct ActivityWatch client version, and resolves compatible transitive dependencies independently.

## Retrieve activity

```sh
aw-summary --today --json
aw-summary --yesterday
aw-summary --date 2025-03-01 --timezone Europe/Oslo --json
aw-summary --today --json --block-websites
aw-summary --range 2025-03-01 2025-03-07 --json
aw-summary --health --json
aw-summary --help
```

Install and enable the appropriate ActivityWatch window and AFK watchers, and the browser extension if you want tab evidence. Run `--health` to check the local API and recent watcher records. An idle browser can have old records while the extension is operating normally. If the API is unavailable, open the ActivityWatch desktop application and check its tray and watcher logs before retrying.

The default timezone is UTC. Configure it and disclosure in a TOML file at `${XDG_CONFIG_HOME:-$HOME/.config}/aw-summary/config.toml`, or supply `--config FILE`.

```toml
timezone = "Europe/Oslo"
blocked_domains = ["private.example.org"]
blocked_applications = ["example-editor"]
```

`--timezone` overrides the file. Each list enables denylist disclosure for its own activity type. An empty list discloses every eligible label. If `blocked_domains` is absent, all websites are grouped. If `blocked_applications` is absent, only built-in application labels are shown.

Domain blocks match the named host and its subdomains before the report reduces website names to a registrable domain. Application blocks match normalized executable identifiers or canonical app labels, case-insensitively. Blocking a known alias blocks its canonical group. Blocked time stays in `Other application` or `Other website`, and browser recognition still uses the original application identity.

Version 0.3 removes domain allowlisting. Older configs using `approved_domains` keep websites grouped and return a migration warning. Remove the old key before adding `blocked_domains`. To keep all sites grouped, omit both keys.

Use `--block-websites` with JSON when the timing of browser activity matters. It uses the same disclosure rules as daily totals. Public domain and application names can still reveal sensitive interests, affiliations, or client relationships. Review reports before sharing them. See the [security policy](SECURITY.md) for the limits of automatic filtering.

## Interpret results

Results are per device. Application totals partition confirmed foreground time and website totals describe a subset of that time. Missing time can reflect offline activity, a stopped watcher, asynchronous heartbeats or sleep. A successful query may contain partial coverage or no usable records. Runtime failures have a distinct error envelope and nonzero exit status.

Each watcher reports gap counts by duration and the longest gap. Use those durations to describe missing coverage, and rely on other evidence before attributing short gaps to interruptions. In a journal, use conversation context or other available evidence to interpret activity. An account from the owner can add context when available.

`aw-summary` uses the official `aw-client` and the ActivityWatch query API on IPv4 loopback. It has been verified against the Python ActivityWatch server v0.13.2. It supports the `currentwindow`, `afkstatus` and `web.tab.current` event types. Devices without usable host metadata are isolated, and unsupported watcher types, classifications and alternative server backends are outside the validated behavior. Recent changes may take time to flush from watchers. A day can often differ from the ActivityWatch dashboard, whose queries may extend nearby events or treat audible media as activity.

See the [JSON output and duration rules](docs/json.md) and a [synthetic report](docs/example.json).
