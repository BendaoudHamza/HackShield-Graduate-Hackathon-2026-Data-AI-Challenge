# Hidden evaluation split v2 (synthetic, frozen)

Generated once by `python -m eval.generate_hidden --version v2` (seed 2027), **before** the
document extractor was changed after the v1 results (see `docs/eval-log.md` and
`docs/eval-protocol.md`). It is never used to tune anything.

Same scenario templates as v1 (70 claims, ids `HV2-NNN`), with more estimate layouts: the four
v1 layouts plus three families never used before:

- `table`: a table-like quote with `Total HT`, `TVA 20%` and `Total TTC` in a column, and a
  date written as `18 novembre 2026`;
- `en_garage`: an English garage quote (`Grand total: EUR 2,140.00`, `Date: 21 Nov 2026`);
- `fr_letter`: a short French letter with the date inside a sentence and `Net a payer : 1850 €`.

`expected.json` stores each estimate's ground truth (amount, date, zone, layout family).
All content is fictitious: no real person, vehicle, licence plate or address.
