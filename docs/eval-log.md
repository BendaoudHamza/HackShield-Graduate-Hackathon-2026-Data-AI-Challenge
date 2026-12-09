# Evaluation log

Every rule change made after hidden-split results were seen, and every generator fix, is
logged here (protocol: `docs/eval-protocol.md`). Each entry gives the date, what changed, the
reason, and the hidden scores before and after.

| Date | Change | Reason | Hidden all-fields match before → after |
|---|---|---|---|
| 2026-12-09 | Hidden split v1 generated (seed 2026, 70 claims); first evaluation run. | Initial baseline. No rule changed. | n/a → 95.7% |
| 2026-12-09 | **Evaluation v1 frozen** in `results/eval_v1/`. `data/hidden-eval/` is never modified again. | Start of iteration round 2 (option 3 in the protocol). | 95.7% (v1, original extractor) |
| 2026-12-09 | **Hidden split v2** generated (seed 2027, 70 claims, `data/hidden-eval-v2/`) **before** any extractor change, with 3 new estimate layout families. The pipeline was not run on it before the change below. | Provide an independent test of the extractor change. | n/a |
| 2026-12-09 | **Document extractor change** (`vericlaim/agents/document.py`), made **after seeing the v1 results** (3 v1 failures, `covered_unusual_estimate_layout`). Amount: ranked total labels (net a payer, total TTC, grand total, amount due, montant total / total amount, a regler, total), pre-tax and subtotal lines excluded, last amount on the line, currency before or after, FR/EN number formats. Date: a date on a line labelled "date", otherwise the only date in the document; ISO, dd/mm/yyyy, dd.mm.yyyy, French and English month names. Still returns no amount, and so `extraction_failed`, when no labelled total exists. Zone and reference extraction unchanged. References used: the dev estimate, the 3 v1 unusual documents and the format list in the instructions; no v2 file was opened. No decision rule changed. | v1 showed that labels without a colon-and-EUR pattern were missed. Caveat: the same person wrote the v2 layouts and the extractor, so v2 is independent of tuning-by-observation but not of builder knowledge. | v1 with the new extractor is **not independent** (partly tuned on); see `results/metrics.md` for v1-new and v2 |
| 2026-12-09 | Generator fix: the `fr_alt` estimate layout writes `Devis no:` instead of `Devis n°:`; split regenerated with the same seed and frozen (v2). | Keep generated attachments ASCII like the provided sample data. Values, labels and scenarios are unchanged; no pipeline rule changed. | 95.7% → 95.7% |
