# Operator runbook

Start the API and worker as described in START_HERE.md. The following commands target the clean live setup on port 8081.

```powershell
$url = "http://127.0.0.1:8081"
$ticket = @{id="demo-101"; text="My invoice has the wrong address"; surface="workspace"} | ConvertTo-Json
Invoke-RestMethod -Uri "$url/requests" -Method Post -ContentType "application/json" -Body $ticket
Invoke-RestMethod -Uri "$url/requests/demo-101"
Invoke-RestMethod -Uri "$url/requests/demo-101/label" -Method Put -ContentType "application/json" -Body '{"gold":"billing"}'
Invoke-RestMethod -Uri "$url/monitor"
```

Repeat a submission or final label safely with identical input. Label corrections are intentionally unsupported. A changed final label returns 409.

### Diagnose a shadow backlog

Read shadow_pending, shadow_failed and matched_predictions. Stop the worker and submit an additional request. The API still returns the active decision. Restart the worker against the same database and check that matched_predictions rises. A dead worker's in-flight lease has a 30-second expiry; the next worker can reclaim it. Inference failure and missing labels are different conditions.

### Reconstruct a past decision

GET /releases returns the decision reason, evidence checkpoint, full snapshot and SHA-256 digest. GET /monitor?as_of=55 returns the promotion evidence in the bundled replay. GET /requests/shift-1?as_of=80 returns both choices with gold=null. At 92 the same request exposes its integrations label. A fresh replay calculates new latencies, so compare a receipt to its own journal.

### Apply a decision

Use the dashboard in Latest mode or POST /releases. A valid command body contains action, expected_epoch, expected_seq and reason. Read epoch and as_of from the latest monitor. If another event arrives between reading and applying, a 409 means you must inspect the new evidence. Promotion requires the gate to pass; rollback can be requested whenever the candidate is live. The built-in replay exercises both commands. A fresh live deployment with only one ticket cannot pass the gate.

### Deployment scope

The server binds to localhost by default. The local demo has no authentication, distributed locking service, cloud telemetry exporter, automatic paging or label-correction workflow. Each API process and worker must use the same file on a local filesystem. Keep the database and its WAL together when making a consistent backup using SQLite backup tooling.
