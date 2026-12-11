# Rapport de validation Sprint 4

Date : 10 décembre 2026.

## Tests réellement exécutés

| Périmètre | Résultat |
|---|---|
| Suite Python intégrée, MongoDB, sécurité, multimodal et quatre dossiers AXA | 146 réussis, 0 échoué, 1 avertissement Pydantic attendu |
| Lint Next.js | Réussi |
| Build Next.js | Réussi |
| Playwright initial, Google Chrome | 24 réussis, 4 timeouts desktop |
| Relance ciblée après suppression de Google Fonts, Chrome desktop, deux workers | 4 réussis en 28,9 s |
| Playwright final complet, Google Chrome, deux workers | 28 réussis sur 28 en 1,1 min |
| Smoke OpenAI Structured Outputs + embeddings | Réussi, coût estimé 0,00003574 USD |
| Pipeline CLM-SYN-001 avec RAG OpenAI réel | Réussi, coût fournisseur estimé 0,00002535 USD |

Aucun benchmark OpenAI massif n'a été lancé. Les appels OpenAI réels sont distingués des tests unitaires mockés et des agents déterministes locaux.

## OpenAI réel

- Structured Output : `gpt-6-luna`, schéma Pydantic validé, 100 tokens d'entrée et 13 tokens de sortie.
- Embeddings : `text-embedding-3-large` configuré localement ; C-01 et C-05 retrouvées.
- Pipeline intégré : décision `covered`, route `automatic`, montant 1 550 EUR, citations valides, `rag_fallback=false`.
- Les agents Formulaire, Document et Vision de CLM-SYN-001 ont utilisé leurs traitements locaux et déclaré un coût nul ; l'appel réel de ce pipeline concernait le RAG.

## Suite qualité historique

Le blocage antérieur de `IND-001` venait du lancement de l'environnement `.venv` sous `.codex` depuis un contexte sans autorisation, puis d'un environnement principal incomplet sans Pillow. Dans le worktree intégré et son environnement propre, `IND-001` réussit en 1,33 s.

La suite historique originale a ensuite terminé : 28 réussis, 1 xfailed, 25 signalés en échec. Dix-huit de ces échecs sont des `XPASS(strict)` : les tests marquent encore comme défauts attendus des anomalies désormais corrigées. Les sept autres conservent les anciennes attentes de sécurité ou d'API : routes 501, URI MongoDB visible, bypass du Citation Firewall, refus absolu du SVG et seulement quatre événements pour deux runs. Les baselines, labels et assertions n'ont pas été modifiés.

Une exécution séparée des runners scientifiques dans une copie temporaire, limitée à `evaluation/quality` et aux données synthétiques, n'a pas produit de sortie exploitable avant la fin du processus. Elle n'est pas comptée comme réussie et n'a pas retardé la publication.

## Artefact AXA

`results/example-decision.json` est régénéré par `scripts/generate_example_decision.py` à partir du moteur réel. Il contient CLM-SYN-001, `covered`, `automatic`, 1 550 EUR, C-01 et C-05, ainsi que l'association entre affirmation, preuves et clauses.
