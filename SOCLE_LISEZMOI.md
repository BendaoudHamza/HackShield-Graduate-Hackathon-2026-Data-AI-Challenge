# Socle VeriClaim - mode d'emploi

## Installation (a la racine du fork)
```bash
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q              # attendu : 18 passed
```

## Contenu
| Fichier | Role |
|---|---|
| `src/vericlaim/schemas.py` | Modeles Pydantic : Claim, Policy, Clause, Evidence, EvidenceStore, RuleResult, Decision. **Contrat commun, fige apres le premier push.** |
| `src/vericlaim/loader.py` | Charge claims, polices, contrat (decoupe par clause C-xx), resultats attendus, resout les pieces jointes |
| `src/vericlaim/evidence_store.py` | Sauvegarde/lecture du store, verification des citations (`validate_citations`, `check_citations`) |
| `src/vericlaim/interfaces.py` | Signatures que chaque personne doit fournir (voir le tableau en tete du fichier) |
| `tests/test_socle.py` | 18 tests : schema JSON du starter, 4 cas, clauses, citations inventees rejetees |

## Regles
- Le store est construit et valide **par le code**. Un LLM propose, le code controle puis ajoute.
- `load_expected()` (les corrections) sert **uniquement** a l'evaluation, jamais dans le pipeline.
- Le dossier `data/sample-claim/claim.json` a un format different de `claims.json` (police imbriquee, pieces en objets) : le socle gere le format de `data/synthetic-dataset/`, celui des 4 cas.

## Premier commit
```bash
git add src tests pytest.ini requirements.txt SOCLE_LISEZMOI.md
git status                       # verifier : aucun .env dans la liste
git commit -m "Add shared foundation: schemas, loader, evidence store, citation check"
git push
```
