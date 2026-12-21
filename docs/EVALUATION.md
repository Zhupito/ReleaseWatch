# How to read the evidence

**Review reduction** is (stable reviews − candidate reviews) / number of matched requests. A wrong handoff is an automatic route to a team different from the reviewer label. A review is not a wrong automatic handoff. Tracking review reduction alongside harm prevents an always-review model from appearing universally preferable.

**Extra wrong rate** on a surface is (candidate wrong − stable wrong) / paired labeled requests on that surface. At event 92 the connector value is (11 − 3) / 12 = 66.7 percentage points. The paired comparison accounts for three tickets that both versions misrouted. The stable model would still need improvement after rollback.

**Missing-label bounds.** For each unlabeled ticket, try every allowed true label, including “review”. Calculate the minimum and maximum candidate-minus-stable wrong count consistent with its two predictions. Sum those extremes with the known differences, then divide by *all requests on the surface*. A missing prediction gets the conservative interval [−1,1]. The bounds describe these specific requests; they are not confidence intervals on future traffic. No assumption about random label arrival is needed. With four labels at event 84, the range is [4/12,9/12]. A release operator could reasonably roll back manually already.

**Drift.** Jensen–Shannon divergence in bits compares the current surface distribution with the 18-request pilot. The pilot had six connector requests and 12 workspace requests. The incident had 12 connector requests and no workspace requests. Divergence is about 0.459 bits. This is a shift in *traffic mix*. Its value cannot establish that the classifier made an error.

**Latency.** The table reports nearest-rank p95 time spent in each successful inference call, excluding HTTP, queueing and journal writes. These tiny samples on one local machine do not establish a service latency objective. Each new replay measures latency again. Receipt hashes can therefore differ across replay databases, while a historical read of the same journal must match its saved receipt exactly.

## Explicit demo policy

- At least six paired labels and 80% coverage per surface for promotion.
- Both predictions available for every request, at least five percentage points fewer reviews, and no sufficiently supported surface with more than ten percentage points additional wrong handoffs.
- A sufficiently supported violating surface blocks promotion or recommends rollback even if another surface has insufficient evidence.
- Alert on traffic-mix divergence of at least 0.08 bits. This signal is informational and never triggers deployment changes by itself.
- Operator rollback remains available with fewer labels. The gate does not automatically act on worst-case bounds.

These are illustrative thresholds for a small fixture, not validated business thresholds. Comparing only observed labels can be biased. The dashboard presents label coverage, matched counts and full-cohort bounds for that reason.

## Data and release versions

The two releases use a shared TF-IDF/logistic-regression model trained on 80 synthetic Switchdesk tickets. The candidate changes one configuration value: its abstention threshold. All 31 incident messages are separate from the training set (18 pilot + 12 shifted + 1 probe). The labels and wording were chosen to demonstrate an incident, including a favorable pilot. This is a deterministic integration scenario, not an unbiased estimate of generalization. The JSON fixture stores the labels for reproduction. Only explicit feedback events make them visible in monitoring.

Tests verify the portable scorer against a freshly fitted scikit-learn model, stable decisions under retries, shadow failure isolation, expired ownership, receipt reconstruction, concurrent promotion and exhaustive missing-label bounds on a small case. The project includes Windows/Linux CI definitions; published workflow results must be checked after pushing. Local Docker and Windows behavior should be verified in the target environment.
