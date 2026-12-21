# Verification

Run commands from the repository root. The test suite is designed for Python 3.12.

## Automated tests and incident replay

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe -m releasewatch.replay
```

Expected: 24 tests pass. The replay should report hold at 37, promote at 55, hold at 80 and 84, rollback at 92, and hold at 95.

## Interactive event-time review

With Docker stopped (to free port 8080), create a fresh replay journal:

```powershell
$env:RELEASEWATCH_DB = ".releasewatch\verify-$([Guid]::NewGuid()).db"
.\.venv\Scripts\python.exe -m releasewatch.replay --db $env:RELEASEWATCH_DB --out examples/local-replay.json
.\.venv\Scripts\python.exe -m uvicorn releasewatch.api:app --port 8080
```

At <http://127.0.0.1:8080>, check that:

1. Event 55 recommends promotion without showing a future release change.
2. Event 56 includes the promotion in release history.
3. Event 80 shows drift with no new labels, not a confirmed regression.
4. Event 92 recommends rollback and displays candidate-only wrong handoff IDs.
5. Event 93 includes the rollback in release history; event 95 serves stable.
6. Historical checkpoints do not permit operator actions.

## Docker Compose and persistence

```powershell
docker compose up --build -d
docker compose ps
```

Confirm both `api` and `shadow` are running and open <http://127.0.0.1:8080/docs>. Submit a ticket, confirm its shadow state becomes `complete`, then label it. Use `docker compose down` and `docker compose up -d`, and confirm the same ticket still exists. Do **not** add `-v` when stopping, unless you intend to delete the database volume.

## GitHub Actions

`.github/workflows/verify.yml` runs tests and incident replay on Windows and Linux and a container HTTP check on Linux. After publishing, inspect the actual workflow results rather than assuming the hosted jobs passed.
