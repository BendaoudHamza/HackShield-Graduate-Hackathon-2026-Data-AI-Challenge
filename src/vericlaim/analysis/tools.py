"""Outils Python déterministes autorisés pour l'EvidenceAnalysisAgent."""

import copy
import json
import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

from vericlaim.analysis.consistency import (
    AMOUNT_AMBIGUOUS_RELATIVE_DIFF,
    AMOUNT_INCONSISTENT_RELATIVE_DIFF,
    extract_spatial_zones,
    zones_conflict,
)
from vericlaim.analysis.relevance import extract_lexical_signals
from vericlaim.schemas.claim import IngestionError, NormalizedClaim
from vericlaim.schemas.evidence import Evidence, EvidenceStore

logger = logging.getLogger(__name__)


class AgentToolError(IngestionError):
    """Erreur levée lors d'un appel d'outil non autorisé ou invalide."""


def _find_evidence(
    store: EvidenceStore,
    *,
    evidence_id: str | None,
    source_type: str,
    attr_key: str,
) -> Evidence | None:
    if evidence_id is not None:
        for ev in store.evidences:
            if ev.evidence_id == evidence_id:
                return ev
        return None
    for ev in store.evidences:
        if ev.source_type == source_type and attr_key in ev.attributes:
            return ev
    return None


def _normalize_tool_args(arguments: dict[str, Any] | None) -> dict[str, Any]:
    """Normalise les arguments d'outil pour maximiser les hits de cache."""
    if not arguments:
        return {}
    normalized: dict[str, Any] = {}
    for key, value in arguments.items():
        if value is None:
            continue
        if isinstance(value, str):
            normalized[key] = value.strip()
        elif isinstance(value, list):
            normalized[key] = [item.strip() if isinstance(item, str) else item for item in value]
        else:
            normalized[key] = value
    return normalized


