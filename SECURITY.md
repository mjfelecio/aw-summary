# Security and privacy

`aw-summary` retrieves activity from `http://127.0.0.1:5600`. It ignores proxy settings and ambient HTTP authentication and rejects redirects. Run ActivityWatch with its server bound to loopback. A local process with access to ActivityWatch can still retrieve raw records directly. The utility assumes the loopback listener is the intended ActivityWatch server.

Report retrieval issues a fixed ActivityWatch query over discovered buckets with explicit time bounds and cache disabled. Health uses GET requests. The CLI accepts no raw query language and has no database access, write operations, telemetry, or background process. It loads relevant raw events in process memory and does not write them to disk or send them to another endpoint. Crash dumps or supervision with HTTP tracing can expose process data.

Output can disclose registered application labels, timestamps, usage durations and explicitly approved DNS domains. It groups unknown application names and unapproved domains. It excludes hostnames, bucket IDs, window titles, file names, complete URLs, credentials, paths and URL parameters found in activity data. Time patterns and approved labels can still reveal sensitive information. Review output before sending it to any remote agent or service. A terminal connector can transfer command output beyond the machine.

`--block-websites` adds the timing of reconciled browsing to the JSON report. With approved DNS names, the option also reports their use in each half hour. Review the combined timing and labels before sharing that report.

Report suspected vulnerabilities privately via [GitHub private vulnerability reporting](https://github.com/mjfelecio/aw-summary/security/advisories/new). Use a synthetic reproduction and omit personal event data.
