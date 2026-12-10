# Points à valider avec Douaa : contrat 1.1.0

Statut : les agents Formulaire, Document et Vision implémentent `SpecialistAgent` (`async analyze(AgentInput) -> AgentResult`).
Les sorties sont validées automatiquement contre `openapi.json` 1.1.0 (`tests/multimodal/test_pipeline_and_contract.py`).
En attendant la fusion, `backend/multimodal/compat.py` reproduit les modèles de `backend.evidence.models`. Dès que ce module existe, ce sont les vrais modèles qui sont importés.

## Bloquant pour la démonstration

1. **SVG à l'upload.** Le §15 interdit les « SVG actifs », et la liste des types autorisés ne mentionne pas le SVG. Or les pièces officielles (`damage-*.svg`) sont des SVG. Deux options :
   - accepter `.svg` et le nettoyer avec `backend.multimodal.vision.svg.sanitize_svg` (suppression des scripts, `foreignObject`, liens externes, `on*` et du texte, puis rastérisation resvg sans réseau) ;
   - le convertir en PNG à l'upload.

   **Laquelle choisis-tu ?**
2. **Source du formulaire.** `AgentInput` ne fournit pas de `source_ref_base` pour `form_data`. J'utilise `form_data#/incident/date` (ou `claims.json#...` en local) avec `source_id = "form-<claim_id>"`. **Quel `source_ref_base` et quel `source_id` enregistres-tu dans ton registre**, pour que le Citation Firewall les accepte ?
3. **Locators.** Formats que j'utilise :
   - formulaire : JSON Pointer (`#/incident/date`) ;
   - document texte ou PDF natif : libellé imprimé du champ (`repair-estimate.txt#Montant total TTC`, identique à l'exemple officiel) ;
   - image : `#full` ou `#bbox=x0,y0,x1,y1` (normalisé, 3 décimales).

   **Ton firewall accepte-t-il ces formes ?**

## À confirmer

4. **Préfixe des identifiants.** J'utilise le type de source (`ev-pdf-…`, `ev-image-…`), comme `expected-evidence-store.json`, plutôt que le nom de l'agent (`ev-document-…`). Identifiants produits : `ev-form-incident-date`, `ev-form-incident-type`, `ev-form-description`, `ev-form-declared-amount`, `ev-form-policy-reference`, `ev-form-reported-by`, `ev-form-incident-location`, `ev-form-declaration-date`, `ev-form-attachments`, `ev-pdf-estimate-amount`, `ev-pdf-estimate-date`, `ev-pdf-estimate-reference`, `ev-pdf-vehicle`, `ev-pdf-damaged-zones`, `ev-image-<image>-damage`, `ev-image-<image>-clear`, `ev-image-<image>-quality`, `ev-image-<image>-out-of-domain`.
5. **Attributs additifs** (hors dictionnaire §12, ajoutés dans `attributes`, sans casser le contrat). **Lesquels gardes-tu ?**
   - Formulaire : inventaire des pièces dans `ev-form-attachments` (`attachment_count`, `image_count`, `repair_document_count`, `audio_count`, `files`), utile pour CLM-SYN-002 ; `declared_coverage`, `declared_deductible_eur`, `location`, `declared_at`, `incident_type_raw`.
   - Document : `tax_basis`, `zones`, `vehicle_model`, `extraction_engine`, `field_method`, `source_line`, `source_text`, `injection_suspected`.
   - Vision : `zone_raw`, `view`, `analysis_method`, `paths_agreement`, `damage_area_ratio`, `mask_polygon_normalized`, `position_hint`, `uncertainty`, `image_quality`, `quality_issues`, `is_illustration`.
6. **Données d'affichage** (texte OCR complet, masques détaillés, rapport de nettoyage SVG). `AgentResult` interdit les champs supplémentaires, donc je les renvoie via `agent.report(agent_input).artifacts`. **Peux-tu les stocker et les exposer** sur une route additive, par exemple `GET /api/v1/claims/{claim_id}/artifacts/{agent_name}` ? Elles ne doivent jamais aller à l'arbitre.
7. **AgentEvent.** Je suppose que c'est ton orchestrateur qui émet `pending`, `started`, `completed` et `failed` autour de chaque `analyze()`. Mes agents n'émettent pas d'événements. **Confirmes-tu ?**
8. **`AttachmentRef.media_type`.** Mes agents choisissent les pièces d'après leur contenu réel (signature binaire), pas d'après `media_type`. Quelles valeurs envoies-tu ? Une pièce déclarée `image` qui n'en est pas une est ignorée par la vision et prise par l'agent document si c'est un PDF ou du texte.
9. **Coût.** Quand aucun prix n'est configuré, `estimated_cost_usd` vaut `null` (inconnu). Sans appel LLM, il vaut `0.0`.
10. **Relations.** Mes agents renvoient `relations: []` pour l'instant. Les contradictions entre modalités relèvent de ton auditeur. Je peux ajouter des relations `supports` entre la zone du devis et la zone vue sur l'image si tu le souhaites.
11. **CLM-SYN-003.** `expected-results.json` exige C-01 **et** C-04, alors que `EVALUATOR_GUIDE.md` ne cite que C-04.

## Intégration locale avec `feature/douaa-core` (94bc79d), 10/12/2026

Fusion testée dans une branche locale jetable, sans modifier ton code. Résultat : **135 tests passent** (les tiens avec MongoDB réel, plus les miens).
Lancement : `python -m uvicorn backend.multimodal.integrated_app:app --port 8000`. Ce module appelle ton `create_app()` tel quel et y ajoute seulement le router `/api/v1/multimodal`.

Corrigé de mon côté :
- `AgentInput.domain` est obligatoire chez toi : mes agents et mes tests le fournissent désormais.
- Mon module chargeait `.env` dans l'environnement du processus, et mes tests vidaient les variables `OPENAI_MODEL_*` pour tout le processus. Cela faisait échouer ton test `test_capability_routing_is_explicit_and_economical` quand les deux suites tournaient ensemble. C'est corrigé : `.env` est lu sans être injecté.

### Bloquant pour la démonstration de bout en bout

12. **Mes agents ne sont pas appelés.** `execute_claim_graph` → `run_synthetic_claim` produit les preuves lui-même. Aucun `FormAgent`, `DocumentAgent` ni `VisionAgent` n'est invoqué, et rien ne permet de les enregistrer. **Où veux-tu les brancher ?** Je propose un nœud LangGraph `specialists` avant `_analyze`, qui appelle `analyze(AgentInput)` pour chaque agent et fusionne les `AgentResult` dans l'EvidenceStore.
13. **Les pièces téléversées sont ignorées.** `_resolve_attachment` résout `form_data.attachments` dans `data/synthetic-dataset/`. Un dossier déclaré depuis le frontend avec un devis téléversé échoue donc avec « attachment reference is outside the trusted synthetic data root ». Testé avec `repair-estimate.txt`. Il faudrait construire les `AttachmentRef` à partir des pièces enregistrées (`attachment_ids`, `var/uploads`).
14. **SVG toujours refusé** (point 1) : `/attachments/allowed` ne liste pas `.svg`, et `uploads.py` rejette tout contenu `<svg`. Les pièces `damage-*.svg` des dossiers officiels ne peuvent donc pas être téléversées.
15. **Revue humaine depuis le navigateur.** `/reviews/*` exige `x-review-token` et `x-reviewer-id`. Je ne veux pas mettre le jeton dans le navigateur. Je propose que le serveur Next l'ajoute côté serveur (proxy), à partir d'une variable d'environnement. **Es-tu d'accord ?** Quelle valeur de `x-reviewer-id` pour la démonstration ?

### À confirmer

16. **Préfixe des identifiants.** `CORE_HANDOFF.md` demande `ev-<agent>-<concept>`, mais ton propre pipeline et `expected-evidence-store.json` utilisent `ev-pdf-…`. Je garde `ev-pdf-…` et `ev-image-…` sauf avis contraire (point 4).
17. **Événements.** `CORE_HANDOFF.md` dit que les agents émettent `pending`, `started`, `completed`, alors que la section Persistance dit que le coordinateur les enregistre. Mes agents n'émettent rien (point 7). **Qui les émet ?**
18. **OpenAI.** `CORE_HANDOFF.md` demande de passer par `backend.providers.openai`. Mon `vlm.py` utilise le SDK directement, avec Structured Outputs, vote ×3 et cache. Je peux migrer après la fusion si tu le confirmes.
19. **Langue.** Tes textes de décision, de preuve et de lettre sont en anglais. L'interface est en français. **Lesquels traduis-tu ?**
20. **CORS.** `CORS_ALLOWED_ORIGINS` vaut `localhost:5173` par défaut. Le frontend passe par le proxy Next et n'en a pas besoin. À garder seulement pour un autre client.

## Réponses de Douaa (10/12/2026)

- **SVG (points 1 et 14) : rasterisation sécurisée en PNG.** C'est ce que fait déjà `backend.multimodal.vision.svg` : nettoyage (scripts, `foreignObject`, liens externes, `on*` et texte retirés), puis rendu resvg sans réseau. Cette fonction peut servir à l'upload pour convertir le SVG en PNG avant stockage.
- **Zones `unknown` : aucune contradiction automatique.** « Portière, côté non déterminable » est compatible avec « portière avant gauche ».
- **Branchement des agents (points 12 et 13) : pris en charge par Codex** côté backend, sur une branche `integration/deepvision`. Le point d'entrée `backend/multimodal/integrated_app.py` peut servir de référence ou être supprimé ensuite.
- **Répartition :** Ibtissam se charge de la connexion du frontend, des tests Playwright, de l'AudioAgent et des résultats VehiDE.

Restent ouverts : 15 (jeton de revue côté serveur Next), 16 (préfixe des identifiants), 17 (émetteur des événements), 18 (migration OpenAI), 19 (langue des textes).

## Relevé par le graphe des preuves (10/12/2026)

21. **CLM-SYN-001 : la décision ne cite pas le devis.** `citations` = `ev-form-incident-date`, `ev-form-declared-amount`, `C-01`, `C-05`. Pourtant, le montant éligible (1 550 €) est calculé à partir de `ev-pdf-estimate-amount` (1 850 € moins la franchise). L'exemple de `RESULTS_EXPECTATIONS.md` cite bien `ev-pdf-estimate-amount`. **Peux-tu l'ajouter aux citations (et aux assertions) quand le montant en dépend ?**
22. **Relations.** `/relations` ne renvoie qu'une relation par dossier (`supports`, du formulaire vers la première clause). Les signaux de fraude, eux, sont bien reliés à leurs preuves. Des relations `contradicts` entre montant déclaré et montant du devis (CLM-SYN-003) rendraient le graphe plus parlant.
23. **Événements.** Seul `coordinator` émet `started` et `completed`. `deterministic_pipeline` renvoie un résultat sans événement. Le centre de contrôle affiche ce qui est reçu, et les agents multimodaux « aucun événement reçu » tant qu'ils ne sont pas branchés.
