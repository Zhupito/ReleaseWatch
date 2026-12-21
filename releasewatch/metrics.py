"""Paired release comparisons with explicit denominators and historical label visibility."""

import math
from collections import Counter

from .models import SURFACES, VERSIONS

POLICY = {
    "min_per_surface": 6,
    "min_label_coverage": 0.8,
    "max_extra_wrong_rate": 0.10,
    "min_review_reduction": 0.05,
    "drift_alert_bits": 0.08,
}


def distribution(rows):
    counts = Counter(r["surface"] for r in rows)
    return {s: counts[s] / len(rows) if rows else 0 for s in SURFACES}


def js_divergence(left, right):
    midpoint = {k: (left[k] + right[k]) / 2 for k in left}
    return sum(
        v * math.log2(v / midpoint[k]) / 2
        for dist in (left, right)
        for k, v in dist.items()
        if v
    )


def wrong(route, label):
    return route not in (label, "review")


def report(rows, reference, epoch, current, cutoff):
    matched = [r for r in rows if all(r["predictions"].get(v) for v in VERSIONS)]
    labeled = [r for r in matched if r["gold"] is not None]
    operational = {}
    for v in VERSIONS:
        preds = [r["predictions"][v] for r in rows if r["predictions"].get(v)]
        lat = sorted(p["latency_ms"] for p in preds)
        operational[v] = {
            "predictions": len(preds),
            "reviews": sum(p["route"] == "review" for p in preds),
            "p95_inference_ms": lat[math.ceil(0.95 * len(lat)) - 1] if lat else None,
        }
    slices = {}
    for surface in SURFACES:
        group = [r for r in rows if r["surface"] == surface]
        known = [r for r in labeled if r["surface"] == surface]
        n = len(known)
        counts = {
            v: sum(wrong(r["predictions"][v]["route"], r["gold"]) for r in known)
            for v in VERSIONS
        }
        # Missing labels might favor either version. For paired routes, enumerate all possible labels.
        possible_min, possible_max = (
            counts["candidate"] - counts["stable"],
            counts["candidate"] - counts["stable"],
        )
        for row in group:
            if row["gold"] is not None and all(
                row["predictions"].get(v) for v in VERSIONS
            ):
                continue
            preds = row["predictions"]
            if not all(preds.get(v) for v in VERSIONS):
                possible_min -= 1
                possible_max += 1
                continue
            outcomes = [
                int(wrong(preds["candidate"]["route"], y))
                - int(wrong(preds["stable"]["route"], y))
                for y in ("access", "billing", "exports", "integrations", "review")
            ]
            possible_min += min(outcomes)
            possible_max += max(outcomes)
        bounds = (
            [possible_min / len(group), possible_max / len(group)] if group else None
        )
        slices[surface] = {
            "extra_wrong_bounds": bounds,
            "requests": len(group),
            "paired_labels": n,
            "label_coverage": n / len(group) if group else None,
            "wrong": counts,
            "extra_wrong_rate": (counts["candidate"] - counts["stable"]) / n
            if n
            else None,
        }
    reduction = (
        (
            sum(
                (r["predictions"]["stable"]["route"] == "review")
                - (r["predictions"]["candidate"]["route"] == "review")
                for r in matched
            )
            / len(matched)
        )
        if matched
        else None
    )
    triggered = []
    insufficient = []
    for s, m in slices.items():
        if (
            m["paired_labels"] < POLICY["min_per_surface"]
            or (m["label_coverage"] or 0) < POLICY["min_label_coverage"]
        ):
            insufficient.append(s)
        elif m["extra_wrong_rate"] > POLICY["max_extra_wrong_rate"]:
            triggered.append(s)
    if triggered:
        decision = "rollback" if current == "candidate" else "block"
    elif (
        insufficient
        or len(rows) != len(matched)
        or reduction is None
        or reduction < POLICY["min_review_reduction"]
    ):
        decision = "hold"
    else:
        decision = "promote" if current == "stable" else "retain"
    mix = distribution(rows)
    drift = js_divergence(mix, distribution(reference)) if reference and rows else None
    extra = [
        r["id"]
        for r in labeled
        if wrong(r["predictions"]["candidate"]["route"], r["gold"])
        and not wrong(r["predictions"]["stable"]["route"], r["gold"])
    ]
    return {
        "as_of": cutoff,
        "epoch": epoch,
        "active": current,
        "requests": len(rows),
        "matched_predictions": len(matched),
        "labels_visible": len([r for r in rows if r["gold"] is not None]),
        "paired_labels": len(labeled),
        "shadow_pending": sum(r["shadow_state"] == "pending" for r in rows),
        "shadow_failed": sum(r["shadow_state"] == "failed" for r in rows),
        "operational": operational,
        "review_reduction": reduction,
        "surfaces": slices,
        "mix": mix,
        "reference_requests": len(reference),
        "mix_drift_bits": drift,
        "drift_alert": drift is not None and drift >= POLICY["drift_alert_bits"],
        "candidate_only_wrong_ids": extra,
        "insufficient_surfaces": insufficient,
        "violating_surfaces": triggered,
        "recommendation": decision,
        "policy": dict(POLICY),
    }
