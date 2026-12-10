# Citation support audit

The citation validator checks that every cited id exists. This audit checks **support**: does the cited evidence and
clause text actually back the statement it is attached to? 20 cases, selected by a fixed rule before reading any output
(`eval/citation_audit.py`, seed 20261212): public4 4, dev 5, hidden 8, docpert 3, one case per (scenario,
perturbation) group.

`sheet.csv` has one row per reason of the decision (43 rows). For each row, read `statement`, then `evidence_cited`
and `clauses_cited`, and write in `support_A` (member A) and `support_B` (member B, without looking at A's column):

| Grade | Meaning |
|---|---|
| `yes` | every fact in the statement is stated by the cited evidence, and the cited clause is the one that applies |
| `partly` | the statement is right, but one fact is not in the cited evidence, or a cited item is irrelevant |
| `no` | the cited evidence or clause does not back the statement, or contradicts it |

Use `note` for anything that is not `yes`. Then:

```bash
python -m eval.citation_audit --summarise results/eval/citation_audit/sheet.csv
```

writes `sheet.summary.json` (support rate per reviewer, agreement, rows where A and B disagree). Disagreements are
discussed and the outcome written in `note`; the grades themselves are not changed afterwards.

**Status (2026-12-10).** Graded by one reviewer only (member A, from an assisted first reading): 31 of 43 `yes`, 12
`partly`, 0 `no`. The second reviewer did not grade before the deadline, so `support_B` is empty and no agreement is
reported. Results and the four `partly` patterns: `eval/PROTOCOL.md` section 7.

Regenerating the sheet needs the per-case outputs of each run (the hidden ones are not committed; see
`eval/PROTOCOL.md` section 6 to regenerate the hidden split and run it).
