# Décisions et écarts assumés

Ce document note les écarts assumés par rapport à la spécification d'intégration initiale, conformément à la règle « le repo gagne pour les formats d'entrée ».

## Formats d'entrée

- Les dossiers utilisent le format du kit de départ : `claim_id`, `policy_id`, `incident.date`, `incident.type`, `incident.description`, `estimated_amount_eur`, `attachments` (et les alias FR du jeu synthétique).
- Le schéma `EvidenceStore` du dépôt (`contracts/evidence-store.schema.json`) fait foi : `evidence_id`, `source_type`, `claim`, `confidence`, `source_ref`, `attributes`.
- La spec proposait un schéma `Evidence` différent (champ `field`, hash chaîné, etc.). Il n'a pas été appliqué pour ne pas casser les contrats et tests existants.

## Moteur de décision

- Le moteur est déterministe et sépare couverture et fraude, conformément à la spec.
- La logique formelle `TRUE/FALSE/UNKNOWN` par condition de police n'est pas exposée comme un type public. Les cas indéterminés sont traduits en `human_review` avec `error_state="needs_human_review"`.
- Aucun `not_covered` automatique n'est émis sans exclusion prouvée et clause `C-02` citée.
- Les poids de fraude sont des constantes de code et un score `0..1`, pas un fichier YAML `0..100`. Le score reste un index heuristique, jamais une probabilité.

## Injection de prompt

- Le texte du dossier est une donnée non fiable.
- Une injection détectée force au minimum `human_review` et ne peut pas modifier le type de dommage, le montant ou la décision.
- Les cas de benchmark correspondants ont été corrigés pour refléter cette règle (auparavant, deux cas attendaient une décision automatique malgré l'injection).

## Montants et multi-devis

- En cas de plusieurs devis positifs, le payout éligible utilise le **plus bas** montant positif moins la franchise, afin de ne jamais dépasser le coût documenté le plus conservateur.
- Un écart de plus de 25 % entre devis déclenche un signal de fraude et une revue, au lieu de choisir silencieusement le premier fichier.

## Évaluation

- Le protocole imposé reste les quatre dossiers de `data/synthetic-dataset/`.
- La suite de 38 perturbations est une suite de **non-régression synthétique** : ses labels ont été écrits avec les règles. Un score de 100 % est commenté comme tel et ne prouve pas une généralisation externe.
- Deux cas qui injectaient une confiance d'image simulée (`0.32`, `0.39`) ont été retirés : ils contournaient le vrai agent image. Les cas de qualité visuelle utilisent désormais de vrais fichiers (flou, minuscule, corrompu, zéro détection).
- Chaque rapport contient un bloc `metadata` : horodatage, commit Git, Python, plateforme, mode offline, provenance des labels.

## Reproductibilité

- Les dépendances directes sont épinglées dans `requirements.txt`.
- Les chemins du modèle et du rapport sont ancrés à la racine du dépôt, indépendamment du répertoire courant.
- Les tests s'exécutent depuis n'importe quel répertoire via `tests/conftest.py`.
- Le lanceur `run.py --offline` ne dépend d'aucun service externe.

## Sécurité et données

- Les uploads sont limités par nombre, taille et extension ; les noms sont translittérés, bornés et protégés contre les noms réservés Windows ; les chemins sont confinés.
- Les PDF de maintenance contenant des données personnelles ont été retirés du dépôt.
- Aucun secret, aucune clé API et aucune donnée client réelle ne sont inclus.

## Limites connues

- YOLOv8n reste limité sur photos réelles (mAP@0.5 `0.4222`).
- L'OCR scanné dépend de PaddleOCR et de modèles locaux.
- Le benchmark synthétique ne remplace pas un jeu de validation externe.
- Le système détecte des incohérences, il ne prouve pas l'authenticité des documents.
