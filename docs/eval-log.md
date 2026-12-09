# Evaluation log

Every rule change made after hidden-split results were seen, and every generator fix, is
logged here (protocol: `docs/eval-protocol.md`). Each entry gives the date, what changed, the
reason, and the hidden scores before and after.

| Date | Change | Reason | Hidden all-fields match before → after |
|---|---|---|---|
| 2026-12-09 | Hidden split v1 generated (seed 2026, 70 claims); first evaluation run. | Initial baseline. No rule changed. | n/a → 95.7% |
| 2026-12-09 | Generator fix: the `fr_alt` estimate layout writes `Devis no:` instead of `Devis n°:`; split regenerated with the same seed and frozen (v2). | Keep generated attachments ASCII like the provided sample data. Values, labels and scenarios are unchanged; no pipeline rule changed. | 95.7% → 95.7% |
