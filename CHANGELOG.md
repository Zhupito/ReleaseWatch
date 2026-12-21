# Changelog

## Current release

### Added

- Event-sequenced monitoring for active and shadow model releases.
- Delayed-label evaluation with subgroup error rates and missing-label bounds.
- Decision receipts, event-time inspection, and operator-controlled promotion and rollback.
- Background worker with persistent outbox leases and recovery checks.
- Windows/Linux automated tests and Linux Docker Compose HTTP smoke verification.

### Improved

- Replay output validation prevents journal/report path collisions.
- Historical release history respects the selected event checkpoint.
- Release transitions reject decisions based on stale evidence.
- Query-key API routes support existing ticket identifiers containing path separators.
