import csv
import hashlib
import itertools
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from releasewatch.api import create_app
from releasewatch.metrics import js_divergence, wrong
from releasewatch.models import ROOT, Registry, digest
from releasewatch.replay import run
from releasewatch.service import Conflict, Ledger


class ModelTests(unittest.TestCase):
    def test_portable_logits_match_sklearn(self):
        with (ROOT / "data/training.csv").open() as f:
            train = list(csv.DictReader(f))
        with (ROOT / "data/incident.csv").open() as f:
            live = list(csv.DictReader(f))
        vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
        x = vec.fit_transform(r["text"] for r in train)
        model = LogisticRegression(C=6, max_iter=500, random_state=17).fit(
            x, [r["team"] for r in train]
        )
        registry = Registry()
        for row in live:
            ps = model.predict_proba(vec.transform([row["text"]]))[0]
            pred = registry.predict("stable", row["text"])
            self.assertEqual(pred["suggestion"], model.classes_[ps.argmax()])
            self.assertAlmostEqual(pred["score"], ps.max(), places=6)
        self.assertTrue({r["text"] for r in train}.isdisjoint(r["text"] for r in live))
        self.assertEqual(
            registry.weights["source_sha256"],
            hashlib.sha256((ROOT / "data/training.csv").read_bytes()).hexdigest(),
        )

    def test_bundle_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bundle"
            data = json.loads((ROOT / "data/models.json").read_text())
            data["weights"]["intercept"][0] += 1
            path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                Registry(path)

    def test_drift_limits_and_symmetry(self):
        a = {"a": 1, "b": 0}
        b = {"a": 0, "b": 1}
        self.assertEqual(js_divergence(a, b), 1)
        self.assertEqual(js_divergence(a, a), 0)
        self.assertEqual(js_divergence(a, b), js_divergence(b, a))


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(self.temp) / "test.db"
        self.l = Ledger(self.path)

    def add(self, id="in-1", surface="connectors"):
        return self.l.infer(id, "Login works, yet our partner feed is stale", surface)

    def test_active_answer_precedes_shadow(self):
        p = self.add()
        before = self.l.snapshot()
        self.assertEqual(before["shadow_pending"], 1)
        self.assertEqual(self.l.inspect(p["id"])["shadow_state"], "pending")
        self.assertTrue(self.l.work_once())
        self.assertEqual(self.l.snapshot()["matched_predictions"], 1)
        self.assertEqual(self.l.snapshot(before["as_of"]), before)

    def test_label_delayed_and_idempotent(self):
        self.add()
        self.l.work_once()
        old = self.l.snapshot()
        seq = self.l.label("in-1", "integrations")
        self.assertEqual(self.l.label("in-1", "integrations"), seq)
        with self.assertRaises(Conflict):
            self.l.label("in-1", "billing")
        self.assertIsNone(self.l.inspect("in-1", old["as_of"])["gold"])
        self.assertEqual(self.l.snapshot(old["as_of"]), old)

    def test_missing_shadow_never_scores_as_review(self):
        self.add()
        self.l.label("in-1", "integrations")
        with patch.object(
            self.l.models, "predict", side_effect=RuntimeError("fixture")
        ):
            self.l.work_once()
        snapshot = self.l.snapshot()
        self.assertEqual(snapshot["paired_labels"], 0)
        self.assertEqual(snapshot["shadow_failed"], 1)
        self.assertEqual(snapshot["recommendation"], "hold")
        self.assertEqual(snapshot["operational"]["candidate"]["predictions"], 0)

    def test_lease_recovery_rejects_stale_owner(self):
        self.add()
        old = self.l.claim()
        with self.l.tx() as db:
            db.execute("UPDATE outbox SET available=0")
        new = self.l.claim()
        self.assertNotEqual(old["token"], new["token"])
        self.assertFalse(self.l.finish(old, None, "expired"))
        self.assertTrue(
            self.l.finish(new, self.l.models.predict("candidate", new["text"]))
        )
        self.assertFalse(self.l.finish(new, None, "duplicate"))

    def test_crash_exhaustion(self):
        self.add()
        for _ in range(3):
            self.assertIsNotNone(self.l.claim())
            with self.l.tx() as db:
                db.execute("UPDATE outbox SET available=0")
        self.assertIsNone(self.l.claim())
        self.assertEqual(self.l.inspect("in-1")["shadow_state"], "failed")

    def test_idempotent_concurrent_requests(self):
        with ThreadPoolExecutor(4) as pool:
            result = list(pool.map(lambda _: self.add(), range(8)))
        self.assertEqual(len({p["seq"] for p in result}), 1)
        with self.assertRaises(Conflict):
            self.l.infer("in-1", "changed", "workspace")

    def test_restart_reuses_journal_and_deletes_pending_text(self):
        self.add()
        other = Ledger(self.path)
        other.work_once()
        with other.tx(False) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM outbox").fetchone()[0], 0)
            self.assertFalse(
                any(
                    "partner feed" in r[0]
                    for r in db.execute("SELECT body FROM events")
                )
            )
        self.assertEqual(self.l.inspect("in-1")["shadow_state"], "complete")

    def test_stale_decision_and_empty_gate(self):
        with self.assertRaises(Conflict):
            self.l.transition("promote", 1, 1, "Try promote")
        self.add()
        with self.assertRaisesRegex(Conflict, "Evidence changed"):
            self.l.transition("promote", 1, 1, "Try promote")

    def test_missing_label_bounds_exhaustively(self):
        self.add("one")
        self.add("two")
        self.l.work_once()
        self.l.work_once()
        options = ("integrations", "access", "review", "exports", "billing")
        rows = [self.l.inspect(k)["predictions"] for k in ("one", "two")]
        possible = [
            sum(
                wrong(p["candidate"]["route"], y) - wrong(p["stable"]["route"], y)
                for p, y in zip(rows, ys)
            )
            / 2
            for ys in itertools.product(options, repeat=2)
        ]
        self.assertEqual(
            self.l.snapshot()["surfaces"]["connectors"]["extra_wrong_bounds"],
            [min(possible), max(possible)],
        )

    def test_late_label_for_older_epoch_only_changes_future_visibility(self):
        report = run(self.path)
        old = report["checkpoints"]["new_mix_no_labels"]
        self.assertEqual(self.l.snapshot(old["as_of"]), old)
        self.assertIsNone(self.l.inspect("shift-1", old["as_of"])["gold"])
        self.assertEqual(self.l.inspect("shift-1")["gold"], "integrations")
        self.assertEqual(self.l.snapshot()["requests"], 1)

    def test_replay_receipts_and_output(self):
        result = run(self.path)
        expected = json.loads((ROOT / "examples/incident.json").read_text())
        for name, actual in result["checkpoints"].items():
            reference = expected["checkpoints"][name]
            for k in (
                "as_of",
                "requests",
                "paired_labels",
                "surfaces",
                "mix_drift_bits",
                "recommendation",
                "candidate_only_wrong_ids",
            ):
                self.assertEqual(actual[k], reference[k])
        for change in self.l.history()[1:]:
            self.assertEqual(
                change["evidence_sha256"],
                digest(self.l.snapshot(change["evidence"]["as_of"])),
            )
        self.assertEqual(result["probe"]["route"], "review")
        self.assertEqual(result["probe"]["served_version"], "stable")
        self.assertEqual(self.l.inspect("shift-1")["active"], "candidate")

    def test_review_and_rollback_compare_and_swap(self):
        # Replay only the pilot, then race two identical deployment commands.
        with (ROOT / "data/incident.csv").open() as f:
            for r in csv.DictReader(f):
                if r["batch"].startswith("pilot"):
                    self.l.infer(r["id"], r["text"], r["surface"])
                    self.l.work_once()
                    self.l.label(r["id"], r["gold"])
        summary = self.l.snapshot()

        def promote(_):
            try:
                self.l.transition(
                    "promote", summary["epoch"], summary["as_of"], "pilot ready"
                )
                return True
            except Conflict:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(promote, range(2)), [True, False])
        latest = self.l.snapshot()
        self.l.transition("rollback", 2, latest["as_of"], "operator observed an outage")
        self.assertEqual(self.l.snapshot()["active"], "stable")

    def test_read_invalid_cutoffs(self):
        for n in (0, 1000):
            with self.assertRaises(ValueError):
                self.l.snapshot(n)
        with self.assertRaises(KeyError):
            self.l.label("unknown", "billing")

    def test_registry_mismatch(self):
        altered = Registry()
        altered.fingerprint = "different"
        with self.assertRaises(Conflict):
            Ledger(self.path, altered)


class ApiTests(unittest.TestCase):
    def test_http_contract(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            TestClient(create_app(Path(temp) / "api.db")) as client,
        ):
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/openapi.json").status_code, 200)
            request = {"id": "case", "text": "Card charge", "surface": "workspace"}
            a = client.post("/requests", json=request)
            self.assertEqual(a.json(), client.post("/requests", json=request).json())
            self.assertEqual(
                client.post("/requests", json={**request, "text": "other"}).status_code,
                409,
            )
            self.assertEqual(
                client.put(
                    "/requests/case/label", json={"gold": "billing"}
                ).status_code,
                200,
            )
            self.assertEqual(client.get("/requests/case?as_of=1").status_code, 404)
            self.assertEqual(
                client.post(
                    "/requests", json={**request, "surface": "unknown"}
                ).status_code,
                422,
            )
            self.assertEqual(client.get("/monitor?as_of=100").status_code, 422)
            self.assertEqual(
                client.post(
                    "/releases",
                    json={
                        "action": "promote",
                        "expected_epoch": 1,
                        "expected_seq": 1,
                        "reason": "old",
                    },
                ).status_code,
                409,
            )
