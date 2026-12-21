"""Append-only event journal, versioned release decisions and historical reads."""

import json
import sqlite3
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from .metrics import POLICY, report
from .models import SURFACES, TEAMS, Registry, digest


class Conflict(ValueError):
    pass


class Ledger:
    def __init__(self, path, registry=None):
        self.models = registry or Registry()
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS events(
                seq INTEGER PRIMARY KEY,kind TEXT NOT NULL, entity TEXT NOT NULL,
                body TEXT NOT NULL, recorded_at TEXT DEFAULT CURRENT_TIMESTAMP NOT NULL,
                UNIQUE(kind,entity))""")
            db.execute("""CREATE TABLE IF NOT EXISTS outbox(
                id TEXT PRIMARY KEY, text TEXT NOT NULL, version TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0, token TEXT, available INTEGER NOT NULL DEFAULT 0)""")
        with self.tx() as db:
            if not db.execute("SELECT 1 FROM events LIMIT 1").fetchone():
                self.append(
                    db,
                    "release",
                    "1",
                    {
                        "epoch": 1,
                        "active": "stable",
                        "action": "initialize",
                        "registry": self.models.fingerprint,
                        "manifests": self.models.manifests,
                        "policy_hash": digest(POLICY),
                        "reason": "Start shadow pilot.",
                    },
                )
            if self.release(db)["registry"] != self.models.fingerprint or self.release(
                db
            )["policy_hash"] != digest(POLICY):
                raise Conflict(
                    "Database belongs to a different model registry or monitoring policy."
                )

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    @contextmanager
    def tx(self, write=True):
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    @staticmethod
    def append(db, kind, entity, body):
        return db.execute(
            "INSERT INTO events(kind,entity,body) VALUES(?,?,?)",
            (kind, entity, json.dumps(body, sort_keys=True, allow_nan=False)),
        ).lastrowid

    @staticmethod
    def tip(db):
        return db.execute("SELECT max(seq) FROM events").fetchone()[0]

    @staticmethod
    def release(db, until=None):
        row = db.execute(
            "SELECT body FROM events WHERE kind='release' AND seq<=? ORDER BY seq DESC LIMIT 1",
            (until if until is not None else 2**62,),
        ).fetchone()
        if row is None:
            raise ValueError("Checkpoint precedes registry initialization.")
        return json.loads(row["body"])

    @staticmethod
    def lookup(db, kind, key):
        r = db.execute(
            "SELECT seq,body FROM events WHERE kind=? AND entity=?", (kind, key)
        ).fetchone()
        return (r["seq"], json.loads(r["body"])) if r else None

    def infer(self, key, text, surface):
        if (
            not key.strip()
            or len(key) > 100
            or not text.strip()
            or len(text) > 3000
            or surface not in SURFACES
        ):
            raise ValueError("Invalid request ID, text or surface.")
        fingerprint = digest([text, surface])
        # Read before inference. Recheck epoch and request identity in the commit transaction.
        for _ in range(4):
            with self.tx(False) as db:
                old = self.lookup(db, "request", key)
                if old:
                    if old[1]["input_hash"] != fingerprint:
                        raise Conflict("Request ID reused for different input.")
                    return self.public(old[0], old[1])
                release = self.release(db)
            active = release["active"]
            shadow = "candidate" if active == "stable" else "stable"
            predictions = {active: self.models.predict(active, text)}
            body = {
                "id": key,
                "surface": surface,
                "input_hash": fingerprint,
                "epoch": release["epoch"],
                "active": active,
                "predictions": predictions,
                "shadow_error": None,
            }
            with self.tx() as db:
                if (
                    self.lookup(db, "request", key)
                    or self.release(db)["epoch"] != release["epoch"]
                ):
                    continue
                seq = self.append(db, "request", key, body)
                db.execute(
                    "INSERT INTO outbox(id,text,version) VALUES(?,?,?)",
                    (key, text, shadow),
                )
                return self.public(seq, body)
        raise Conflict("Release changed during inference. Retry the same request ID.")

    def claim(self):
        with self.tx() as db:
            # Expiry uses one database clock. A worker that repeatedly crashes is retired.
            expired = db.execute(
                "SELECT id FROM outbox WHERE attempts>=3 AND available<=unixepoch()"
            ).fetchall()
            for row in expired:
                self.append(
                    db,
                    "shadow",
                    row["id"],
                    {"prediction": None, "error": "retry limit"},
                )
                db.execute("DELETE FROM outbox WHERE id=?", (row["id"],))
            row = db.execute(
                "SELECT * FROM outbox WHERE available<=unixepoch() ORDER BY rowid LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            token = uuid.uuid4().hex
            db.execute(
                "UPDATE outbox SET token=?,attempts=attempts+1,available=unixepoch()+30 WHERE id=?",
                (token, row["id"]),
            )
            return dict(row, token=token)

    def finish(self, job, prediction, error=None):
        with self.tx() as db:
            removed = db.execute(
                "DELETE FROM outbox WHERE id=? AND token=? AND available>unixepoch()",
                (job["id"], job["token"]),
            ).rowcount
            if not removed:
                return False
            self.append(
                db, "shadow", job["id"], {"prediction": prediction, "error": error}
            )
            return True

    def work_once(self):
        job = self.claim()
        if not job:
            return False
        try:
            pred = self.models.predict(job["version"], job["text"])
        except Exception as exc:  # noqa: BLE001 - isolate shadow inference failures from serving.
            self.finish(job, None, type(exc).__name__)
        else:
            self.finish(job, pred)
        return True

    @staticmethod
    def merge_shadow(item, shadow):
        version = "stable" if item["active"] == "candidate" else "candidate"
        item["predictions"][version] = shadow["prediction"] if shadow else None
        item["shadow_error"] = shadow["error"] if shadow else None
        item["shadow_state"] = (
            "pending"
            if shadow is None
            else ("failed" if shadow["error"] else "complete")
        )
        return item

    @staticmethod
    def public(seq, body):
        return {
            "id": body["id"],
            "seq": seq,
            "epoch": body["epoch"],
            "served_version": body["active"],
            "route": body["predictions"][body["active"]]["route"],
        }

    def label(self, key, gold):
        if gold not in (*TEAMS, "review"):
            raise ValueError("Unknown team.")
        with self.tx() as db:
            if not self.lookup(db, "request", key):
                raise KeyError(key)
            old = self.lookup(db, "label", key)
            if old:
                if old[1]["gold"] != gold:
                    raise Conflict("A different final label already exists.")
                return old[0]
            return self.append(db, "label", key, {"gold": gold})

    def inspect(self, key, until=None):
        with self.tx(False) as db:
            cutoff = self.checkpoint(db, until)
            request = self.lookup(db, "request", key)
            if not request or request[0] > cutoff:
                raise KeyError(key)
            label = self.lookup(db, "label", key)
            shadow = self.lookup(db, "shadow", key)
            item = self.merge_shadow(
                request[1], shadow[1] if shadow and shadow[0] <= cutoff else None
            )
            return dict(
                item,
                seq=request[0],
                gold=label[1]["gold"] if label and label[0] <= cutoff else None,
            )

    def checkpoint(self, db, until):
        tip = self.tip(db)
        if until is None:
            return tip
        if not 1 <= until <= tip:
            raise ValueError(f"Checkpoint must be in [1,{tip}].")
        return until

    def compute(self, db, cutoff):
        release = self.release(db, cutoff)
        rows = []
        reference = []
        for row in db.execute(
            """SELECT r.body, l.body AS feedback, sh.body AS shadow FROM events r
            LEFT JOIN events l ON l.kind='label' AND l.entity=r.entity AND l.seq<=?
            LEFT JOIN events sh ON sh.kind='shadow' AND sh.entity=r.entity AND sh.seq<=?
            WHERE r.kind='request' AND r.seq<=? ORDER BY r.seq""",
            (cutoff, cutoff, cutoff),
        ):
            item = self.merge_shadow(
                json.loads(row["body"]),
                json.loads(row["shadow"]) if row["shadow"] else None,
            )
            if item["epoch"] == release["epoch"]:
                item["gold"] = (
                    json.loads(row["feedback"])["gold"] if row["feedback"] else None
                )
                rows.append(item)
            elif item["epoch"] == 1:
                reference.append(item)
        return report(rows, reference, release["epoch"], release["active"], cutoff)

    def snapshot(self, until=None):
        with self.tx(False) as db:
            return self.compute(db, self.checkpoint(db, until))

    def transition(self, action, expected_epoch, expected_seq, reason):
        if action not in ("promote", "rollback") or not reason.strip():
            raise ValueError("Choose an action and record a reason.")
        with self.tx(False) as db:
            current = self.release(db)
            if current["epoch"] != expected_epoch or self.tip(db) != expected_seq:
                raise Conflict("Evidence changed. Reload before applying a decision.")
            evidence = self.compute(db, expected_seq)
            if action == "promote" and evidence["recommendation"] != "promote":
                raise Conflict("Promotion gate has not passed.")
            if action == "rollback" and current["active"] != "candidate":
                raise Conflict("Only a candidate release can be rolled back.")
            body = {
                "action": action,
                "active": "candidate" if action == "promote" else "stable",
                "epoch": expected_epoch + 1,
                "registry": self.models.fingerprint,
                "reason": reason,
                "policy_hash": digest(POLICY),
                "evidence": evidence,
                "evidence_sha256": digest(evidence),
            }
        with self.tx() as db:
            # A release change is itself an event. The tip fences both data and epoch.
            if self.tip(db) != expected_seq:
                raise Conflict("Evidence changed. Reload before applying a decision.")
            self.append(db, "release", str(body["epoch"]), body)
            return body

    def history(self, until=None):
        with self.tx(False) as db:
            cutoff = self.checkpoint(db, until)
            return [
                dict(json.loads(r["body"]), seq=r["seq"])
                for r in db.execute(
                    "SELECT seq,body FROM events WHERE kind='release' AND seq<=? ORDER BY seq",
                    (cutoff,),
                )
            ]
