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
