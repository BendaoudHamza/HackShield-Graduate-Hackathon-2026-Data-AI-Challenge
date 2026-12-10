# VeriClaim - Arbitrage traçable de sinistres automobiles
*HackShield Graduate Hackathon 2026 - Data & AI - Équipe **Ctrl+win** (Soumya LAAOUINA, Ilhame EL METTICHI)*

VeriClaim analyse un dossier de sinistre auto (formulaire, devis, image, police), applique des règles métier explicites (période de validité, exclusions, franchise), calcule un score de fraude explicable et produit une décision qui cite ses preuves. Les cas ambigus ou suspects sont envoyés à un humain.

**Principe : le code décide, le LLM rédige.** Décision, route et montant sont fixés par des règles déterministes. Le LLM ne voit que l'EvidenceStore, les clauses et le verdict, et rédige l'explication. Une citation inexistante est rejetée et le dossier passe en revue humaine.

## Installation et lancement rapide

**Windows** : double-cliquez sur `run_app.bat`
**Mac / Linux** : `bash run_app.sh`

Chaque script crée l'environnement virtuel, installe les dépendances (`requirements.txt`) et lance l'interface Streamlit.

### Installation manuelle (si le script ne fonctionne pas)
```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (source .venv/bin/activate sous Mac/Linux)
pip install -r requirements.txt
streamlit run app.py
```

Clé API (facultative) : copier `env.example` en `.env` et renseigner `GROQ_API_KEY`. Sans clé, le projet fonctionne avec une explication par gabarit ; seule l'analyse de vraies photos exige la clé. Ne jamais committer `.env`.

## Lancement
| Commande | Rôle |
| --- | --- |
| `streamlit run app.py` | Interface (analyse des dossiers, analyse d'image) |
| `python run.py` | Traite les 4 dossiers du défi et affiche les métriques |
| `python run.py CLM-SYN-001` | Un seul dossier |
| `python -m pytest -q` | 62 tests |
| `python eval/build_cases.py` puis `python eval/evaluate.py` | Évaluation sur 35 cas (`--llm` pour la version avec LLM) |

## Résultats (10 décembre 2026)
- 4 dossiers du défi : décision, route, risque et citations 4/4.
- 62 tests passent. Latence : environ 2 s par dossier avec LLM.
- Jeu de test propre (35 cas, `eval/`) : décision 31/35, aucune citation inventée, **rappel fraude 0,11** (point faible), 2 décisions automatiques fausses (EV-24, EV-28). Détails dans `eval/README.md` et le rapport.

## Structure
```text
src/vericlaim/   schemas, loader, agents (form, policy, document, image), rules,
                 fraud, garde_fou, arbiter, pipeline, orchestrator, validation, llm
app.py           interface Streamlit
run.py           exécution des 4 dossiers + métriques
tests/           62 tests
eval/            jeu de 35 cas, protocole et résultats
results/         evidence_store.json et decision.json de chaque dossier
data/            dossiers synthétiques fournis
docs/            rapport et présentation (PDF)
```
Documents du kit organisateur : `BRIEF.md`, `ARCHITECTURE.md`, `DATASETS.md`, `EVALUATION.md`, `SUBMISSION.md`.

## Limites
- Prototype : un humain valide toute décision sensible.
- Poids et seuils de fraude réglés à la main sur 4 cas, non calibrés.
- Un signal de fraude est un point à vérifier, jamais une preuve.
- Données synthétiques uniquement ; les images SVG sont lues via leurs annotations, la vision n'est pas évaluée.
- Les clauses du contrat sont retrouvées par identifiant (C-01 à C-05), sans recherche sémantique.