# CORLEONE DUO — État d’avancement du projet VeriClaim

> **Document de passation destiné à Salim**  
> Ce document résume le travail déjà réalisé sur le dépôt, les choix techniques retenus et les prochaines étapes. Il distingue les éléments effectivement configurés des éléments encore à implémenter.

## 1. Contexte du projet

**VeriClaim** est un prototype d’aide à la décision pour le traitement des dossiers de sinistres automobiles dans le cadre du **AXA HackShield Graduate Hackathon 2026 – Data & AI Challenge**.

Le système doit recevoir un dossier de sinistre, analyser plusieurs types de pièces (formulaires, images, devis ou documents), structurer les informations extraites, consulter les clauses du contrat d’assurance, détecter des incohérences et produire une décision explicable.

Les trois issues possibles sont :

- `covered` : le sinistre est couvert et peut être traité automatiquement ;
- `not_covered` : le sinistre ne relève pas des garanties du contrat ;
- `human_review` ou `fraud_review` : le dossier nécessite une vérification humaine en raison d’informations manquantes, ambiguës ou contradictoires.

Une suspicion ou un score de risque élevé ne constitue pas une preuve de fraude. Le système doit expliquer les signaux détectés et éviter toute accusation automatique.

## 2. Dépôt GitHub et organisation de l’équipe

