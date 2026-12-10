"""Prompts et sérialisation compacte du contexte pour GeneratorAgent (propriété Yassir)."""

import json
from typing import Any

from vericlaim.schemas.agent_contracts import GeneratorInput

_GENERATOR_NOISE_ATTRS = frozenset(
    {
        "document_format",
        "image_format",
        "visual_cues",
        "product",
        "deductible_eur",
        "effective_from",
        "effective_to",
    }
)

GENERATOR_SYSTEM_PROMPT = """Tu es le GeneratorAgent de VeriClaim. Produis l'analyse initiale de pertinence et de cohérence à partir des preuves et des résultats d'outils déjà fournis.

Règles :
1. N'exécute aucun outil supplémentaire et n'invente ni résultat d'outil ni evidence_id. Cite exclusivement les evidence_id présents dans evidences.
2. Côté conducteur = côté gauche (conduite à gauche).
3. Statuts de cohérence :
   - inconsistent : contradiction factuelle/sémantique entre preuves relevant.
   - ambiguous : insuffisance réelle empêchant de conclure sur les contrôles applicables (ex. collision sans devis de réparation, ou image ambiguë / damage_detected=false sans conflit de zone : jamais inconsistent) ; jamais assimilé à une fraude.
   - consistent : contrôles applicables sans contradiction et informations suffisantes.
4. not_applicable et uncertain :
   - Un devis carrosserie face à une panne mécanique = not_applicable pour TOUTES ses preuves (même préfixe source_ref) ; passe ses contrôles croisés en outcome="skipped" (IDs dans excluded_evidence_ids) et laisse evidence_sufficiency en consistent si aucune autre preuve applicable ne manque.
   - Preuve not_applicable ou uncertain JAMAIS dans evidence_ids de inconsistent (ni not_applicable dans ambiguous).
5. Interdictions : aucun score de fraude, aucune décision de couverture/indemnisation, aucun champ supplémentaire.
6. Retourne UNIQUEMENT un objet JSON strict :
{
  "claim_id": "<claim_id>",
  "incident_category": "collision" | "mechanical_failure" | "other" | "unknown",
  "relevance_assessments": [
    {"evidence_id": "<ID exact>", "status": "relevant" | "not_applicable" | "uncertain", "reason": "<court fr>", "evidence_domain": "claim_declaration" | "policy" | "bodywork_repair" | "mechanical_repair" | "bodywork_visual" | "audio_statement" | "unknown"}
  ],
  "consistency_findings": [
    {"check": "incident_vs_document_date" | "declared_vs_estimate_amount" | "incident_vs_estimate_damage" | "declared_vs_visual_damage" | "evidence_sufficiency", "outcome": "consistent" | "ambiguous" | "inconsistent" | "skipped", "message": "<fr>", "evidence_ids": ["<IDs>"], "excluded_evidence_ids": ["<IDs>"]}
  ],
  "limitations": ["<limites>"]
}"""


def serialize_generator_context(generator_input: GeneratorInput) -> str:
    """Sérialise un contexte compact sans duplication ni attributs techniques superflus."""
    ctx = generator_input.context
    compact_evidences: list[dict[str, Any]] = []
    has_form_incident_type = False
    has_form_description = False

    for ev in ctx.evidence_store.evidences:
        if ev.source_type == "form":
            if "incident_type" in ev.attributes:
                has_form_incident_type = True
            if "description" in ev.attributes:
                has_form_description = True
        item: dict[str, Any] = {
            "evidence_id": ev.evidence_id,
            "source_type": ev.source_type,
            "source_ref": ev.source_ref,
        }
        filtered_attrs = {k: v for k, v in ev.attributes.items() if k not in _GENERATOR_NOISE_ATTRS}
        if filtered_attrs:
            item["attributes"] = filtered_attrs
        else:
            item["claim"] = ev.claim
        compact_evidences.append(item)

    payload: dict[str, Any] = {
        "claim_id": ctx.claim_id,
        "evidences": compact_evidences,
    }
    if not has_form_incident_type:
        payload["incident_type"] = ctx.claim.incident.incident_type
    if not has_form_description:
        payload["description"] = ctx.claim.incident.description
    if ctx.evidence_store.consistency.issues:
        payload["ingestion_issues"] = ctx.evidence_store.consistency.issues
    if ctx.tool_results:
        payload["tool_results"] = ctx.tool_results
    if ctx.task_instructions.strip():
        payload["task_instructions"] = ctx.task_instructions.strip()

    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

