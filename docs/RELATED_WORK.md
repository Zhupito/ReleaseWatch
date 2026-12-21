# Related systems and data provenance

ReleaseWatch is a compact example of established model-operations practices rather than a claim of a unique deployment approach. Related reference systems include:

- [Seldon Deploy documentation](https://deploy.seldon.io/_/downloads/en/v1.2/pdf/) — shadow and mirrored inference concepts.
- [Seldon distribution monitoring](https://deploy.seldon.io/en/v2.3/contents/demos/seldon-core-v2/distributions-monitoring/index.html) — monitoring changes in request distributions.
- [AWS MLOps checklist](https://docs.aws.amazon.com/pdfs/prescriptive-guidance/latest/mlops-checklist/mlops-checklist.pdf) — operational release and rollback practices.

ReleaseWatch focuses on three connected concerns: preserving the order of predictions and delayed labels, expressing the possible error difference while labels are missing, and retaining the evidence checkpoint used for release decisions.

## Training data and license

The 80 synthetic training messages originate from the MIT-licensed Switchdesk project (copyright 2026 Switchdesk contributors). They are included under the accompanying license notice in [`../data/SWITCHDESK-LICENSE`](../data/SWITCHDESK-LICENSE).

ReleaseWatch exports its own portable model bundle from these training rows. Both releases use the same trained weights. The stable automatic-routing threshold is 0.56; the candidate threshold is 0.31. ReleaseWatch is a separate application and does not use or modify a Switchdesk database.

The incident inputs are separate from the training rows and were designed to exercise a favorable pilot, a shifted traffic mix, delayed feedback, and a rollback. They are demonstration fixtures, not a representative production sample.
