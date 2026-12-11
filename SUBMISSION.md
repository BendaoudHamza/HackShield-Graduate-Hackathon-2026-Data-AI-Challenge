# Checklist de rendu — VeriClaim (équipe **singularity**)

Branche : `BRANCH_singularity` · Dépôt : `bneayoub/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge`
Équipe : ayoub bounader (bne.ayoub@gmail.com) · ahmed bounadar (ahmed.bounadar@centrale-casablanca.ma)
Toutes les données du projet sont synthétiques.

## A remettre

- [x] **Dépôt lisible avec instructions d'installation** — `README.md` (installation, extras
  `[vision]`, `[ocr]`, `[audio]`, `[demo]`), `Makefile` (`make install`, `make run`),
  `Dockerfile`/`compose.yaml` et `pyproject.toml`.
- [x] **Prototype exécutable sur au moins un dossier complet** —
  `vericlaim run data/sample-claim --out /tmp/decision.json`, portail
  `make run` ou `docker compose up`, API `vericlaim serve` ou `make api`.
- [x] **Schéma ou contrat de l'EvidenceStore** — `contracts/evidence-store.schema.json`
  et modèles Pydantic dans `src/vericlaim/contracts/evidence.py`.
- [x] **Au moins une décision avec citations vérifiables** —
  `results/example-decision.json` (couvert, 1 550 EUR, citations `ev-*` et `C-01`/`C-05`)
  et onglet **Preuves** du portail.
- [x] **Score de fraude et explication des signaux** — `results/METRICS.md`, onglet
  **Fraude**, et `src/vericlaim/fraud/` (6 signaux pondérés, seuil de revue 0,60).
- [x] **Cas d'erreur ou de revue humaine** — `CLM-SYN-002` (revue humaine, devis manquant),
  `CLM-SYN-003` (revue fraude, contradictions), 9 perturbations dans
  `python scripts/run_e2e_checks.py`.
- [x] **Évaluation avec protocole et chiffres** — `report/vericlaim-report.pdf` (§6–§11),
  `results/METRICS.md`, `results/benchmark-40.md`, `docs/vision-error-analysis.md`,
  `python scripts/run_e2e_checks.py`, `pytest -q` (229 tests).
- [x] **Limites, coût, latence et risques** — rapport §11 : latence moyenne 5,58 ms /
  p95 10,66 ms hors ligne, coût 0 EUR sans fournisseur, limites OCR/audio/photos,
  absence d'authentification et de données réelles.
- [x] **Présentation de 5 à 8 minutes** — `report/vericlaim-slides.pdf` (12 slides) et
  `docs/demo-script.md` (script de 7 minutes + réponses aux questions du jury).
- [x] **Aucune donnée personnelle ni secret dans le dépôt** — données synthétiques,
  `.env` ignoré, poids et datasets volumineux ignorés ; contrôle de conformité effectué
  le 11/12/2026 (pas de `.env`, pas de secret, pas de fichier > 5 Mo dans Git).

## Format de démonstration (5–8 min)

1. **Présenter le dossier entrant** — `data/sample-claim/` : formulaire, trois dessins de
   dommages, devis. Version audio : `data/sample-voice-claim/`.
2. **Montrer les sorties des spécialistes** — portail → **Preuves** : identifiants,
   sources, confiances, conclusions (formulaire, contrat, images, PDF, audio).
3. **Montrer l'EvidenceStore et les identifiants** — mêmes lignes `ev-*` ; l'arbitre ne
   reçoit que ce store, jamais les fichiers bruts.
4. **Afficher la décision, les citations et le score de fraude** — en-tête
   `covered / automatic`, 1 550 EUR, 0,05, confiance 0,90 ; onglets **Fraude** et
   **Cohérence** ; boutons de téléchargement JSON / lettre / CSV / dossier complet.
5. **Exécuter un cas dégradé** — mode **Démonstration** → `CLM-SYN-001` +
   `missing_estimate` → `human_review` ; ou `amount_tampered` → `fraud_review` avec la
   contradiction 9 800 vs 1 850 EUR (81 %).
6. **Option produit** — mode **Déposer un dossier** : télécharger le ZIP d'exemple,
   le redéposer, analyser, télécharger la décision ; mode **Évaluation** pour les
   métriques ; mode **File de revue** pour la décision du gestionnaire.

## Questions de soutenance — réponses courtes

**Quelle partie est déterministe et quelle partie est probabiliste ?**
Déterministes : orchestration, validation, règles de couverture/routage, calcul du
montant éligible, agrégation des 6 signaux de fraude, validateur de citations, modèle de
lettre. Probabilistes : extraction d'images/OCR/ASR, reranking dense optionnel et, si un
fournisseur est configuré, la rédaction de l'arbitre. L'arbitre LLM est optionnel : une
sortie invalide est rejetée et un fallback déterministe produit la décision.

**Comment empêchez-vous l'arbitre d'utiliser une pièce brute ?**
Le coordinateur construit un `EvidenceStore` typé ; l'arbitre ne reçoit que ce store.
`tests/test_arbiter_blind.py` vérifie ce contrat.

**Comment détectez-vous une citation inventée ?**
`CitationValidator` vérifie chaque `evidence_id` contre le store et chaque clause contre
le registre ; une décision avec citation invalide est rejetée, puis régénérée ou
remplacée par le fallback. Métrique : 0 décision avec citation invalide sur les cas
officiels et le benchmark.

**Quels cas doivent obligatoirement être transmis à un humain ?**
Pièce essentielle manquante, contradiction matérielle, risque de fraude élevé,
confiance insuffisante, sortie de modèle invalide, sinistre hors domaine ou hors
période. Voir `CLM-SYN-002`, `CLM-SYN-003` et les 9 perturbations.

**Qu'avez-vous mesuré, et quelles erreurs restent non mesurées ?**
Mesuré : 4 cas officiels (4/4), 9 perturbations (9/9), 40 dossiers générés (40/40,
0 paiement automatique non sûr), 400 images VehiDE (modèle maison mAP50 0,314 ; 76 % de
détection au seuil 0,15 ; modèle public 97,8 % au seuil 0,15), latence, coût, ASR, OCR.
Non mesuré : faux positifs sur photos propres (VehiDE n'a pas de classe « propre »),
audio réel (la démo est une voix de synthèse), labels de fraude réels, charge de
production et authentification.

## Limites assumées

- Photos : le détecteur maison a un rappel modeste et ne localise pas les zones ; le
  modèle public 2 classes est meilleur en détection mais ne distingue que bosses et
  rayures.
- Audio : français uniquement, démo TTS synthétique, pas de vérification du locuteur.
- OCR : les PDF multi-pages entièrement scannés sont rendus page par page ; les cas
  dégradés restent visibles comme `extraction_failed`.
- Sécurité : prototype local, sans authentification ni rétention ; l'API d'upload
  applique des limites de taille, de nombre de fichiers et refuse les traversées de
  chemins et les liens symboliques.
- Le score de fraude est un indice de revue, jamais une preuve ni une accusation.
