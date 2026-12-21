# Design and walkthrough

## One request, two evaluations

POST /requests receives a stable caller ID, the ticket text, and an observed product surface (workspace or connectors). Surface is metadata supplied before prediction. It is independent of the later human team label. The model never consumes it.

The API reads the current release and computes its prediction outside the SQLite write transaction. Before publishing, it rechecks both the release epoch and request ID. If the release changed, it tries again. A successful transaction appends the served decision and creates its outbox item together. The response contains only the served version and route. Duplicate IDs return the original answer; a different payload under that ID returns 409.

The shadow worker claims one item with a 30-second database-clock lease. It runs the complementary version captured **at submission**, even if the operator has changed the release since. Completion removes pending work and appends the shadow event in a single transaction. A stale token cannot publish a result. Three expired attempts end as a visible failure. An exception from the model itself records a failure immediately. An idle worker can retry abandoned work when the lease expires.

## Historical evidence

The journal orders release, request, shadow and label events by monotonically increasing sequence. Wall-clock timestamps are useful for inspection; sequence defines what had arrived. A GET /monitor?as_of=N includes only request, shadow and label events through N. It evaluates the release epoch active at N and compares both versions on those same requests. The original pilot surface mix serves as the later drift reference.

An append-only history is enforced by the application paths. SQLite file owners can modify it. The receipt hash detects a mismatch when replaying the measurements; it is not a signature or an external tamper-proof log. Raw text is retained in the outbox while needed for shadow inference. The request event retains its ID and input hash. Deleting an outbox row is not secure erasure of a database file.

## Changing a release

An operator submits action, reason, expected release epoch and expected latest sequence. The service checks both preconditions and computes the gate in one read snapshot. A short write transaction verifies that the journal tip still matches, then saves the evidence alongside the new epoch. Rollback selects stable for future requests and keeps all earlier decisions intact. A conflicting or outdated command returns 409. No automatic rollback occurs just because a dashboard is refreshed.

Strict checkpoint preconditions can make promotion inconvenient under continuous traffic. This demo favors an exact decision receipt. At high volume, use a defined evaluation window or immutable cohort identifier plus an independent deployment revision. The monitor currently scans journal events and builds its aggregates at read time; a production service would materialize windows and paginate request inspection.

| Module | Responsibility |
| --- | --- |
| models.py | Train/export the JSON artifact and score unigrams/bigrams against frozen weights |
| service.py | Serving decisions, durable shadow work, label arrivals and release transitions |
| metrics.py | Paired outcomes, monitoring policy, missing-label bounds and drift |
| worker.py | Independent shadow processing loop |
| replay.py | Incident phases, historical receipts and verification probe |
| api.py, static/ | Operator API, validation, history and read-only checkpoint views |

The registry hashes the model weights and release manifests. A journal is bound to the two releases and current monitoring-policy fingerprint. The project implements a deliberate two-release experiment; it does not provide arbitrary model upload, distributed deployment or multitenant access control.
