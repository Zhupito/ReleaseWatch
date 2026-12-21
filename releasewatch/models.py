"""Immutable, portable inference bundles for the two Switchdesk routing releases."""

import csv
import hashlib
import itertools
import json
import math
import re
import time
from collections import Counter
from pathlib import Path

import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[1]
TEAMS = ("access", "billing", "exports", "integrations")
SURFACES = ("workspace", "connectors")
VERSIONS = ("stable", "candidate")
TOKEN = re.compile(r"(?u)\b\w\w+\b")


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def build():
    path = ROOT / "data/training.csv"
    with path.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
    matrix = vectorizer.fit_transform(r["text"] for r in rows)
    lr = LogisticRegression(C=6, max_iter=500, random_state=17).fit(
        matrix, [r["team"] for r in rows]
    )
    weights = {
        "schema": 1,
        "sklearn": sklearn.__version__,
        "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "vocabulary": vectorizer.vocabulary_,
        "idf": vectorizer.idf_.tolist(),
        "teams": lr.classes_.tolist(),
        "coef": lr.coef_.tolist(),
        "intercept": lr.intercept_.tolist(),
    }
    return {
        "weights": weights,
        "weights_sha256": digest(weights),
        "cutoffs": {"stable": 0.56, "candidate": 0.31},
    }


class Registry:
    def __init__(self, path=ROOT / "data/models.json"):
        data = json.loads(path.read_text())
        if (
            data["weights_sha256"] != digest(data["weights"])
            or data["weights"]["schema"] != 1
        ):
            raise ValueError("Model bundle integrity check failed.")
        self.weights = data["weights"]
        self.cutoffs = data["cutoffs"]
        self.manifests = {
            v: {
                "version": v,
                "weight_hash": data["weights_sha256"],
                "cutoff": self.cutoffs[v],
                "inference_schema": 1,
            }
            for v in VERSIONS
        }
        self.fingerprint = digest(self.manifests)

    def predict(self, version, text):
        start = time.perf_counter_ns()
        tokens = TOKEN.findall(text.lower())
        terms = Counter(
            tokens + [" ".join(pair) for pair in itertools.pairwise(tokens)]
        )
        w = self.weights
        features = {}
        for term, n in terms.items():
            idx = w["vocabulary"].get(term)
            if idx is not None:
                features[idx] = (1 + math.log(n)) * w["idf"][idx]
        norm = math.sqrt(sum(v * v for v in features.values())) or 1
        logits = [
            b + sum(row[i] * v / norm for i, v in features.items())
            for row, b in zip(w["coef"], w["intercept"])
        ]
        best = logits.index(max(logits))
        score = 1 / sum(math.exp(x - logits[best]) for x in logits)
        team = w["teams"][best]
        return {
            "route": team if score >= self.cutoffs[version] else "review",
            "suggestion": team,
            "score": score,
            "latency_ms": (time.perf_counter_ns() - start) / 1e6,
        }


if __name__ == "__main__":
    (ROOT / "data/models.json").write_text(
        json.dumps(build(), sort_keys=True) + "\n", encoding="utf-8"
    )
