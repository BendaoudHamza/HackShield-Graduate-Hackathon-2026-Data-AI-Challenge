# Checklist de rendu

Equipe reLU, projet VeriClaim, branche `BRANCH_reLU`. Rapport : [docs/report/VeriClaim-report-reLU.pdf](docs/report/VeriClaim-report-reLU.pdf)
(18 pages). Presentation : [docs/VeriClaim-slides.pptx](docs/VeriClaim-slides.pptx) + demo [docs/DEMO.md](docs/DEMO.md).

## A remettre

- [x] depot lisible avec instructions d'installation ;
  [README.md](README.md) (Quick start, Evaluation), rapport section 10 ; rejoue sur un clone propre (Python 3.12).
- [x] prototype executable sur au moins un dossier complet ;
  `vericlaim run` sur les 4 dossiers du kit -> `results/cases/<claim_id>/` (decision, evidence_store, trace, lettre) ;
  interface de revue : `streamlit run ui/app.py`.
- [x] schema ou contrat de l'EvidenceStore ;
  [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json), modele `vericlaim/models/evidence.py`
  (la sortie est validee contre le contrat), rapport section 3.
- [x] au moins une decision avec citations verifiables ;
  CLM-SYN-003 : `results/cases/CLM-SYN-003/decision.json` (cite `ev-*` et C-01, C-04), verifiable avec
  `vericlaim validate` ; arbitre aveugle : `vericlaim arbitrate` ; rapport section 5.
- [x] score de fraude et explication des signaux ;
  `vericlaim/fraud/aggregator.py`, champ `fraud` de chaque EvidenceStore (`signal_details` : signal, poids, contribution, preuves et clauses citees),
  rapport section 6.
- [x] cas d'erreur ou de revue humaine ;
  11 scenarios degrades dans `results/demo/` (scan 45 DPI, PDF tronque, PNG corrompu, injection, EXIF, photo
  reutilisee...), CLM-SYN-002 en revue humaine ; rapport section 7.
- [x] evaluation avec protocole et chiffres ;
  [eval/PROTOCOL.md](eval/PROTOCOL.md), resultats dans `results/eval/` (public4, dev, hidden, docpert, ablations,
  audit des citations), README section Evaluation, rapport section 8.
- [x] limites, cout, latence et risques ;
  rapport section 9 (0 EUR par dossier sans LLM, latence par dossier et par image, risques et limites),
  rapport section 12 (erreurs, defis, ameliorations).
- [x] presentation de 5 a 8 minutes ;
  [docs/VeriClaim-slides.pptx](docs/VeriClaim-slides.pptx) puis demo en direct selon [docs/DEMO.md](docs/DEMO.md).
- [x] aucune donnee personnelle ni secret dans le depot.
  Donnees synthetiques uniquement, pas de cle d'API (seul `.env.example` est suivi), pas d'image de dataset dans Git ;
  seules donnees personnelles : noms et e-mails de l'equipe en couverture du rapport, comme demande.

## Format de demonstration

Script detaille et minute : [docs/DEMO.md](docs/DEMO.md) (cas principal CLM-SYN-003).

1. Presenter le dossier entrant. -> DEMO.md etape 1 (formulaire, devis, illustration des degats).
2. Montrer les sorties des specialistes. -> DEMO.md etape 2.
3. Montrer l'EvidenceStore et les identifiants de preuves. -> DEMO.md etape 3.
4. Afficher la decision, les citations et le score de fraude. -> DEMO.md etape 4.
5. Executer un cas degrade et expliquer le comportement attendu. -> DEMO.md etape 5 (SCN-LOWDPI, puis
   `vericlaim run` en direct sur SCN-TRUNCATED : revue humaine, C-03).

## Questions de soutenance

Reponses detaillees : rapport, annexe A, et [docs/DEMO.md](docs/DEMO.md) (section « Questions likely after the demo »).

- Quelle partie est deterministe et quelle partie est probabiliste ?
- Comment empechez-vous l'arbitre d'utiliser une piece brute ?
- Comment detectez-vous une citation inventee ?
- Quels cas doivent obligatoirement etre transmis a un humain ?
- Qu'avez-vous mesure, et quelles erreurs restent non mesurees ?
