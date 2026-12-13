"""Render the stable report envelope and a compact terminal summary."""

import json


def render_json(report: dict) -> str:
    return json.dumps(
        report, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")
    )


def duration(value: float | None) -> str:
    if value is None:
        return "unavailable"
    return f"{value:,.1f} s"


def render_text(report: dict) -> str:
    if report["status"] == "error":
        return "aw-summary: " + report["error"]["message"]
    if "interval" in report:
        scope = report["interval"]
        lines = [
            f"{scope['first_date']} through {scope['last_date']} ({report['timezone']})",
            f"Observation cutoff {scope['observed_through']}",
        ]
    else:
        version = report["source"]["server_version"] or "version unknown"
        lines = [f"ActivityWatch {version} is reachable on loopback"]
    lines.extend(f"  Warning: {item['code']}" for item in report["warnings"])
    for device in report["devices"]:
        lines.append(device["id"])
        if "watchers" in device:
            for watcher, details in device["watchers"].items():
                detail = details["last_observed"] or "no timestamp"
                lines.append(f"  {watcher}: {details['state']} ({detail})")
        else:
            lines.append(
                "  Elapsed coverage: " + ("complete" if device["coverage_complete"] else "partial")
            )
            values = device["durations"]
            lines.append(
                "  Confirmed foreground: " + duration(values["confirmed_active_foreground_seconds"])
            )
            lines.append("  Observed AFK: " + duration(values["observed_afk_seconds"]))
            lines.append(
                "  Foreground with unknown AFK: "
                + duration(values["foreground_unknown_afk_seconds"])
            )
            lines.append("  Reconciled browsing: " + duration(values["reconciled_browser_seconds"]))
            for heading, mapping in (
                ("Applications", device["applications"]),
                ("Websites", device["websites"]),
            ):
                if mapping:
                    ordered = sorted(mapping.items(), key=lambda item: (-item[1], item[0]))
                    display = ", ".join(f"{name} {duration(value)}" for name, value in ordered[:8])
                    lines.append(f"  {heading}: {display}")
        for item in device["warnings"]:
            watcher = " (" + item["watcher"] + ")" if "watcher" in item else ""
            lines.append(f"  Warning: {item['code']}{watcher}")
    return "\n".join(lines)
