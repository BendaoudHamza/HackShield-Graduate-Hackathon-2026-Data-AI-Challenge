# Audit QA indépendant : VeriClaim AI, DeepVision (rapport final HackShield)

- **Auditrice** : Ibtissam Iraoui (QA, sécurité, contre-expertise).
- **Date** : 11/12/2026.
- **Version auditée** : `integration/deepvision` @ `2039a68`.
- **Environnement** : MongoDB isolé (conteneur dédié, port 27018, base `deepvision_audit`) et dossier d'upload temporaire. Aucune base active touchée, aucun import réel, aucune donnée supprimée.

## Livrables

| # | Livrable | Fichier |
|---|---|---|
| 1 | Rapport d'audit architectural | [01-ARCHITECTURE.md](01-ARCHITECTURE.md) |
| 2 | Matrice de tests des 10 interfaces | [02-MATRICE-INTERFACES.md](02-MATRICE-INTERFACES.md) |
| 3 | Validation des 4 dossiers | [03-VALIDATION-DOSSIERS.md](03-VALIDATION-DOSSIERS.md) |
| 4 | Rapport sur les fonctionnalités d'IA | [04-FONCTIONNALITES-IA.md](04-FONCTIONNALITES-IA.md) |
| 5 | Rapport de sécurité | [05-SECURITE.md](05-SECURITE.md) |
| 6 | Anomalies (gravité et reproduction) | [06-ANOMALIES.md](06-ANOMALIES.md) |
| 7 | Contre-expertise des corrections de Codex | [07-CONTRE-EXPERTISE-CODEX.md](07-CONTRE-EXPERTISE-CODEX.md) |
| 8 | Préparation HackShield (ce document) | ci-dessous |
| — | Scénarios de concurrence rejouables | [scripts/concurrency_audit.py](scripts/concurrency_audit.py), [scripts/concurrency_results.json](scripts/concurrency_results.json) |

## Résumé
- **Ce qui est solide** :
  - les 4 dossiers sont conformes à 100 %, et les décisions réagissent aux données (3 variantes testées) ;
  - les citations sont toujours résolues dans l'EvidenceStore ;
  - les pièces sont vérifiées (signature, SHA-256, chemin confiné), les SVG rasterisés ;
  - le verrou de traitement tient : 5 traitements simultanés → 1 seul exécuté ;
  - suites de tests : 165 tests backend, 58 Playwright.
- **Ce qui casse sous concurrence ou après un incident** : 11 des 13 scénarios révèlent une anomalie. Les 3 plus graves :
  - les doublons d'upload (8 copies → 40 preuves) ;
  - le dossier bloqué en `processing` après un crash ;
  - la revue humaine sans contrôle d'état (dossier fantôme, 4 décisions concurrentes acceptées).
- **Corrigé pendant l'audit (périmètre Ibtissam, frontend)** :
  - faille CSRF sur le proxy de revue ;
  - liens en double dans le graphe après un retraitement.

  Ces deux correctifs sont couverts par 2 nouveaux tests Playwright.
- **Codex** : aucune correction n'est publiée à ce jour ; les critères d'acceptation sont prêts (livrable 7).

## Matrice des fonctionnalités validées

| Fonctionnalité | Statut | Preuve |
|---|---|---|
| Déclaration et upload multimodal (PDF, scan, SVG, WAV) | ✅ (⚠️ doublons QA-01) | dossier téléversé couvert à 1 550 €, 4 agents en succès |
| Vision (OpenCV + VLM, unanimité) | ✅ | lab et dossiers, preuve citée |
| OCR et document | ✅ | scan → 5 preuves, confiance 98 % |
| Audio horodaté | ✅ | 3 preuves `#t=` |
| Orchestration LangGraph | ✅ | 4 agents par dossier, événements par run |
| EvidenceStore, relations, contradictions | ✅ (⚠️ historique des runs, QA-04) | `contradicts` sur SYN-003 |
| Signaux de fraude expliqués | ✅ | SYN-003 à 95 %, jamais présenté comme une fraude confirmée |
| Décision déterministe et pare-feu de citations | ✅ | 100 % ; variantes cohérentes |
| Revue humaine | ⚠️ | jeton côté serveur et CSRF corrigé ; contrôles d'état manquants (QA-03) |
| Lettre de décision | ✅ | générée à partir de la décision |
| Evaluation Lab | ✅ | recalculé en direct |
| Robustesse et concurrence | ❌ | QA-01 à QA-06 |

