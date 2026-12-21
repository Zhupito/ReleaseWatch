# Getting started

Run all commands from the directory containing `README.md`, `compose.yaml`, and `requirements.txt`.

## Docker Compose

Start the API and independent shadow worker:

```powershell
docker compose up --build -d
docker compose ps
```

Open <http://127.0.0.1:8080> for the dashboard or <http://127.0.0.1:8080/docs> for Swagger. Docker stores the journal in a named volume and does not load the recorded incident automatically.

Stop without deleting the database:

```powershell
docker compose down
```

## Python 3.12 on Windows

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -v
```

Using the virtual environment's Python executable directly avoids PowerShell activation-policy issues.

### Reproduce the incident

Choose an unused database. Replaying into an existing populated database is deliberately rejected.

```powershell
$env:RELEASEWATCH_DB = ".releasewatch\incident-$([Guid]::NewGuid()).db"
.\.venv\Scripts\python.exe -m releasewatch.replay --db $env:RELEASEWATCH_DB --out examples/local-replay.json
.\.venv\Scripts\python.exe -m uvicorn releasewatch.api:app --port 8080
```

Inspect dashboard checkpoints 55 (promote), 80 (traffic change without labels), 84 (partial feedback), and 92 (rollback recommendation). Check release history at events 56 and 93, and stable serving at 95. Use **Latest** to return to the current journal tip.

If Docker is running on port 8080, stop it first or choose a different Python API port.

### Run the API and shadow worker separately

Use the **same database path** in two PowerShell windows.

API terminal:

```powershell
$env:RELEASEWATCH_DB = ".releasewatch\live.db"
.\.venv\Scripts\python.exe -m uvicorn releasewatch.api:app --port 8081
```

Worker terminal (started in the same repository root):

```powershell
$env:RELEASEWATCH_DB = ".releasewatch\live.db"
.\.venv\Scripts\python.exe -m releasewatch.worker
```

The worker can run silently while waiting for jobs. Swagger is at <http://127.0.0.1:8081/docs>. See [the runbook](docs/RUNBOOK.md) for API examples and failure diagnosis.

## Linux and macOS

Use Python 3.12 to create `.venv` and run the same modules:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -v
.venv/bin/python -m releasewatch.replay
```

`python -m releasewatch.replay` without an explicit database uses a temporary journal and leaves an existing service database unchanged.