- **Équipe :** CORLEONE DUO
- **Membres :** Yassir Bahraoui et Salim
- **Fork de l’équipe :** [HackShield-Graduate-Hackathon-2026-Data-AI-Challenge](https://github.com/Yes-sir404/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge)
- **Dépôt central (upstream) :** [BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge](https://github.com/BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge)
- **Branche de travail :** `BRANCH_CORLEONE-DUO`

Le travail doit être poussé sur le fork de l’équipe (`origin`), et non directement sur le dépôt central (`upstream`).

### Configuration Git déjà réalisée

Le dépôt a été cloné sous Windows dans :

```text
C:\Users\YES-SIR\projects\HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
```

Deux remotes sont configurés :

```text
origin    https://github.com/Yes-sir404/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
upstream  https://github.com/BendaoudHamza/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
```

La branche active est `BRANCH_CORLEONE-DUO`. Le dernier contrôle Git effectué indiquait :

```text
On branch BRANCH_CORLEONE-DUO
Your branch is up to date with 'origin/BRANCH_CORLEONE-DUO'.
nothing to commit, working tree clean
```

**Règle de travail :** faire les commits et les pushs sur `origin`, sur `BRANCH_CORLEONE-DUO`.

## 3. Compréhension des données fournies dans le starter kit

Le dépôt contient trois ressources de données à ne pas confondre.

### 3.1 `data/sample-claim/`

C’est un petit dossier synthétique de démonstration, utile pour démarrer rapidement le pipeline sans télécharger de dataset externe.

Il contient notamment :

- `claim.json` : les informations déclarées sur le sinistre ;
- des images SVG illustrant des dommages sur différentes zones du véhicule ;
- `repair-estimate.txt` : un devis de réparation synthétique ;
- `expected-evidence-store.json` : un exemple de structure d’EvidenceStore attendue.

### 3.2 `data/synthetic-dataset/`

Ce pack contient quatre scénarios d’assurance synthétiques ainsi que leurs polices, les clauses contractuelles et les résultats attendus :

- `claims.json` : déclarations des quatre sinistres ;
- `policies.json` : garanties, dates de validité et franchises ;
- `contracts/auto-policy-synthetic.md` : clauses C-01 à C-05 ;
- `expected-results.json` : résultats et routages attendus pour les tests de développement.

Les quatre cas à traiter sont :

| Cas | Situation | Résultat attendu |
|---|---|---|
| `CLM-SYN-001` | Collision couverte, dossier complet | Acceptation automatique, risque faible, clauses C-01 et C-05 |
| `CLM-SYN-002` | Collision déclarée, devis ou preuve de réparation manquant | Revue humaine, clause C-03 |
| `CLM-SYN-003` | Incohérences de date et de montant | Revue fraude, clauses C-01 et C-04 ; ne pas conclure automatiquement à une fraude |
| `CLM-SYN-004` | Panne mécanique exclue de la couverture disponible | Refus de couverture, risque faible, clause C-02 |

Ces quatre cas servent à vérifier le comportement fonctionnel du système. Ils ne constituent pas un dataset suffisamment grand pour entraîner sérieusement un modèle de fraude.

### 3.3 VehiDE

VehiDE est le dataset externe recommandé pour la partie **Computer Vision** : détection et/ou segmentation des dommages automobiles sur des images annotées.

Il sert à développer ou évaluer le composant d’analyse d’images. Il ne remplace pas les données d’assurance (déclarations, polices et clauses) et ne prouve pas à lui seul qu’un sinistre est frauduleux.

Le dépôt indique que le dataset doit être téléchargé localement et que les images ne doivent pas être ajoutées au dépôt Git. Il faut vérifier les conditions de licence applicables avant toute redistribution ou utilisation non couverte par la licence.

**Priorité retenue :** commencer avec `sample-claim/` et `synthetic-dataset/`. Le téléchargement de VehiDE vient après la mise en place d’un pipeline fonctionnel.

## 4. Environnement Python configuré avec `uv`

Le développement est effectué sous **Windows avec PowerShell**.

### Versions et dépendances vérifiées

- Python : `3.14.2`
- Pydantic : `2.14.4`
- Pytest : `9.2.0`
- Gestionnaire de projet et d’environnement : `uv`

Les commandes suivantes ont été exécutées avec succès :

```powershell
uv init --bare --python 3.14 --name vericlaim --description "AI-powered automobile insurance claims analysis prototype"
uv add "pydantic>=2.12,<3"
uv add --dev pytest
uv python pin 3.14
```

La commande `uv` a créé automatiquement l’environnement virtuel `.venv/` et le fichier `uv.lock`.

Les vérifications suivantes ont réussi :

```powershell
uv run python --version
uv run python -c "import pydantic, pytest; print('Pydantic:', pydantic.__version__); print('Pytest:', pytest.__version__)"
uv tree
```

Sorties vérifiées :

```text
Python 3.14.2
Pydantic: 2.14.4
Pytest: 9.2.0
```

### Fichiers de configuration créés ou modifiés

- `pyproject.toml` : métadonnées du projet et dépendances ;
- `uv.lock` : versions exactes résolues pour rendre l’environnement reproductible ;
- `.python-version` : version Python `3.14` utilisée par le projet ;
- `.gitignore` : ajout de `.venv/` pour ne pas versionner l’environnement virtuel.

La configuration actuelle de `pyproject.toml` comprend notamment :

```toml
[project]
name = "vericlaim"
version = "0.1.0"
description = "AI-powered automobile insurance claims analysis prototype"
requires-python = ">=3.14"
dependencies = [
    "pydantic>=2.12,<3",
]

[dependency-groups]
dev = [
    "pytest>=9.2.0",
]
```

**Convention d’équipe :** utiliser `uv add` pour ajouter une dépendance, `uv run` pour exécuter Python ou Pytest, et `uv sync` pour synchroniser l’environnement à partir des fichiers de configuration. Ne pas commiter `.venv/`, mais commiter `pyproject.toml`, `uv.lock` et `.python-version`.

## 5. Pourquoi Pydantic et les Data Models ?

Un **Data Model** définit la structure attendue d’une donnée : les champs obligatoires, leurs types et les contraintes qu’ils doivent respecter.

Pydantic est une bibliothèque Python qui permet de déclarer ces structures sous forme de classes et de valider les données reçues. Dans VeriClaim, les agents peuvent produire des résultats différents ; Pydantic permet de vérifier que ces résultats respectent un format commun avant leur utilisation par les étapes suivantes.

Pydantic n’est pas un modèle de Machine Learning : elle ne détecte pas les dommages sur une photo et ne prédit pas la fraude. Elle valide la structure et certaines contraintes des données produites par les autres composants.

## 6. Conception prévue pour l’`EvidenceStore`

Le fichier fourni par les organisateurs `contracts/evidence-store.schema.json` définit le contrat JSON de l’EvidenceStore. Il demande notamment :

- `claim_id` : identifiant du dossier ;
- `domain` : domaine (`auto`) ;
- `evidences` : liste des preuves structurées ;
- `fraud` : score et signaux de fraude ;
- `consistency` : état de cohérence et liste des problèmes.

Chaque preuve (`Evidence`) doit comporter un identifiant, un type de source, une description de l’information et un niveau de confiance. Le schéma autorise les types de source `form`, `image`, `pdf`, `audio` et `contract`.

### Modèles Pydantic proposés

Le premier module envisagé est `src/vericlaim/schemas/evidence.py`, avec les modèles suivants :

- `Evidence` : représente une preuve individuelle issue d’un formulaire, d’une image, d’un PDF, d’un audio ou d’un contrat ;
- `FraudAssessment` : contient un score de risque compris entre 0 et 1 et les signaux explicatifs ;
- `ConsistencyReport` : indique si les informations sont `consistent`, `ambiguous` ou `inconsistent`, avec les problèmes détectés ;
- `EvidenceStore` : rassemble les preuves, le risque de fraude et le rapport de cohérence d’un dossier.

Exemple de structure envisagée pour `Evidence` :

```python
class Evidence(BaseModel):
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: EvidenceSource
    source_ref: str = ""
    claim: str
    confidence: float = Field(ge=0.0, le=1.0)
    attributes: dict[str, Any] = Field(default_factory=dict)
```

`source_ref` indique l’emplacement d’origine de l’information, par exemple `claim.json#/incident/date`. `attributes` permet de conserver des données structurées supplémentaires, par exemple la zone du véhicule détectée ou le montant extrait d’un devis.

### Pourquoi les identifiants de preuve doivent être uniques

Deux preuves différentes ne doivent pas partager le même `evidence_id`. Sinon, lorsqu’une décision cite cet identifiant, il devient impossible de savoir précisément quelle preuve est référencée. Cela nuit à la traçabilité et peut conduire l’arbitre à utiliser une preuve ambiguë.

La règle d’unicité est une règle d’intégrité supplémentaire que nous prévoyons d’ajouter au niveau de `EvidenceStore`. Si une duplication survient, le système doit identifier et corriger/rejeter l’EvidenceStore concerné ou dédupliquer les éléments strictement identiques selon une règle documentée ; cela ne signifie pas qu’il faut automatiquement rejeter le dossier d’assurance entier.

## 7. Tests prévus avec Pytest

Des tests ont été proposés pour vérifier les comportements suivants :

1. un EvidenceStore conforme est accepté ;
2. une valeur `confidence` supérieure à 1 est rejetée ;
3. un `evidence_id` qui ne respecte pas le format `ev-...` est rejeté ;
4. deux preuves ayant le même identifiant sont rejetées par la règle d’unicité.

La commande prévue est :

```powershell
uv run pytest -v
```

**État exact :** l’environnement `pytest` est installé et importable. Les modèles `EvidenceStore` et les tests correspondants ont été discutés et proposés, mais leur création et l’exécution des quatre tests n’ont pas encore été confirmées dans le dépôt.

## 8. Architecture de travail envisagée

Le flux fonctionnel visé est le suivant :

1. **Validation des entrées** : vérifier la présence, le type et l’intégrité des fichiers.
2. **Extraction documentaire** : lire les formulaires et les devis pour extraire les dates, montants et informations utiles.
3. **Analyse d’images** : détecter les dommages et les zones concernées.
4. **EvidenceStore** : convertir les résultats des composants spécialisés en preuves structurées et validées.
5. **Analyse contractuelle / RAG** : récupérer les clauses pertinentes de la police et les citer.
6. **Analyse de cohérence et de fraude** : comparer les dates, les montants, les déclarations et les pièces disponibles.
7. **Arbitre de décision** : prendre une décision à partir des données validées de l’EvidenceStore et des références contractuelles nécessaires, sans lire directement les pièces brutes.
8. **Validation de sortie** : vérifier que les identifiants de preuves et les clauses cités existent et que la sortie respecte le format attendu.

Le coordinateur du pipeline doit rester déterministe : il décide des étapes, des reprises et des états d’erreur. Les modèles d’IA peuvent aider à extraire ou interpréter les informations, mais ils ne doivent pas remplacer les contrôles du système.

## 9. Prochaine étape de développement

La prochaine tâche est de finaliser et tester les modèles Pydantic de l’EvidenceStore, puis de vérifier leur compatibilité avec `contracts/evidence-store.schema.json`.

Arborescence de code envisagée :

```text
src/
└── vericlaim/
    ├── __init__.py
    └── schemas/
        ├── __init__.py
        └── evidence.py

tests/
└── test_evidence.py
```

Après validation de cette première couche, nous pourrons commencer l’ingestion du dossier `data/sample-claim/`, puis exécuter les quatre scénarios de `data/synthetic-dataset/`.

## 10. Commandes utiles pour Salim

Après avoir été ajouté comme collaborateur du fork et avoir accepté l’invitation GitHub :

```powershell
git clone https://github.com/Yes-sir404/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
git switch BRANCH_CORLEONE-DUO
uv sync
uv run python --version
uv tree
```

Pour vérifier la branche et l’état du dépôt :

```powershell
git branch --show-current
git status --short --branch
```

Salim doit travailler sur la branche commune `BRANCH_CORLEONE-DUO`, coordonner ses commits avec Yassir et éviter de pousser directement sur `main`.

---

**Résumé en une phrase :** le dépôt Git et l’environnement Python avec `uv` sont configurés ; la prochaine étape est de finaliser l’EvidenceStore Pydantic et ses tests avant de développer les composants d’extraction, de vision, d’analyse contractuelle et de décision.