class EvidenceToolRegistry:
    """Registre fermé d'outils déterministes en lecture seule (aucun accès disque)."""

    ALLOWED_TOOLS = (
        "analyze_text_lexically",
        "get_svg_analysis",
        "compare_dates",
        "compare_amounts",
        "compare_damage_locations",
        "validate_evidence_references",
    )
    INDEPENDENT_TOOLS = frozenset(
        {
            "analyze_text_lexically",
            "get_svg_analysis",
            "compare_dates",
            "compare_amounts",
            "compare_damage_locations",
        }
    )
    DEPENDENT_TOOLS = frozenset({"validate_evidence_references"})

    def __init__(self, claim: NormalizedClaim, store: EvidenceStore) -> None:
        self._claim = claim.model_copy(deep=True)
        self._store = store.model_copy(deep=True)
        self._valid_ids = {ev.evidence_id for ev in self._store.evidences}
        self._cache: dict[tuple[str, str], dict[str, Any]] = {}
        self._lock = threading.Lock()
        self.calls: list[dict[str, Any]] = []
        self.parallel_tool_calls: int = 0
        self.cache_hits: int = 0
        self.tool_execution_ms: float = 0.0

    def tool_schemas(self) -> list[dict[str, Any]]:
        """Retourne les définitions JSON concises des 6 outils au format OpenAI."""
        return [
            {
                "type": "function",
                "function": {
                    "name": "analyze_text_lexically",
                    "description": "Extrait mots-clés et zones d'un texte.",
                    "parameters": {
                        "type": "object",
                        "properties": {"text": {"type": "string"}},
                        "required": ["text"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_svg_analysis",
                    "description": "Lit les analyses SVG déjà dans l'EvidenceStore.",
                    "parameters": {
                        "type": "object",
                        "properties": {"evidence_id": {"type": "string"}},
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "compare_dates",
                    "description": "Compare date sinistre et date document.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "incident_date": {"type": "string"},
                            "document_date": {"type": "string"},
                            "incident_evidence_id": {"type": "string"},
                            "document_evidence_id": {"type": "string"},
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "compare_amounts",
                    "description": "Compare montant déclaré et montant devis.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "declared_amount_eur": {"type": "number"},
                            "estimate_amount_eur": {"type": "number"},
                            "declared_evidence_id": {"type": "string"},
                            "estimate_evidence_id": {"type": "string"},
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "compare_damage_locations",
                    "description": "Compare zones déclarées, devis et images.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "declared_text": {"type": "string"},
                            "documented_zone": {"type": "string"},
                            "visual_zones": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "validate_evidence_references",
                    "description": "Vérifie l'existence des evidence_id cités.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "evidence_ids": {"type": "array", "items": {"type": "string"}},
                        },
                        "required": ["evidence_ids"],
                    },
                },
            },
        ]

    def applicable_tool_schemas(self) -> list[dict[str, Any]]:
        """Retourne uniquement les schémas d'outils pertinents selon les modalités présentes."""
        has_image = any(ev.source_type == "image" for ev in self._store.evidences)
        has_pdf = any(ev.source_type == "pdf" for ev in self._store.evidences)
        excluded: set[str] = set()
        if not has_image:
            excluded.add("get_svg_analysis")
        if not has_pdf:
            excluded.add("compare_dates")
            excluded.add("compare_amounts")
        if not has_pdf and not has_image:
            excluded.add("compare_damage_locations")
        return [s for s in self.tool_schemas() if s["function"]["name"] not in excluded]

    def _execute_single(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        record_call: bool = True,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if tool_name not in self.ALLOWED_TOOLS:
            logger.warning("Outil non autorisé demandé par l'agent : %s", tool_name)
            raise AgentToolError(
                "extraction_failed",
                f"Outil non autorisé : {tool_name}",
                source_ref=self._store.claim_id,
            )
        args = _normalize_tool_args(arguments)
        cache_key = (tool_name, json.dumps(args, sort_keys=True, ensure_ascii=False))
        with self._lock:
            if cache_key in self._cache:
                cached = copy.deepcopy(self._cache[cache_key])
                self.cache_hits += 1
                entry = {"tool": tool_name, "arguments": args, "result": cached, "cached": True}
                if record_call:
                    self.calls.append(entry)
                return copy.deepcopy(cached), entry

        method = getattr(self, tool_name)
        try:
            result = method(**args)
        except TypeError as exc:
            raise AgentToolError(
                "extraction_failed",
                f"Arguments invalides pour l'outil {tool_name} : {exc}",
                source_ref=self._store.claim_id,
            ) from exc

        stored = copy.deepcopy(result)
        entry = {
            "tool": tool_name,
            "arguments": args,
            "result": copy.deepcopy(stored),
            "cached": False,
        }
        with self._lock:
            self._cache[cache_key] = stored
            if record_call:
                self.calls.append(entry)
        return copy.deepcopy(stored), entry

    def _execute_safe(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        record_call: bool = True,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        try:
            return self._execute_single(tool_name, arguments, record_call=record_call)
        except Exception as exc:
            args = _normalize_tool_args(arguments)
            err_result: dict[str, Any] = {
                "status": "error",
                "tool": tool_name,
                "error": str(exc),
            }
            entry = {"tool": tool_name, "arguments": args, "result": err_result, "cached": False}
            if record_call:
                with self._lock:
                    self.calls.append(entry)
            return err_result, entry

    def execute(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            result, _ = self._execute_single(tool_name, arguments, record_call=True)
            return result
        finally:
            elapsed = (time.perf_counter() - started) * 1000.0
            with self._lock:
                self.tool_execution_ms = round(self.tool_execution_ms + elapsed, 3)

    def execute_batch(
        self,
        calls: list[tuple[str, dict[str, Any] | None]],
        *,
        max_workers: int = 4,
    ) -> list[dict[str, Any]]:
        """Exécute les outils indépendants en parallèle puis les outils dépendants dans l'ordre."""
        if not calls:
            return []
        if max_workers < 1:
            raise ValueError("max_workers doit être >= 1.")
        for tool_name, _ in calls:
            if tool_name not in self.ALLOWED_TOOLS:
                logger.warning("Outil non autorisé demandé par l'agent : %s", tool_name)
                raise AgentToolError(
                    "extraction_failed",
                    f"Outil non autorisé : {tool_name}",
                    source_ref=self._store.claim_id,
                )

        started = time.perf_counter()
        results: list[dict[str, Any] | None] = [None] * len(calls)
        independent_indices = [i for i, (name, _) in enumerate(calls) if name in self.INDEPENDENT_TOOLS]
        dependent_indices = [i for i, (name, _) in enumerate(calls) if name not in self.INDEPENDENT_TOOLS]

        if len(independent_indices) > 1 and max_workers > 1:
            worker_count = min(max_workers, len(independent_indices))
            with ThreadPoolExecutor(max_workers=worker_count) as executor:
                futures = {
                    idx: executor.submit(
                        self._execute_safe, calls[idx][0], calls[idx][1], record_call=False
                    )
                    for idx in independent_indices
                }
                entries_in_order: list[dict[str, Any]] = []
                for idx in independent_indices:
                    res, entry = futures[idx].result()
                    results[idx] = res
                    entries_in_order.append(entry)
            with self._lock:
                self.calls.extend(entries_in_order)
                self.parallel_tool_calls += len(independent_indices)
        else:
            for idx in independent_indices:
                res, _ = self._execute_safe(calls[idx][0], calls[idx][1], record_call=True)
                results[idx] = res

        for idx in dependent_indices:
            res, _ = self._execute_safe(calls[idx][0], calls[idx][1], record_call=True)
            results[idx] = res

        elapsed = (time.perf_counter() - started) * 1000.0
        with self._lock:
            self.tool_execution_ms = round(self.tool_execution_ms + elapsed, 3)
        return [res if res is not None else {"status": "error"} for res in results]

    def analyze_text_lexically(self, text: str) -> dict[str, Any]:
        signals = extract_lexical_signals(text)
        signals["spatial_zones"] = sorted(extract_spatial_zones(text))
        return signals

    def get_svg_analysis(self, evidence_id: str | None = None) -> dict[str, Any]:
        images = [ev for ev in self._store.evidences if ev.source_type == "image"]
        if evidence_id is not None:
            images = [ev for ev in images if ev.evidence_id == evidence_id]
        items = [
            {
                "evidence_id": ev.evidence_id,
                "source_ref": ev.source_ref,
                "zone": ev.attributes.get("zone"),
                "damage_detected": ev.attributes.get("damage_detected"),
                "severity": ev.attributes.get("severity"),
                "confidence": ev.confidence,
                "visual_cues": ev.attributes.get("visual_cues", []),
                "summary": ev.claim,
            }
            for ev in images
        ]
        result: dict[str, Any] = {"count": len(items), "images": items}
        if evidence_id is not None:
            result["found"] = len(items) > 0
        return result

    def compare_dates(
        self,
        incident_date: str | None = None,
        document_date: str | None = None,
        incident_evidence_id: str | None = None,
        document_evidence_id: str | None = None,
    ) -> dict[str, Any]:
        inc_ev = _find_evidence(
            self._store,
            evidence_id=incident_evidence_id,
            source_type="form",
            attr_key="incident_date",
        )
        doc_ev = _find_evidence(
            self._store,
            evidence_id=document_evidence_id,
            source_type="pdf",
            attr_key="estimate_date",
        )
        inc_raw = incident_date or (
            str(inc_ev.attributes["incident_date"])
            if inc_ev and "incident_date" in inc_ev.attributes
            else self._claim.incident.incident_date.isoformat()
        )
        doc_raw = document_date or (
            str(doc_ev.attributes["estimate_date"])
            if doc_ev and "estimate_date" in doc_ev.attributes
            else None
        )
        used_ids = [ev.evidence_id for ev in (inc_ev, doc_ev) if ev is not None]

        if not inc_raw or not doc_raw:
            return {
                "status": "unavailable",
                "incident_date": inc_raw,
                "document_date": doc_raw,
                "evidence_ids": used_ids,
                "reason": "Date manquante pour la comparaison temporelle.",
            }
        try:
            inc_d = date.fromisoformat(inc_raw)
            doc_d = date.fromisoformat(doc_raw)
        except ValueError as exc:
            return {
                "status": "unavailable",
                "incident_date": inc_raw,
                "document_date": doc_raw,
                "evidence_ids": used_ids,
                "reason": f"Format de date invalide : {exc}",
            }

        delta_days = (doc_d - inc_d).days
        predates = doc_d < inc_d
        return {
            "status": "inconsistent" if predates else "consistent",
            "incident_date": inc_d.isoformat(),
            "document_date": doc_d.isoformat(),
            "delta_days": delta_days,
            "document_predates_incident": predates,
            "evidence_ids": used_ids,
        }

    def compare_amounts(
        self,
        declared_amount_eur: float | None = None,
        estimate_amount_eur: float | None = None,
        declared_evidence_id: str | None = None,
        estimate_evidence_id: str | None = None,
    ) -> dict[str, Any]:
        decl_ev = _find_evidence(
            self._store,
            evidence_id=declared_evidence_id,
            source_type="form",
            attr_key="declared_amount_eur",
        )
        est_ev = _find_evidence(
            self._store,
            evidence_id=estimate_evidence_id,
            source_type="pdf",
            attr_key="amount_eur",
        )
        declared = (
            float(declared_amount_eur)
            if declared_amount_eur is not None
            else (
                float(decl_ev.attributes["declared_amount_eur"])
                if decl_ev and "declared_amount_eur" in decl_ev.attributes
                else self._claim.declared_amount_eur
            )
        )
        estimate = (
            float(estimate_amount_eur)
            if estimate_amount_eur is not None
            else (
                float(est_ev.attributes["amount_eur"])
                if est_ev and "amount_eur" in est_ev.attributes
                else None
            )
        )
        used_ids = [ev.evidence_id for ev in (decl_ev, est_ev) if ev is not None]

        if estimate is None or not math.isfinite(declared) or not math.isfinite(estimate) or estimate <= 0:
            return {
                "status": "unavailable",
                "declared_amount_eur": declared,
                "estimate_amount_eur": estimate,
                "evidence_ids": used_ids,
                "reason": "Montant absent ou invalide pour la comparaison.",
            }

        abs_diff = abs(declared - estimate)
        rel_diff = abs_diff / estimate
        if rel_diff >= AMOUNT_INCONSISTENT_RELATIVE_DIFF:
            status = "inconsistent"
        elif rel_diff >= AMOUNT_AMBIGUOUS_RELATIVE_DIFF:
            status = "ambiguous"
        else:
            status = "consistent"

        return {
            "status": status,
            "declared_amount_eur": declared,
            "estimate_amount_eur": estimate,
            "absolute_diff_eur": round(abs_diff, 2),
            "relative_diff": round(rel_diff, 4),
            "evidence_ids": used_ids,
        }

    def compare_damage_locations(
        self,
        declared_text: str | None = None,
        documented_zone: str | None = None,
        visual_zones: list[str] | None = None,
    ) -> dict[str, Any]:
        desc_ev = _find_evidence(
            self._store, evidence_id=None, source_type="form", attr_key="description"
        )
        est_ev = _find_evidence(
            self._store, evidence_id=None, source_type="pdf", attr_key="damaged_zone"
        )
        decl_raw = declared_text or (
            str(desc_ev.attributes["description"])
            if desc_ev and "description" in desc_ev.attributes
            else self._claim.incident.description
        )
        doc_raw = documented_zone or (
            str(est_ev.attributes["damaged_zone"])
            if est_ev and "damaged_zone" in est_ev.attributes
            else None
        )
        if visual_zones is None:
            visual_zones = [
                str(ev.attributes.get("zone", ""))
                for ev in self._store.evidences
                if ev.source_type == "image" and ev.attributes.get("damage_detected") is True
            ]

        decl_zones = extract_spatial_zones(decl_raw)
        doc_zones = extract_spatial_zones(doc_raw) if doc_raw else set()
        vis_sets = [extract_spatial_zones(z) for z in visual_zones if z.strip()]

        doc_conflict = bool(doc_raw and zones_conflict(decl_zones, doc_zones))
        vis_decl_conflict = bool(vis_sets and decl_zones and all(zones_conflict(decl_zones, vz) for vz in vis_sets))
        vis_doc_conflict = bool(vis_sets and doc_zones and all(zones_conflict(doc_zones, vz) for vz in vis_sets))

        inconclusive_visual_ids = [
            ev.evidence_id
            for ev in self._store.evidences
            if ev.source_type == "image" and ev.attributes.get("damage_detected") is False
        ]
        if doc_conflict or vis_decl_conflict or vis_doc_conflict:
            status = "inconsistent"
        elif not doc_raw and not vis_sets:
            status = "ambiguous" if inconclusive_visual_ids else "unavailable"
        else:
            status = "consistent"

        result_dict: dict[str, Any] = {
            "declared_zones": sorted(decl_zones),
            "documented_zones": sorted(doc_zones),
            "visual_zones": [sorted(vz) for vz in vis_sets],
            "description_vs_document_conflict": doc_conflict,
            "visual_conflicts": vis_decl_conflict or vis_doc_conflict,
            "status": status,
        }
        if not doc_raw and not vis_sets and inconclusive_visual_ids:
            result_dict["inconclusive_visual_images"] = inconclusive_visual_ids
            result_dict["note"] = (
                "Image(s) sans dommage visible détecté : élément insuffisant pour conclure "
                "(ambiguous), pas de contradiction visuelle."
            )
        return result_dict

    def validate_evidence_references(self, evidence_ids: list[str]) -> dict[str, Any]:
        existing = [eid for eid in evidence_ids if eid in self._valid_ids]
        missing = [eid for eid in evidence_ids if eid not in self._valid_ids]
        return {
            "valid": len(missing) == 0,
            "existing_ids": existing,
            "missing_ids": missing,
        }
