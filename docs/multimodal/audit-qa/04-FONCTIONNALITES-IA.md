# 4. Audit des fonctionnalités d'IA

Question posée : les résultats affichés viennent-ils réellement des traitements ? Chaque brique a été exécutée sur de vrais fichiers, par l'API d'audit (`/multimodal/analyze/*` et `/claims/{id}/process`).

| Brique | Implémentation réelle | Vérification faite | Traçabilité | Limites |
|---|---|---|---|---|
| **Vision** | OpenCV (détection de zone endommagée) + VLM OpenAI `gpt-6.2-sol`, 3 votes avec règle d'unanimité pour le côté ; SVG nettoyé puis rasterisé | `photo-dommage.svg` → succès, preuve `ev-image-dommage-damage` | `source_ref` = fichier + région ; vote `3/3` conservé | côté non affirmé sans unanimité ; benchmark VehiDE résumé (agrégats seulement) |
| **OCR / document** | texte, PDF texte (pypdf) et scans (RapidOCR local), puis extraction des champs métier par règles | `devis-demo-scanne.pdf` → succès, 5 preuves : montant, date, référence, véhicule, zones | `source_ref` = `fichier#page/ligne` ; confiance OCR conservée | zones fusionnées sans espaces sur un scan (A7) ; pas de secours LLM si `OPENAI_MODEL_FAST` est absent |
| **Audio** | Whisper (`whisper-1`, `verbose_json`) → segments horodatés → date et montant extraits | `declaration-vocale.wav` → succès, 3 preuves (transcription, date, montant) | `source_ref` = `fichier#t=début,fin` | transcription et extraction seulement ; **aucune** détection d'émotion, de stress ou de mensonge |
| **Multi-agents** | LangGraph à 5 nœuds en chaîne ; les 4 agents spécialisés tournent en parallèle (`asyncio.gather`) | 4 agents par dossier ; 5 traitements concurrents → 1 seul exécuté | événements `pending`, `started`, puis `completed`, `skipped` ou `failed` par agent et par run | orchestration déterministe, sans planification autonome (AR-10) ; pas de délai global par agent (AR-6) |
| **EvidenceStore** | preuves validées (schéma officiel, validateurs), relations `supports` et `contradicts` | citations des 4 dossiers résolues à 100 % ; relation `contradicts` sur SYN-003 | collection `evidence_stores` (une par dossier) + `evidence_relations` (par run) | relations de tous les runs renvoyées ensemble (QA-04) |
| **Fraude** | règles expliquées (`backend/fraud/rules.py`) : devis antérieur au sinistre, écart de montant… | SYN-003 : 95 %, 2 signaux ; variante à 9 800 € : 50 % | chaque signal cite ses preuves | indicateur d'orientation, **jamais** une fraude établie (formulation vérifiée par test) |
| **Décision** | arbitre déterministe qui ne lit que des preuves validées + pare-feu de citations | 4 sur 4 conformes ; 3 variantes → décisions différentes | `DecisionResult.citations` et `assertions` ; lettre générée depuis la décision | en cas de citation invalide, le dossier part en revue humaine, sans décision automatique |

## Conservation des résultats
- `agent_results` : un document par agent et par run (statut, preuves, métriques, modèle, erreurs).
- `agent_runs` : mode (`real`, `synthetic` ou `fallback`) et coût estimé.
- Les caches VLM et Whisper sont indexés par SHA-256 du fichier : une même image n'est payée qu'une fois.

## Conclusion
Aucun résultat affiché n'est codé en dur dans l'interface. La recherche de valeurs comme « 1550 » dans `frontend/src` et `backend` (hors tests) ne trouve rien. L'Evaluation Lab réexécute le graphe. Les labs passent par les mêmes agents que le traitement des dossiers.
