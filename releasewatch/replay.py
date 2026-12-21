"""Drive the same journal and inference path as the API using a deliberately constructed incident."""

import argparse
import csv
import json
import os
import tempfile
from contextlib import suppress
from pathlib import Path

from .models import ROOT, digest
from .service import Ledger


def run(path):
    with (ROOT / "data/incident.csv").open(encoding="utf-8") as source:
        rows = list(csv.DictReader(source))
    ledger = Ledger(path)
    if ledger.snapshot()["as_of"] != 1:
        raise ValueError("Replay requires an unused database. Choose a new --db path.")
    pilot = [r for r in rows if r["batch"].startswith("pilot")]
    shift = [r for r in rows if r["batch"] == "shift"]
    checkpoints = {}

    def capture(name):
        snapshot = ledger.snapshot()
        checkpoints[name] = snapshot
        return snapshot

    def serve(items):
        for r in items:
            ledger.infer(r["id"], r["text"], r["surface"])
        while ledger.work_once():
            pass

    def feedback(items):
        for r in items:
            ledger.label(r["id"], r["gold"])

    serve(pilot)
    capture("pilot_before_labels")
    feedback(pilot)
    pilot_end = capture("pilot_ready")
    ledger.transition(
        "promote",
        pilot_end["epoch"],
        pilot_end["as_of"],
        "Pilot met coverage and subgroup gates.",
    )
    serve(shift)
    capture("new_mix_no_labels")
    feedback(shift[:4])
    capture("first_four_labels")
    feedback(shift[4:])
    incident = capture("incident_labeled")
    ledger.transition(
        "rollback",
        incident["epoch"],
        incident["as_of"],
        "Connector handoffs exceeded the extra-error limit.",
    )
    followup = rows[-1]
    probe = ledger.infer(followup["id"], followup["text"], followup["surface"])
    ledger.work_once()
    capture("after_rollback")
    releases = ledger.history()
    for item in releases[1:]:
        if (
            digest(ledger.snapshot(item["evidence"]["as_of"]))
            != item["evidence_sha256"]
        ):
            raise RuntimeError("Stored release evidence does not match the journal.")
    return {
        "registry": ledger.models.manifests,
        "checkpoints": checkpoints,
        "decisions": releases,
        "probe": probe,
    }


def validate_paths(database, output):
    if output is None:
        return
    target = output.resolve()
    if database is not None:
        journal = database.resolve()
        protected = [
            journal,
            *(Path(str(journal) + suffix) for suffix in ("-wal", "-shm", "-journal")),
        ]
        if any(
            target == p or (p.exists() and target.exists() and target.samefile(p))
            for p in protected
        ):
            raise ValueError("Choose separate paths for the journal and JSON report.")
    if target.exists():
        with target.open("rb") as stream:
            if stream.read(16) == b"SQLite format 3\x00":
                raise ValueError("Refusing to replace a SQLite database with JSON.")


def write_report(path, outcome):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temporary = Path(tmp.name)
    try:
        temporary.write_text(json.dumps(outcome, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    finally:
        with suppress(FileNotFoundError):
            temporary.unlink()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "--db",
        type=Path,
        help="Keep the journal for the dashboard; requires an unused database.",
    )
    p.add_argument("--out", type=Path, help="Write a complete JSON incident report.")
    args = p.parse_args()
    try:
        validate_paths(args.db, args.out)
    except ValueError as exc:
        p.error(str(exc))
    with tempfile.TemporaryDirectory() as temp:
        outcome = run(args.db or Path(temp) / "incident.sqlite3")
    if args.out:
        write_report(args.out, outcome)
    for name, item in outcome["checkpoints"].items():
        print(
            f"{name:24} event {item['as_of']:3}   {item['paired_labels']:2}/{item['requests']:2} labeled   {item['recommendation']}"
        )
    print(
        "Post-rollback probe:",
        outcome["probe"]["served_version"],
        outcome["probe"]["route"],
    )
