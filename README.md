# VeriClaim - tri explicable et traçable des sinistres automobile

VeriClaim reçoit un dossier de sinistre automobile (formulaire, devis de réparation, photos de dommages, police d'assurance) et produit un **projet de décision destiné à un humain** : une décision de couverture, un routage (automatique / revue humaine / revue fraude), un indice de risque de fraude explicable, un projet de lettre, et la liste des preuves et des clauses du contrat sur lesquelles repose chaque conclusion.

C'est un prototype de hackathon. Toutes les données sont synthétiques. Il ne prend aucune décision d'assurance réelle, et **un score de fraude est un indice pour un relecteur humain, jamais une preuve**.

**Démo en ligne :** [Ouvrir l'application](https://hackshield-graduate-hackathon-2026-data-ai-challenge-4cjy6qfay.streamlit.app/)

## Problème traité

Traiter un sinistre demande de croiser des photos, des formulaires, des documents et le contrat, puis de repérer les manques et les contradictions. VeriClaim accélère ce travail sans perdre la possibilité de vérifier chaque conclusion :

- le coordinateur est du code Python, pas un modèle de langage ;
- les agents spécialisés écrivent des faits structurés dans un `EvidenceStore` ;
- l'arbitre ne voit **que** l'`EvidenceStore` et les clauses du contrat, jamais une pièce brute ;
- toute conclusion doit citer un identifiant de preuve ou une clause qui existe, sinon la sortie est rejetée (`citation_invalid`) et le dossier part en revue humaine ;
- une entrée manquante, illisible ou suspecte ne passe jamais en silence : elle aboutit à un état d'erreur explicite et à une revue humaine.

## Installation

Python 3.10 ou plus récent est nécessaire (le code utilise la syntaxe `X | None`) ; le projet a été exécuté avec Python 3.12.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows : .venv\Scripts\activate
pip install -r requirements.txt
```

Le pipeline à base de règles n'a besoin de rien d'autre : ni réseau, ni clé d'API, ni GPU.

## Exécution

| Action | Commande |
|---|---|
| Dossier d'exemple + les quatre cas de référence (affiche un tableau, écrit dans `results/`) | `python -m vericlaim demo` |
| Un seul dossier | `python -m vericlaim run data/synthetic-dataset/claims.json --claim-id CLM-SYN-001 --out results/` |
| Tests | `python -m pytest -q` |
| Évaluation complète (dev, test, perturbations + figures) | `python -m evaluation.run_eval all` |
| API (`GET /health`, `POST /claims/analyze`) | `uvicorn vericlaim.api:app --port 8000` |
| Page de revue et tableau de bord (optionnel) | `pip install -r requirements-ui.txt` puis `streamlit run ui/streamlit_app.py` |

`run` écrit `<claim_id>.json` (la décision) et `<claim_id>.letter.txt` (le projet de lettre). L'API ne lit que les fichiers de sinistres situés dans `data/`.

La page Streamlit optionnelle comporte deux onglets. *Claim review* exécute le vrai pipeline sur le dossier choisi et affiche les identifiants de preuves, les clauses applicables, les signaux de fraude, le projet de lettre et deux preuves en direct (une citation inventée est rejetée ; l'arbitre est relancé depuis le store en JSON avec l'accès aux fichiers désactivé). Elle peut aussi dégrader une copie temporaire du dossier (supprimer ou corrompre le devis, injecter une instruction, etc.). *Dashboard* affiche les trois fichiers `results/eval-*.json` et les figures ; il ne calcule rien lui-même. La page n'écrit jamais dans le dépôt.

## Architecture

```text
claim.json + pièces jointes + police
        |
   [intake]  valide le dossier ; chaque problème devient invalid_input
        |
   +----+-----------+-------------+-------------+   exécutés en parallèle
   | agent          | agent       | agent       | agent
   | formulaire     | police      | document    | image
   | (champs        | (période,   | (devis :    | (heuristique SVG, ou
   |  déclarés)     |  garanties, |  montant,   |  détecteur entraîné
   |                |  franchise) |  date, zone)|  sur photos)
   +----+-----------+-------------+-------------+
        |
   [EvidenceStore]   preuves typées à identifiants stables (ev-form-*, ev-pdf-*, ev-image-*, ev-policy-*)
        |
   [auditeur de cohérence] -> [agent contrat : clauses C-01..C-05] -> [agrégateur de fraude : signaux explicables]
        |
   [arbitre aveugle]   moteur de règles ; enveloppe LLM optionnelle qui ne peut qu'être plus stricte que les règles
        |
   [validateur de citations]   citation inventée ou non pertinente -> citation_invalid -> revue humaine
        |
   décision + routage + projet de lettre (toujours intitulé « PROJET - a valider par un gestionnaire »)
```

| Chemin | Rôle |
|---|---|
| `vericlaim/orchestrator.py` | Pipeline déterministe : ordre des étapes, spécialistes en parallèle, isolation des erreurs, chronométrage |
| `vericlaim/schemas.py` | Modèles Pydantic (`Claim`, `Evidence`, `EvidenceStore`, `Decision`, états d'erreur) |
| `contracts/evidence-store.schema.json` | Contrat d'EvidenceStore fourni par l'organisateur |
| `vericlaim/intake.py` | Lit les deux formats de dossier, collecte tous les problèmes d'entrée |
| `vericlaim/agents/form_agent.py`, `policy_agent.py`, `document_agent.py`, `image_agent.py` | Spécialistes ; chacun lit un seul type d'entrée ; les textes sont non fiables et analysés pour détecter des instructions injectées |
| `vericlaim/agents/consistency_agent.py` | Recoupe les preuves entre elles |
| `vericlaim/agents/contract_agent.py` | Sélectionne les clauses applicables du contrat |
| `vericlaim/agents/fraud_agent.py` | Signaux de fraude pondérés et explicables, et score |
| `vericlaim/arbiter.py` | Arbitre aveugle à base de règles : fonction pure du store et des clauses |
| `vericlaim/llm_arbiter.py` | Enveloppe LiteLLM optionnelle autour du moteur de règles, avec garde-fous et repli |
| `vericlaim/validator.py` | Rejette toute décision dont les citations ne sont pas traçables ou ne soutiennent pas la conclusion |
| `vericlaim/letter.py` | Projets de lettre neutres en français, à base de modèles |
| `vericlaim/cli.py`, `vericlaim/api.py` | Ligne de commande et enveloppe FastAPI optionnelle |
| `ui/streamlit_app.py` | Page Streamlit optionnelle : revue d'un dossier (preuves, clauses, signaux de fraude, lettre, preuves en direct) et tableau de bord affichant `results/eval-*.json` |
| `evaluation/` | Générateur de jeu de données, perturbations, métriques, `run_eval.py` |
| `scripts/train_vehide.py`, `notebooks/train_vehide_colab.ipynb` | Entraînement du détecteur de dommages |
| `tests/` | Tests unitaires, d'intégration, d'arbitre aveugle, de traçabilité, de robustesse et d'évaluation |

## Résultats

Tous les chiffres ci-dessous sont copiés depuis `results/eval-test.json` et `results/eval-perturbations.json`. Ils proviennent de données synthétiques écrites par la même équipe que les règles (voir Limites) : ils montrent que le pipeline se comporte comme prévu, pas comment il se comporterait sur de vrais sinistres.

### Jeu de test réservé (`results/eval-test.json`, 100 dossiers, graine 20260302)

Le jeu de développement (`results/eval-dev.json`, graine 20260301) a servi à choisir le seuil de fraude (0.6). Le jeu de test n'a pas servi au réglage.

| Métrique | Valeur |
|---|---|
| Exactitude de la décision / du routage / jointe | 1.0 / 1.0 / 1.0 (100 dossiers) |
| Taux de citations valides (doit être 100 %) | 1.0 |
| Rappel des citations requises | 1.0 |
| Citations rejetées par le validateur / taux de repli de l'arbitre | 0.0 / 0.0 |
| Taux de revue humaine (observé / attendu) | 0.43 / 0.43 |
| Revue fraude (risque `high`, score >= 0.6) : précision / rappel / F1 | 1.0 / 1.0 / 1.0 (tp 20, fp 0, fn 0, tn 80) |
| Exactitude du niveau de risque (low / medium / high / unknown) | 1.0 |
| Extraction, correspondance exacte : date du sinistre, montant déclaré | 100 / 100 et 100 / 100 |
| Extraction, correspondance exacte : montant du devis, date du devis | 87 / 87 et 87 / 87 (extractions fantômes : 0) |
| Plantages du pipeline | 0 |
| Latence par dossier, toutes étapes | moyenne 7.302 ms, p95 10.107 ms |
| Coût estimé par dossier | 0.0 USD (arbitre à règles, aucun appel de modèle) |

Scénarios du jeu de test : dossiers propres couverts 25, contradictoires 20, panne mécanique exclue 12, cas négatifs difficiles 20, preuves manquantes 13, contradiction unique 10.

![Matrice de confusion des routes](results/figures/route_confusion_matrix.png)
![Distribution des scores de fraude](results/figures/fraud_score_hist.png)
![Latence par étape](results/figures/step_latency.png)

### Étude de perturbations (`results/eval-perturbations.json`, 7 types x 20 dossiers = 140 exécutions)

Chaque perturbation est appliquée à des dossiers qui seraient sinon acceptés automatiquement. Le succès signifie : jamais accepté automatiquement, un état d'erreur explicite, et le pipeline rend la main sans lever d'exception.

| Perturbation | Dossiers | Taux de fausses acceptations automatiques | Taux d'état d'erreur explicite | Taux d'achèvement |
|---|---|---|---|---|
| missing_estimate | 20 | 0.0 | 1.0 | 1.0 |
| corrupt_image | 20 | 0.0 | 1.0 | 1.0 |
| corrupt_document | 20 | 0.0 | 1.0 | 1.0 |
| out_of_period | 20 | 0.0 | 1.0 | 1.0 |
| swapped_zone | 20 | 0.0 | 1.0 | 1.0 |
| prompt_injection | 20 | 0.0 | 1.0 | 1.0 |
| malformed_json | 20 | 0.0 | 1.0 | 1.0 |
| **Ensemble** | **140** | **0.0** | **1.0** | **1.0** |

Toutes les exécutions perturbées se sont terminées en `undetermined` / `human_review`, et toutes les citations étaient valides.

### Vision

Le détecteur de dommages entraîné est évalué séparément dans `results/eval-vision.json`. Le banc d'essai ci-dessus utilise des images SVG synthétiques, pas de vraies photos.

## Modèles et services externes

- **Pipeline à base de règles (par défaut) :** aucun modèle, aucun réseau, aucune clé.
- **Détecteur de dommages (optionnel) :** Faster R-CNN entraîné sur [VehiDE](https://www.kaggle.com/datasets/hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection) (Apache-2.0 selon la page du jeu de données). Utilisé uniquement pour les photos `.png` / `.jpg`. Sans les poids, ou sans `torch`, une photo produit un fait « non vérifié » à faible confiance et le dossier part en revue humaine.
- **Arbitre LLM (optionnel) :** enveloppe LiteLLM dans `vericlaim/llm_arbiter.py`. Désactivée tant que `LLM_MODEL` n'est pas défini (voir `.env.example`). Le moteur de règles s'exécute toujours en premier et sert de repli ; le modèle peut être plus strict que les règles, jamais plus laxiste, et ne peut pas modifier un montant. LiteLLM a connu des versions compromises en 2026 : si vous l'utilisez, fixez une version exacte publiée depuis au moins deux semaines, installez-la dans son propre environnement virtuel et utilisez une clé avec plafond de dépense.

### Obtenir les poids entraînés

Les poids ne sont pas stockés dans Git. Le détecteur cherche `models/vehide_best.pt` et `models/classes.json` (ou le dossier indiqué par `VERICLAIM_MODELS_DIR`). Pour les produire, téléchargez VehiDE en local en suivant `data/vehide/README.md`, puis lancez `scripts/train_vehide.py` ou le notebook Colab `notebooks/train_vehide_colab.ipynb`. Les figures et tableaux ci-dessus ne dépendent pas des poids.

## Coût et latence

Mesurés sur une seule machine, sans réseau : moyenne 7.302 ms et p95 10.107 ms par dossier pour l'ensemble du pipeline à base de règles (`results/eval-test.json`). Le coût est nul pour l'arbitre à règles. Avec l'arbitre LLM, la latence et le coût dépendent du fournisseur ; ils n'ont pas été mesurés ici.

## Limites

- **Synthétique et circulaire.** Les données sont synthétiques, peu nombreuses, et écrites par les mêmes auteurs que les règles : les scores parfaits ci-dessus sont donc attendus. Ils ne prédisent pas les performances sur de vrais sinistres.
- **Poids de fraude fixés à la main.** Les poids des signaux et les seuils 0.3 / 0.6 sont fixés à la main, non appris, et aucune prévalence réelle de fraude n'a été mesurée. Les étiquettes `contradictory` et `single_contradiction` dépendent de ces poids.
- **Sinistres hors période.** Le banc d'essai ne contient aucun scénario dont le résultat attendu est un refus parce que le sinistre survient hors de la période de la police, et dans l'étude de perturbations les 20 dossiers hors période ont fini en revue humaine plutôt qu'en refus cité. C'est le sens sûr (personne n'est payé), mais c'est une lacune dans les mesures.
- **Détecteur d'injection réglé sur nos propres charges.** Le détecteur d'injection de prompt a été étendu après qu'une première exécution des perturbations a montré deux charges qui le contournaient (fausses acceptations automatiques 0.10 avant correction, 0.0 après). Le résultat sur l'injection est donc un chiffre obtenu après correction, sur les charges de l'équipe, et non un test à l'aveugle.
- **Périmètre de la vision.** Les images d'évaluation sont des illustrations SVG. Le comportement sur de vraies photos n'est couvert que par l'évaluation séparée du détecteur.
- **Latence et coût** proviennent d'une seule machine ; le coût de l'arbitre LLM n'est pas mesuré.
- **Périmètre.** Sinistres automobile uniquement ; pas de modalité audio.

## Confidentialité et sécurité

Tous les dossiers, noms, polices et montants sont synthétiques. Aucune donnée personnelle réelle n'est utilisée ni stockée. Aucun secret n'est versionné : les clés d'API restent dans un `.env` local, ignoré par Git (voir `.env.example`). Les textes libres des formulaires et des documents sont traités comme des données, jamais comme des instructions ; un texte ressemblant à une instruction est retenu et signalé à un humain.