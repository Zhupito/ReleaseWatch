import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from releasewatch.api import create_app
from releasewatch.replay import run, validate_paths, write_report


class RegressionTests(unittest.TestCase):
    def test_output_path_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "live"
            for suffix in ("", "-wal", "-journal", "-shm"):
                with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                    validate_paths(db, Path(str(db) + suffix))
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE t(n)")
            conn.close()
            with self.assertRaises(ValueError):
                validate_paths(None, db)
            out = db.with_suffix(".json")
            validate_paths(db, out)
            write_report(out, {"revision": 1})
            previous = out.read_bytes()
            with self.assertRaises(TypeError):
                write_report(out, object())
            self.assertEqual(previous, out.read_bytes())

    def test_history_uses_same_cutoff_as_monitor(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "history.db"
            run(db)
            with TestClient(create_app(db)) as client:
                for seq, count in [(1, 1), (55, 1), (56, 2), (92, 2), (93, 3)]:
                    rows = client.get("/releases", params={"as_of": seq}).json()
                    self.assertEqual(len(rows), count)
                    self.assertTrue(all(row["seq"] <= seq for row in rows))
                self.assertEqual(client.get("/releases?as_of=1000").status_code, 422)

    def test_existing_arbitrary_id_is_inspectable_and_labelable(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            TestClient(create_app(Path(folder) / "db")) as client,
        ):
            key = "department/a"
            body = {"id": key, "text": "Lost receipt", "surface": "workspace"}
            self.assertEqual(client.post("/requests", json=body).status_code, 200)
            self.assertEqual(
                client.put(
                    "/labels", params={"key": key}, json={"gold": "billing"}
                ).status_code,
                200,
            )
            self.assertEqual(
                client.get("/requests", params={"key": key}).json()["gold"], "billing"
            )
