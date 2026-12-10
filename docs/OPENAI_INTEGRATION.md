# Intégration OpenAI — Sprint 3

État : implémentée derrière un adaptateur asynchrone, sans modification du contrat public API 1.1.0. La clé est lue uniquement depuis `OPENAI_API_KEY` et encapsulée par `SecretStr`. La base URL est volontairement limitée à `https://api.openai.com/v1`.

## Routage retenu

| Capacité | Modèle par défaut | Justification |
|---|---|---|
| Extraction structurée simple | `gpt-6-luna` | coût minimal, Structured Outputs |
| Synthèse contractuelle et décision courante | `gpt-6.2-sol` | compromis qualité/coût |
| Analyse visuelle | `gpt-6.1-terra` | modèle rapide spécialisé en raisonnement visuel |
| Escalade complexe explicite | `gpt-6.2-astra` | capacité maximale, jamais utilisé par défaut |
| Embeddings RAG | `text-embedding-3-small` | coût réduit ; `text-embedding-3-large` reste configurable |
| Transcription de fichier | `gpt-transcribe` | modèle recommandé pour une nouvelle intégration |
| Diarisation | `gpt-4o-transcribe-diarize` | option explicite seulement ; modèle déprécié au 26 février 2027 |
| Modération texte/image | `omni-moderation-latest` | endpoint gratuit ; l’audio n’est pas pris en charge |

Tarifs Standard vérifiés le 10 décembre 2026, en USD par million de tokens : Astra `8/40`, Sol `2/10`, Terra `1/5`, Luna `0,10/0,50` pour entrée/sortie. Embeddings : Small `0,02`, Large `0,13`. `gpt-transcribe` : estimation officielle `0,0045 USD/minute`. Les tarifs sont centralisés dans `backend/providers/openai/costs.py` et doivent être révisés lors de tout changement de modèle ou de tier.

## Garde-fous

- timeout global de 30 secondes ;
- deux retries SDK au maximum, uniquement sur les erreurs réseau ou HTTP réessayables ;
- limite de sortie à 1 200 tokens ;
- budget prévisionnel puis coût réel contrôlés par appel ;
- cache LRU en mémoire, borné à 256 embeddings, pour éviter les appels identiques au sein du processus ;
- `store=False` pour les réponses structurées ;
- aucune pièce brute, clé ou prompt n’est écrit dans les logs ;
- Structured Outputs utilise directement les modèles Pydantic et rejette une sortie non parsée ;
- l’arbitre reçoit toujours uniquement `ArbiterInput`, jamais les pièces ou un accès MongoDB.

## RAG hybride

`backend/rag/hybrid.py` fusionne le classement BM25 existant et le classement par similarité cosinus des embeddings avec Reciprocal Rank Fusion. Les clauses et leurs `source_ref` restent la source de vérité ; l’embedding ne remplace ni les citations ni le Citation Firewall.

## Smoke test contrôlé

Le script ci-dessous effectue deux appels bornés : une sortie structurée `gpt-6-luna` `{status: "ok"}` limitée à 32 tokens, puis un batch d’embeddings pour les cinq clauses. Il affiche seulement les modèles, identifiants de clauses, compteurs et coûts, jamais la clé ni le contenu brut. Le smoke du 10 décembre 2026 a coûté environ `0,00003574 USD` avec `text-embedding-3-large` configuré localement.

```powershell
.\.venv\Scripts\python.exe scripts\openai_smoke_test.py
```

Les benchmarks, tests en lots et comparaisons multi-modèles restent exclus sans autorisation explicite.
