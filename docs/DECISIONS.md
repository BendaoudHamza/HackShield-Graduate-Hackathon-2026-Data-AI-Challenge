# Choix techniques, règles et limites

## Déterministe vs probabiliste

| Composant | Nature |
|---|---|
| Orchestrateur, validation, cohérence, fraude, RAG (BM25), arbitre, vérification des citations, lettre | **Déterministe** (code) |
| Classification de document (XLM-RoBERTa) | Probabiliste, encadré par un validateur lexical déterministe |
| OCR (Tesseract) | Probabiliste |
| Détection de dommages (YOLOv8s-seg) et de pièces (YOLO11n-seg) | Probabiliste |

Aucun LLM ne décide des étapes. Un modèle ne peut jamais produire seul une décision : il écrit des preuves avec une confiance, l'arbitre applique des règles.

## Arbitre (ordre des règles, la première qui s'applique décide)

| # | Condition (lue dans l'EvidenceStore) | Sortie | Clauses |
|---|---|---|---|
| R0 | police introuvable | revue humaine | C-03 |
| R1 | type d'incident non couvert : `mechanical_failure` → refus ; autre type sans clause d'exclusion → revue humaine | not_covered / revue | C-02 / C-03 |
| R2 | sinistre hors période de validité | not_covered | C-01 |
| R3 | pièce manquante, devis illisible ou rejeté, toutes les photos inexploitables | revue humaine, risque *unknown* | C-03 |
| R4 | score fraude ≥ 0.50 ou statut `inconsistent` | revue fraude, pas d'accusation | C-01, C-04 |
| R5 | contradiction mineure, qualité douteuse, vue incohérente, aucun dommage visible | revue humaine | C-04 ou C-03 |
| R6 | sinon | covered, montant déclaré − franchise | C-01, C-05 |

Pour un refus (R1/R2), aucune indemnité n'est versée : le score de fraude n'est pas appliqué, les incohérences restent dans `informational_findings` pour audit. C'est un choix assumé (CLM-SYN-004 attend « risque faible ») ; il peut masquer un comportement suspect sur un dossier refusé.

## Score de fraude

`score = 1 − Π(1 − w_i)` sur les contradictions (noisy-OR), chaque signal porte ses `evidence_ids`.

| Signal | Poids |
|---|---|
| montant déclaré ≥ 1.5× devis (> 10 % : 0.20) | 0.45 |
| devis antérieur au sinistre | 0.45 |
| photos de véhicules différents (couleur) | 0.40 |
| gravité déclarée vs photos, zone déclarée/devis vs photos, dommage déclaré invisible | 0.20 |
| zone saisie par l'humain absente des photos | 0.15 |
| document non pertinent déposé comme devis | 0.15 |
| récit non vérifiable (« alleged », « overnight »), devis > 90 j | 0.05 |

Seuil de revue 0.50. Pièce manquante et mauvaise qualité **ne sont pas** des signaux (C-03). Les poids sont fixés à la main, **non appris** : il n'existe pas de données labellisées de fraude dans le kit. Faux positifs plausibles : devis refait après le sinistre avec une ancienne date, client qui arrondit le montant, véhicule photographié sous une lumière très différente.

## Classifieur de documents

1. Texte : PyMuPDF (PDF numérique) → si < 40 caractères, rendu 200 dpi + Tesseract (`fra+eng`) ; JPG/PNG → Tesseract.
2. `AyoubChLin/XLM-RoBERTa-CompanyDocs-v2`, `local_files_only=True`, 512 tokens.
3. Validateur automobile (lexique pondéré FR/EN, termes négatifs par catégorie : restaurant, banque, CV, académique, achats).

| Modèle | Contexte auto | Décision |
|---|---|---|
| — | catégorie négative forte et > score auto | rejected |
| `quote` ≥ 0.80 | fort (≥ 5 + indice de devis) | **accepted** |
| autre classe | fort | manual_review |
| `quote` ≥ 0.80 | faible (< 2) | rejected (devis non automobile) |
| autre classe | faible | rejected |
| reste / texte vide / modèle indisponible | | manual_review |

Constat mesuré : le modèle seul classe un devis carrosserie anglais en `work_order` (0.92) et un devis pare-brise en `shipping_order`. Il est entraîné sur des documents d'entreprise génériques ; c'est pourquoi le contexte automobile pèse autant et que les désaccords vont à un humain.

## Vision

- Localisation : recouvrement masque dommage ∩ masque pièce ≥ 20 %. Repli : heuristique vue + position (convention : sur une photo côté gauche, l'avant du véhicule est à gauche de l'image).
- Gravité : `rayure` minor/moderate ; `bosse` < 10 % de la pièce minor, < 30 % moderate, sinon severe ; trou, pièce manquante, phare, vitre ≥ moderate, severe > 15 %.
- Même véhicule : médiane Lab de la carrosserie par vue, écart à la médiane des autres > 25 → signal. **Limite mesurée** : 5 photos de 5 voitures grises/blanches/noires n'ont pas été détectées (la teinte ne sépare pas les véhicules achromatiques, la luminosité varie avec l'éclairage). Le contrôle de cohérence des vues (pièces avant dans la case « arrière ») a, lui, routé ce dossier en revue humaine. Piste : embeddings de ré-identification de véhicule.
- Fichiers SVG du kit : schémas synthétiques, lus par un parseur dédié (titre, description, zone rouge) et étiquetés « synthetic, not a photo ».

## Questions de soutenance

- **Empêcher l'arbitre d'utiliser une pièce brute** : `arbiter.py` n'importe rien qui fait des E/S ; il reçoit une copie JSON de l'EvidenceStore. Test : `open()` bloqué et pièces supprimées (`tests/test_arbiter_blind.py`, `eval`).
- **Détecter une citation inventée** : `citations.check` vérifie chaque id dans le store, chaque clause dans le contrat **et** parmi les clauses récupérées, et que chaque preuve utilisée porte l'attribut qu'elle est censée soutenir. Sinon la sortie est rejetée (`citation_invalid`) et le dossier va à un humain, la sortie rejetée reste visible.
- **Cas obligatoirement humains** : pièce manquante ou illisible, document non pertinent, police introuvable, type sans clause d'exclusion, contradictions, score ≥ 0.50, photos de mauvaise qualité ou incohérentes, aucune preuve visuelle, citation invalide, sortie non conforme au schéma.
- **Mesuré** : voir `results/eval/REPORT.md`. **Non mesuré** : précision/rappel de la détection de dommages et de la localisation sur photos réelles (pas de vérité terrain disponible ici), calibration de la gravité vs coûts, faux positifs du contrôle de vues sur de vrais dossiers, robustesse OCR sur des scans réels de mauvaise qualité, performance du score de fraude sur de vraies fraudes.

## Coût et latence

Coût marginal ≈ 0 (CPU local). Mesuré sur CPU (conteneur Linux) : ~90–130 ms par dossier SVG, ~175 ms par photo (dommages + pièces), ~90 ms par document hors OCR ; premier appel +3–6 s (chargement des modèles). Disque : ~1.16 Go de poids. RAM : pic mesuré 1.28 Go (processus Python, trois modèles chargés, une inférence de chaque).
