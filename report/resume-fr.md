# VeriClaim — Résumé exécutif

**Équipe : singularity**

| Membre | Email |
|---|---|
| ayoub bounader | bne.ayoub@gmail.com |
| ahmed bounadar | ahmedbounader.3@gmail.com |

## Objectif

Transformer un dossier de sinistre automobile en une décision **traçable et
explicable** : couvert, non couvert, ou revue humaine. Chaque conclusion cite un
identifiant de preuve existant et une clause du contrat ; une citation invalide fait
rejeter la décision.

## Fonctionnement

1. **Validation** du dossier (erreurs typées : entrée invalide, qualité insuffisante,
   extraction échouée). Le portail accepte un dossier déposé fichier par fichier ou un
   ZIP de dossiers ; les tailles, noms et chemins sont contrôlés avant lecture.
2. **Agents spécialistes** exécutés en parallèle : formulaire, devis (texte, PDF,
   **scan OCR**), images (dessins vectoriels et photos), **déclaration audio**
   (transcription Whisper locale).
3. **EvidenceStore** typé : chaque fait porte une confiance et sa source.
4. **Audit de cohérence** : dates, montants, zones, pièces obligatoires.
5. **RAG contractuel** : recherche BM25 des clauses, réordonnancement dense optionnel.
6. **Score de fraude** : six signaux pondérés et explicables (écart de montant,
   gravité incohérente, circonstances invérifiables, antériorité, retard de
   déclaration, zones contradictoires).
7. **Arbitre aveugle** : il ne voit que les preuves structurées ; le modèle de langage
   est optionnel et ne produit que la rédaction, contrôlée par le validateur de
   citations. Les règles déterministes décident la couverture et le routage.
8. **Sortie** : décision, routage, montant éligible, score et signaux de fraude,
   citations, confiance, projet de lettre, temps par étape. Le portail permet de
   télécharger la décision JSON, la lettre, les preuves CSV et un dossier d'audit ZIP.

## Résultats mesurés

| Mesure | Résultat |
|---|---|
| Cas officiels (CLM-SYN-001 à 004) | **4/4** décisions et routages attendus |
| Perturbations (pièce manquante, date hors police, image corrompue, montant falsifié, sortie modèle invalide, modèle indisponible, devis scanné, injection de consigne, sinistre hors domaine) | **9/9** comportements attendus |
| Tests automatisés | **229** |
| Décisions avec citation invalide | **0** ; taux de citations existantes 100 % |
| Fraude (4 cas) : précision / rappel / F1 | 1,00 / 1,00 / 1,00 (1 positif, 2 négatifs, 1 exclu) |
| Extraction devis : montant / date | 3/3 · 3/3 |
| Latence moyenne / p95 | 5,58 ms / 10,66 ms (hors ligne) |
| Coût par dossier | 0 EUR sans fournisseur |
| Photos réelles (VehiDE, 400 images de validation) | **modèle entraîné par l'équipe** (7 classes) : mAP50 0,314 · 304/400 (76,0 %) au seuil 0,15 ; modèle public 2 classes : 387/400 (96,8 %) ; 0/30 en zero-shot |

## Choix techniques

- **Le coordinateur est du code** : étapes, reprises et états d'erreur sont explicites.
- **Arbitre aveugle** : les pièces brutes ne sont jamais transmises à la décision ;
  un test supprime tous les fichiers et vérifie que la décision reste identique.
- **Validation des citations à trois niveaux** : existence, appui textuel, ancrage dans
  le contrat.
- **LLM optionnel** : OpenAI, Gemini, OpenCode, OpenRouter, Groq ou Mistral ; sans clé,
  le mode déterministe fonctionne à l'identique.
- **Audio optionnel** (faster-whisper base, CPU) pour les déclarations vocales.
- **OCR optionnel** (RapidOCR, CPU) pour les devis scannés et les PDF rendus page à page ;
  **détecteur de dommages entraîné par l'équipe** (YOLO11n 7 classes, VehiDE, CPU) et
  modèle public 2 classes en alternative, poids non versionnés.

## Limites

- Pas d'OCR multipage pour les PDF entièrement scannés (les images scannées sont
  prises en charge).
- Audio : français uniquement, démonstration sur une voix de synthèse (TTS), pas de
  véritable enregistrement client.
- Le score de fraude est un indice de revue, jamais une preuve.
- Le modèle public distingue deux classes (bosses, rayures) ; notre modèle 7 classes a un
  rappel modeste (76 % au seuil retenu) et aucun des deux ne localise les zones du véhicule.
- Jeu de référence restreint : les métriques de fraude démontrent le mécanisme, pas une
  généralisation statistique.
- API et portail locaux : téléversement accepté avec limites de taille et de chemins,
  mais pas d'authentification ni de politique de rétention.

## Reproduire

```bash
pip install -e ".[dev,ocr]"
vericlaim eval
vericlaim run data/sample-claim --out results/example-decision.json
vericlaim demo
```

Rapport complet : `report/vericlaim-report.pdf`. Code et tests : dépôt `singularity`,
branche `BRANCH_singularity`.
