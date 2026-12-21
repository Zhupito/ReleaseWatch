# ReleaseWatch

**Model release monitoring with shadow inference, delayed feedback, and auditable promotion and rollback decisions.**

ReleaseWatch is a local Python/FastAPI service for comparing two release configurations of a support-ticket classifier. The active release responds to requests immediately; a separate worker evaluates the shadow release. As human labels arrive, the monitoring dashboard compares routing quality, review volume, and traffic mix without treating missing labels as known outcomes.

The demo uses a **shared TF-IDF / logistic-regression classifier** with different automatic-routing confidence thresholds:

| Release | Minimum confidence to route automatically |
| --- | ---: |
| Stable | 0.56 |
| Candidate | 0.31 |

The lower candidate threshold increases automation but can increase incorrect handoffs. ReleaseWatch makes that trade-off visible before a release is promoted and after traffic changes.

> **Scope:** All training tickets, incident traffic, and reviewer labels in this repository are synthetic. The incident is deliberately designed to demonstrate the release workflow, not to estimate production-model accuracy. This is a local, single-host implementation and is not a hosted deployment platform.

![Bounds on additional wrong handoffs narrow as labels arrive](docs/assets/label-bounds.png)

## Demonstrated incident

The included replay records an initial pilot, a promotion, a shift to connector tickets, and a rollback. A request's correct label becomes available only when its label event is recorded.

| Checkpoint | Evidence available at that point | Recommendation |
| ---: | --- | --- |
| 37 | 18 pilot tickets scored; no reviewer labels yet | Hold |
| 55 | All 18 pilot labels received; candidate avoids four reviews with no additional observed wrong handoffs | Promote |
| 80 | 12 new connector tickets; no labels yet; significant traffic-mix drift | Hold |
| 84 | Four labels received; the policy still requires more coverage | Hold |
| 92 | All 12 labels received; candidate has 11 wrong automatic handoffs versus 3 for stable | Rollback |
| 95 | Rollback complete; stable is serving the post-rollback request | Hold |

At event 80 the system detects a change in **traffic distribution**, but does not mistake that for proof of worse predictions. At event 92 the paired labels provide direct evidence of additional wrong handoffs. The dashboard can reconstruct what was knowable at any recorded event sequence.

## Quick start

### Option A: Docker Compose (live, empty journal)

Requires Docker Desktop or a running Docker Engine with Compose.

```bash
docker compose up --build -d
docker compose ps
```

Open [the dashboard](http://127.0.0.1:8080) or [Swagger API documentation](http://127.0.0.1:8080/docs). The `api` and `shadow` services share a persistent SQLite volume. To stop the services without deleting that data:

```bash
docker compose down
```

### Option B: Run the recorded incident (Python 3.12)

On Windows PowerShell, from the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:RELEASEWATCH_DB = ".releasewatch\incident-$([Guid]::NewGuid()).db"
.\.venv\Scripts\python.exe -m releasewatch.replay --db $env:RELEASEWATCH_DB --out examples/local-replay.json
.\.venv\Scripts\python.exe -m uvicorn releasewatch.api:app --port 8080
```

Open the dashboard and inspect checkpoints **55**, **80**, **84**, and **92**. The incident replay requires an unused database. Stop any Docker service using port 8080 before launching the Python API there.

For Linux/macOS, see [the setup guide](START_HERE.md). For live-ticket examples, see the [operator runbook](docs/RUNBOOK.md).

## Architecture

```text
                      Incoming ticket
                             |
                       FastAPI API
                             |
                  Active release inference
                             |
                 SQLite journal + outbox
                      /             \
           API response        Shadow worker
                                (other release)
                      \             /
                       Paired predictions
                             |
                    Delayed human labels
                             |
                  Evaluation and dashboard
                             |
                   Operator release action
```

| Component | Responsibility |
| --- | --- |
| `releasewatch/api.py` | Input validation, request inspection, monitoring, and release endpoints |
| `releasewatch/models.py` | Portable classifier inference and release confidence thresholds |
| `releasewatch/service.py` | SQLite event journal, atomic outbox, lease handling, release transitions |
| `releasewatch/worker.py` | Independent processing of shadow predictions |
| `releasewatch/metrics.py` | Paired error rates, review reduction, drift, missing-label bounds |
| `releasewatch/replay.py` | Reproducible incident and checkpoint verification |
| `releasewatch/static/` | Browser dashboard |

### Main API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/requests` | Submit a ticket and receive the active route |
| `GET` | `/requests/{key}` | Inspect recorded predictions and label |
| `PUT` | `/requests/{key}/label` | Record a final reviewer label |
| `GET` | `/monitor` | Read operational and quality evidence; supports `as_of` |
| `GET` | `/releases` | Read release history; supports `as_of` |
| `POST` | `/releases` | Apply an operator-approved promotion or rollback |

Query-key alternatives (`GET /requests?key=...` and `PUT /labels?key=...`) support identifiers containing path separators.

## Verification

On Windows after creating the virtual environment:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe -m releasewatch.replay
```

The test suite contains 24 tests covering API contracts, idempotency, concurrent release changes, worker recovery, missing-label bounds, model consistency, and event-time reconstruction. GitHub Actions runs the test suite and replay on Windows and Linux; the Linux job additionally performs a Docker Compose HTTP smoke check. **Hosted workflow results should be confirmed after the first push.**

## Design notes and limitations

- The system records **wrong automatic handoffs**, not every incorrect model suggestion. A human-review route is not counted as an automatic routing error.
- Missing-label bounds describe the possible outcomes for the recorded batch; they are **not statistical confidence intervals** for future traffic.
- Traffic drift is an alert, not an automatic reason to roll back.
- The current service assumes a trusted local operator. It does not include authentication, multitenancy, external telemetry, or high-volume retention management.
- All promotion and rollback actions are explicit and use event-sequence/epoch checks to reject stale commands.

Read more: [Architecture](docs/DESIGN.md) · [Evaluation](docs/EVALUATION.md) · [Operator runbook](docs/RUNBOOK.md) · [Verification](docs/VERIFY.md) · [Security and limitations](docs/LIMITATIONS.md) · [Related systems and data provenance](docs/RELATED_WORK.md).

### Data provenance

The synthetic training corpus originates from the MIT-licensed Switchdesk project. Its license notice is included in [`data/SWITCHDESK-LICENSE`](data/SWITCHDESK-LICENSE). Model and incident details are described in [Related systems and data provenance](docs/RELATED_WORK.md).

## License

MIT; see [LICENSE](LICENSE). Third-party data notices are retained under `data/`.