## Scénarios de démonstration (8 minutes)
1. **Dashboard** (30 s) : les 11 briques et leur état réel.
2. **SYN-001** (1 min 30) : décision couverte de 1 550 € ; graphe des preuves ; clic sur `ev-pdf-estimate-amount` pour montrer sa source dans le devis ; page Décision avec 5 citations sur 5 vérifiées.
3. **SYN-003** (1 min 30) : revue fraude ; lien rouge `contredit` ; deux signaux qui citent leurs preuves. Dire : « c'est un indicateur, pas une accusation ».
4. **Déclaration en direct** (2 min) : devis, photo et message vocal ; 4 agents ; preuve audio horodatée ; décision.
5. **Revue humaine** (1 min) : file d'attente ; demande de pièces ; le jeton reste côté serveur.
6. **Evaluation Lab** (1 min) : 100 % recalculé en direct ; OCR et VehiDE.
7. **Honnêteté** (30 s) : montrer ce que l'audit a trouvé et ce qui reste à corriger, avec la liste QA.

Préparation : vider la base de démo, relancer `/process` une fois sur les 4 dossiers (pour chauffer les caches), et garder une capture de chaque écran en secours.

## Questions difficiles du jury et réponses fondées sur le code

1. **« Vos agents sont-ils vraiment autonomes ? »**
   Non, et c'est voulu. Le graphe LangGraph est une chaîne de 5 nœuds (`orchestration/graph.py:234`), et les 4 agents spécialisés tournent en parallèle. La décision vient d'un arbitre déterministe qui ne lit que des preuves validées. L'autonomie d'un LLM sur une décision d'indemnisation ne serait pas auditable.

2. **« Comment savez-vous que le LLM n'invente pas ? »**
   Grâce au pare-feu de citations. Chaque citation de la décision doit exister dans l'EvidenceStore ; sinon le dossier part en revue humaine (`claim_processing.py:179`). Le graphe signale toute citation absente. Pour la vision, le côté du dommage n'est affirmé que si les 3 votes sont unanimes.

3. **« Que se passe-t-il si deux personnes envoient la même pièce ? »**
   Aujourd'hui, la pièce est dupliquée. Notre audit l'a démontré (QA-01) et le correctif est spécifié : index unique `(claim_id, sha256)` et réponse idempotente.

4. **« Et si le serveur tombe pendant un traitement ? »**
   Aujourd'hui, le dossier reste bloqué en `processing` (QA-02). La correction prévue est un bail avec reprise. Point fort : le verrou empêche déjà deux traitements simultanés (vérifié : 1 sur 5).

5. **« Détectez-vous la fraude ? »**
   Non. Nous calculons des indicateurs expliqués : devis antérieur au sinistre, écart de montant. Ils orientent vers un gestionnaire. Aucune décision défavorable n'est prise automatiquement sur ce critère (SYN-003 reste indéterminé).

6. **« Analysez-vous la voix pour détecter le mensonge ? »**
   Non. Whisper transcrit avec horodatage, puis la date et le montant sont extraits et cités `#t=début,fin`. L'émotion, le stress et la véracité ne sont pas analysés, et c'est un choix éthique explicite.

7. **« Vos 100 % sont-ils du surapprentissage ? »**
   Sur 4 dossiers, 100 % ne prouve pas la généralisation. Nous le disons. La valeur, ce sont les variantes qui changent la décision de façon cohérente, et les benchmarks séparés : OCR avec un corpus non utilisé pour le réglage, VehiDE en agrégats.

8. **« Comment protégez-vous les fichiers malveillants ? »**
   Une seule extension autorisée, signature binaire vérifiée, taille limitée, stockage sous un uuid hors de la racine web. Les SVG sont nettoyés puis rasterisés en PNG : aucun SVG actif n'est conservé. Le SHA-256 est revérifié avant traitement (`security/uploads.py`, `services/attachments.py`).

9. **« Qui peut modifier une décision ? »**
   Seul le proxy serveur détient le jeton de revue, et l'identité est imposée côté serveur. Le CSRF a été corrigé pendant l'audit. Limite assumée : il n'y a pas encore de connexion utilisateur, prévue en OIDC.

10. **« Combien coûte un dossier ? »**
    Le coût est estimé et enregistré par run (`agent_runs.estimated_cost_usd`). Les caches VLM et Whisper sont indexés par SHA-256, donc une pièce déjà vue coûte 0.

11. **« Pourquoi MongoDB et pas une base relationnelle ? »**
    Les preuves et les résultats d'agents sont des documents hétérogènes et versionnés. Limite : sans replica set, pas de transactions multi-documents ; d'où des écritures idempotentes ordonnées dans les correctifs prévus.

12. **« Qu'est-ce qui manque pour la production ? »**
    Authentification et droits par dossier, traitement asynchrone en file de tâches, correctifs QA-01 à QA-06, limite de corps et rate limit, MongoDB avec authentification et TLS, et une analyse des dépendances.
