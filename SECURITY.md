# Security and privacy

`aw-summary` retrieves activity from `http://127.0.0.1:5600`. It ignores proxy settings and ambient HTTP authentication and rejects redirects. Run ActivityWatch with its server bound to loopback. A local process with access to ActivityWatch can still retrieve raw records directly. The utility assumes the loopback listener is the intended ActivityWatch server.

Report retrieval issues a fixed ActivityWatch query over discovered buckets with explicit time bounds and cache disabled. Health uses GET requests. The CLI accepts no raw query language and has no database access, write operations, telemetry, or background process. It loads relevant raw events in process memory and does not write them to disk or send them to another endpoint. Crash dumps or supervision with HTTP tracing can expose process data.

Output can disclose application labels, registrable public domains, timestamps, and durations. It excludes device names, bucket IDs, raw window titles, full URLs, URL paths and parameters. It groups IP addresses, internal or unrecognized DNS suffixes, special-use namespaces such as `.onion`, and URLs carrying credentials. An offline Public Suffix List snapshot bundled with `tldextract` determines the public boundary. Hosted tenant names are treated as subdomains by using the ICANN section. The parser performs no DNS resolution or network updates. New suffixes may be grouped until the dependency is updated.

With `blocked_applications` set, unknown app entries must resemble short ASCII executable identifiers. Paths, ambiguous dotted or free-text labels, and obvious credential patterns are grouped. Known names are projected to canonical app labels. A plausible executable identifier or public registrable domain can itself contain confidential information, and the utility cannot determine confidentiality or DNS reachability offline. Add sensitive names to the local denylist and review reports destined for others. Omit a denylist to keep that activity type under the default restrictive disclosure.

`--block-websites` adds timing to the same filtered reconciled browsing totals. A terminal connector can transfer the report beyond the device.

Report suspected vulnerabilities privately via [GitHub private vulnerability reporting](https://github.com/mjfelecio/aw-summary/security/advisories/new). Use a synthetic reproduction and omit personal event data.
