# Security and operational limitations

ReleaseWatch is a local, single-host demonstration of a release-monitoring workflow. Its demo data is synthetic and its thresholds are illustrative rather than production-calibrated.

## Trust and access

- The API has no authentication or role-based authorization. Anyone with access to the service can submit labels or request a release change. The Compose configuration binds the published API port to `127.0.0.1` by default.
- The journal is append-only through the application interfaces, not cryptographically immutable. SHA-256 decision receipts allow consistency checks against the same journal; a party who can rewrite SQLite data can also rewrite those receipts.
- Ticket text is temporarily retained for shadow inference in the SQLite-backed work queue. Removing queue entries does not guarantee secure erasure from the database, WAL, or backups. Do not send sensitive customer data to this demo.

## Reliability and scaling

- The service assumes its API and worker share a SQLite database on a local filesystem. It does not implement a distributed transaction coordinator or a multi-host database topology.
- Monitoring currently aggregates journal rows at read time. Large journals would require pagination, retained windows, retention limits, and performance measurements.
- Release transitions guard against stale epoch or journal-sequence state. Under sustained writes, operators may need to retry a decision with fresh evidence.
- Background worker leases support recovery, but this is not a substitute for end-to-end availability monitoring or production alerting.
- There is no automated label-correction process, cloud telemetry exporter, or external deployment controller.

## Evaluation limits

- Stable and candidate share classifier weights; the tested difference is their automatic-routing threshold. These results do not compare two independently trained models.
- The favorable pilot and degraded connector batch were deliberately constructed. The observed error counts are properties of the scenario, not estimates of real-world traffic performance.
- Missing-label bounds describe a fixed cohort, not confidence intervals. Labels arriving non-randomly can bias the observed labeled-only error rate.
- Traffic-mix divergence is a distribution-shift signal. It does not demonstrate a prediction error without additional evidence.
- A rollback affects future routing decisions and does not undo previously incorrect handoffs.

For implementation details, see [Design](DESIGN.md) and [Evaluation](EVALUATION.md).
