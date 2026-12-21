import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from releasewatch.service import Ledger


class ReleaseRaceTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(temp) / "journal.db"
        self.ledger = Ledger(self.path)

    def seed_pilot(self):
        import csv

        from releasewatch.models import ROOT

        with (ROOT / "data/incident.csv").open() as f:
            for row in csv.DictReader(f):
                if row["batch"].startswith("pilot"):
                    self.ledger.infer(row["id"], row["text"], row["surface"])
                    self.ledger.work_once()
                    self.ledger.label(row["id"], row["gold"])
        s = self.ledger.snapshot()
        self.ledger.transition("promote", s["epoch"], s["as_of"], "pilot passes")

    def test_release_flip_during_active_inference(self):
        self.seed_pilot()
        reached, resume = threading.Event(), threading.Event()
        predict = self.ledger.models.predict

        def stalled(version, text):
            if version == "candidate":
                reached.set()
                if not resume.wait(4):
                    raise TimeoutError("test synchronization")
            return predict(version, text)

        with (
            patch.object(self.ledger.models, "predict", side_effect=stalled),
            ThreadPoolExecutor(1) as pool,
        ):
            result = pool.submit(
                self.ledger.infer,
                "in-flight",
                "Our partner feed is stale",
                "connectors",
            )
            try:
                self.assertTrue(reached.wait(4))
                status = self.ledger.snapshot()
                self.ledger.transition(
                    "rollback", 2, status["as_of"], "operator intervention"
                )
            finally:
                resume.set()
            self.assertEqual(result.result()["served_version"], "stable")
            self.assertEqual(result.result()["epoch"], 3)

    def test_backlog_and_label_survive_epoch_boundary(self):
        self.seed_pilot()
        self.ledger.infer(
            "old-cohort", "Login works, yet our partner feed is stale", "connectors"
        )
        snapshot = self.ledger.snapshot()
        self.ledger.transition("rollback", 2, snapshot["as_of"], "pending feedback")
        restarted = Ledger(self.path)
        restarted.work_once()
        restarted.label("old-cohort", "integrations")
        r = restarted.inspect("old-cohort")
        self.assertEqual(
            (r["epoch"], r["active"], r["shadow_state"]), (2, "candidate", "complete")
        )
        self.assertEqual(r["predictions"]["stable"]["route"], "review")
        self.assertEqual(restarted.snapshot()["requests"], 0)
        self.assertEqual(restarted.snapshot(snapshot["as_of"]), snapshot)

    def test_writer_during_evidence_calculation_invalidates_decision(self):
        self.seed_pilot()
        before = self.ledger.snapshot()
        reached, resume = threading.Event(), threading.Event()
        compute = self.ledger.compute

        def paused(db, cutoff):
            reached.set()
            if not resume.wait(5):
                raise TimeoutError("concurrent writer stalled")
            return compute(db, cutoff)

        from releasewatch.service import Conflict

        with (
            patch.object(self.ledger, "compute", side_effect=paused),
            ThreadPoolExecutor(1) as pool,
        ):
            future = pool.submit(
                self.ledger.transition, "rollback", 2, before["as_of"], "operator"
            )
            try:
                self.assertTrue(reached.wait(4))
                self.ledger.infer("arrived-during-review", "Invoice", "workspace")
            finally:
                resume.set()
            with self.assertRaises(Conflict):
                future.result()
        self.assertEqual(len(self.ledger.history()), 2)
