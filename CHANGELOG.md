# Changelog

## 0.3.0

- Add separate domain and application denylists for daily totals and optional half-hour breakdowns.
- Limit website labels to public registrable domains using a bundled Public Suffix List.
- Retire domain allowlisting. Older approval settings load in grouped mode with a migration warning.

## 0.2.0

- Add opt-in website totals and browser coverage gaps within half-hour activity blocks.
- Summarize each watcher's coverage gaps by duration and include its longest gap.
- Document the additive JSON schema 1.1 and the meaning of optional fields.

## 0.1.0

- Add bounded, read-only ActivityWatch reports and watcher health checks.
- Reconcile AFK, foreground application and compatible browser intervals per device.
- Provide privacy-filtered JSON and terminal summaries with explicit coverage and error states.
- Package the CLI for isolated installation and test its interval and transport behavior with synthetic data.
