# VeriClaim - rendu

## 1. Liste de contrôle (chaque point renvoie à sa preuve)

- [x] **Dépôt lisible avec instructions d'installation** - `README.md` (Installation, Exécution) ; dépendances dans `requirements.txt`.
- [x] **Prototype exécutable sur un dossier complet** - `python -m vericlaim demo` (dossier d'exemple + `CLM-SYN-001..004`) ; code dans `vericlaim/orchestrator.py`.
- [x] **Schéma de l'EvidenceStore** - `contracts/evidence-store.schema.json` (contrat de l'organisateur) et `vericlaim/schemas.py` (modèles Pydantic).
- [x] **Au moins une décision avec citations vérifiables** - `results/example-decision.json` (CLM-SYN-001, cite `C-01`, `C-05` et des identifiants de preuves) ; contrôlée par `vericlaim/validator.py` et `tests/test_traceability.py`.
- [x] **Score de fraude et explication des signaux** - `vericlaim/agents/fraud_agent.py` (signaux, poids, formule dans sa docstring) ; balayage de seuils, matrice de confusion et listes de faux positifs/négatifs dans `results/eval-test.json` ; histogramme dans `results/figures/fraud_score_hist.png`.
- [x] **Cas d'erreur et de revue humaine** - `CLM-SYN-002` (devis manquant), `CLM-SYN-003` (revue fraude), 140 exécutions perturbées dans `results/eval-perturbations.json`, `tests/test_robustness.py`.
- [x] **Évaluation avec protocole et chiffres** - `evaluation/` (générateur, perturbations, métriques, `run_eval.py`) ; `results/eval-dev.json`, `results/eval-test.json`, `results/eval-perturbations.json`, `results/eval-vision.json`, `results/figures/*.png`. Graine dev 20260301, graine test 20260302 ; seuil choisi sur le jeu de développement uniquement.
- [x] **Limites, coût, latence, risques** - `README.md`, sections Coût et latence et Limites ; champ `limits` de `results/eval-test.json`.
- [x] **Arbitre aveugle** - `vericlaim/arbiter.py` (fonction pure du store et des clauses) ; `tests/test_blind_arbiter.py`.
- [x] **Page de revue et tableau de bord (optionnel)** - `ui/streamlit_app.py`, `requirements-ui.txt` ; test `tests/test_ui_smoke.py`.
- [ ] **Présentation** - prévue lors de la soutenance.
- [x] **Aucune donnée personnelle ni secret** - données synthétiques uniquement (`data/`, `evaluation/`) ; `.env.example` ne contient aucune clé ; `.env` n'est pas versionné.
- [x] **Page de revue et tableau de bord (optionnel)** - `ui/streamlit_app.py`, `requirements-ui.txt` ; test `tests/test_ui_smoke.py` ; version déployée : [Ouvrir l'application](https://hackshield-graduate-hackathon-2026-data-ai-challenge-4cjy6qfay.streamlit.app/)

## 2. Reproduire la démonstration

Depuis la racine du dépôt, environnement virtuel activé (voir `README.md`).

1. **Dossier couvert (`CLM-SYN-001`)** : `python -m vericlaim run data/synthetic-dataset/claims.json --claim-id CLM-SYN-001 --out results/`. Le fichier `results/CLM-SYN-001.json` contient les identifiants de preuves, les clauses `C-01` et `C-05`, la décision `covered` / `automatic`, le risque faible et le montant éligible de 1550 EUR (devis de 1850 EUR moins franchise de 300 EUR). Le projet de lettre est dans `results/CLM-SYN-001.letter.txt`.
2. **Dossier ambigu et dossier suspect** : mêmes commandes avec `--claim-id CLM-SYN-002` (devis manquant : `undetermined` / `human_review`, clause `C-03`) et `--claim-id CLM-SYN-003` (contradictions : `fraud_review`, lettre neutre sans score ni accusation).
3. **Exécution dégradée** : supprimer ou corrompre un devis, ou consulter `results/eval-perturbations.json` ; la page Streamlit (`streamlit run ui/streamlit_app.py`, option « Degrade the dossier ») permet de le faire sur une copie temporaire.
4. **Chiffres et limites** : `results/eval-test.json`, `results/eval-perturbations.json`, `results/figures/`, et la section Limites du `README.md`.
5. **Arbitre aveugle** : `python -m pytest tests/test_blind_arbiter.py -q`.
6. **Citation inventée rejetée** :

```bash
python - <<'PY'
from vericlaim.orchestrator import Pipeline
from vericlaim import validator
r = Pipeline().run("data/synthetic-dataset/claims.json", "CLM-SYN-001")
d = r.decision
bad = d.model_copy(update={
    "citations": [*d.citations, "ev-fake-999"],
    "reasoning": [c.model_copy(update={"citations": [*c.citations, "ev-fake-999"]}) for c in d.reasoning],
})
print(validator.validate_decision(d, r.store, r.clauses))   # []  (valide)
for v in validator.validate_decision(bad, r.store, r.clauses): print("REJETE :", v)
PY
```

Résultat attendu : `[]` pour la décision réelle, puis un rejet indiquant que l'identifiant `ev-fake-999` n'est pas dans l'EvidenceStore. Dans le pipeline, un tel rejet devient `citation_invalid` et le dossier part en revue humaine.

## 3. Questions de soutenance

**1. Quelle partie est déterministe et quelle partie est probabiliste ?**
Tout est déterministe, sauf l'arbitre LLM optionnel (`vericlaim/llm_arbiter.py`) et le détecteur de dommages entraîné, utilisé sur de vraies photos (`vericlaim/agents/image_agent.py`). L'orchestration, l'intake, les règles d'extraction, les contrôles de cohérence, les signaux de fraude, l'arbitre à règles, le validateur et la lettre sont du code ordinaire. Par défaut, le pipeline n'a besoin ni d'un modèle ni d'un réseau.

**2. Comment empêchez-vous l'arbitre d'utiliser une pièce brute ?**
`arbiter.arbitrate(store, clauses)` ne prend que l'EvidenceStore et les clauses. Le module n'importe que `vericlaim.schemas` et des utilitaires de la bibliothèque standard, sans lecture de fichier. `tests/test_blind_arbiter.py` le vérifie, notamment en exécutant l'arbitre avec l'accès aux fichiers désactivé et à partir d'un store reconstruit depuis du JSON. L'enveloppe LLM construit son prompt uniquement à partir du store sérialisé, des clauses et du schéma `Decision`.

**3. Comment détectez-vous une citation inventée ?**
`validator.validate_decision` n'accepte que les identifiants présents dans le store ou dans les clauses applicables, et vérifie aussi que chaque conclusion cite des preuves du bon type (par exemple, une conclusion `covered` exige `C-01`, un montant et une date). Une décision qui échoue est remplacée par une décision sûre `undetermined` / `human_review` marquée `citation_invalid`. Démontré par l'extrait ci-dessus et par `tests/test_traceability.py`.

**4. Quels cas doivent obligatoirement être transmis à un humain ?**
Une entrée invalide, une preuve requise manquante ou inutilisable, un risque de fraude moyen ou élevé, un statut de cohérence autre que « consistent », un problème d'intégrité (par exemple un texte ressemblant à une instruction dans un fichier), une confiance dérivée sous le seuil, tout état d'erreur ouvert, et tout rejet du validateur. L'étude de perturbations montre que ces cas finissent en `human_review` et jamais en acceptation automatique.

**5. Qu'avez-vous mesuré, et qu'est-ce qui reste non mesuré ?**
Mesuré sur données synthétiques : exactitude de la décision, du routage et du niveau de risque, taux de citations valides, correspondance exacte de l'extraction, précision et rappel de la fraude à un seuil choisi sur le jeu de développement, latence par étape, coût (nul pour les règles) et 140 exécutions perturbées ; le détecteur a sa propre évaluation dans `results/eval-vision.json`. Non mesuré : de vraies photos de bout en bout, de vrais clients et des textes non scénarisés, la prévalence et l'étalonnage réels de la fraude, le coût et la latence de l'arbitre LLM, et les refus pour sinistre hors période (aucun scénario de ce type dans le banc d'essai). Comme les données et les règles ont les mêmes auteurs, les scores parfaits montrent la cohérence avec notre propre conception, pas la précision en conditions réelles.