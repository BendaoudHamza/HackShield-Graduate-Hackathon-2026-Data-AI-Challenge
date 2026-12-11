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


def _find_all_evidences(
    store: EvidenceStore,
    *,
    source_type: str,
    attr_key: str,
) -> list[Evidence]:
    """Retourne toutes les preuves correspondant exactement au source_type et à l'attribut."""
    return [
        ev
        for ev in store.evidences
        if ev.source_type == source_type and attr_key in ev.attributes
    ]


def _find_evidence(
    store: EvidenceStore,
    *,
    evidence_id: str | None,
    source_type: str,
    attr_key: str,
) -> Evidence | None:
    """Sélectionne une preuve validée par type et attribut (sans first-match silencieux multi-candidats)."""
    if evidence_id is not None:
        for ev in store.evidences:
            if (
                ev.evidence_id == evidence_id
                and ev.source_type == source_type
                and attr_key in ev.attributes
            ):
                return ev
        return None
    matches = _find_all_evidences(store, source_type=source_type, attr_key=attr_key)
    return matches[0] if len(matches) == 1 else None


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
        # Résolution stricte côté déclaration (jamais d'ID attribué à une surcharge scalaire)
        if incident_date is not None and str(incident_date).strip():
            inc_candidates: list[tuple[str, Evidence | None]] = [(str(incident_date).strip(), None)]
        elif incident_evidence_id is not None:
            inc_ev = _find_evidence(
                self._store,
                evidence_id=incident_evidence_id,
                source_type="form",
                attr_key="incident_date",
            )
            if inc_ev is None:
                return {
                    "status": "unavailable",
                    "incident_date": None,
                    "document_date": document_date,
                    "evidence_ids": [],
                    "source_refs": {},
                    "reason": (
                        f"Preuve incident_evidence_id invalide ou incompatible "
                        f"(attendu form:incident_date) : {incident_evidence_id}"
                    ),
                }
            inc_candidates = [(str(inc_ev.attributes["incident_date"]), inc_ev)]
        else:
            form_evs = _find_all_evidences(
                self._store, source_type="form", attr_key="incident_date"
            )
            if form_evs:
                inc_candidates = [(str(ev.attributes["incident_date"]), ev) for ev in form_evs]
            else:
                inc_candidates = [(self._claim.incident.incident_date.isoformat(), None)]

        # Résolution stricte côté document
        if document_date is not None and str(document_date).strip():
            doc_candidates: list[tuple[str, Evidence | None]] = [(str(document_date).strip(), None)]
        elif document_evidence_id is not None:
            doc_ev = _find_evidence(
                self._store,
                evidence_id=document_evidence_id,
                source_type="pdf",
                attr_key="estimate_date",
            )
            if doc_ev is None:
                return {
                    "status": "unavailable",
                    "incident_date": inc_candidates[0][0] if inc_candidates else None,
                    "document_date": None,
                    "evidence_ids": [],
                    "source_refs": {},
                    "reason": (
                        f"Preuve document_evidence_id invalide ou incompatible "
                        f"(attendu pdf:estimate_date) : {document_evidence_id}"
                    ),
                }
            doc_candidates = [(str(doc_ev.attributes["estimate_date"]), doc_ev)]
        else:
            pdf_evs = _find_all_evidences(
                self._store, source_type="pdf", attr_key="estimate_date"
            )
            doc_candidates = [(str(ev.attributes["estimate_date"]), ev) for ev in pdf_evs]

        if not inc_candidates or not doc_candidates:
            return {
                "status": "unavailable",
                "incident_date": inc_candidates[0][0] if inc_candidates else None,
                "document_date": None,
                "evidence_ids": [ev.evidence_id for _, ev in inc_candidates if ev is not None],
                "source_refs": {
                    ev.evidence_id: ev.source_ref for _, ev in inc_candidates if ev is not None
                },
                "reason": "Date manquante pour la comparaison temporelle.",
            }

        # Parsing individuel pour qu'une date PDF invalide n'empêche pas d'évaluer un autre candidat valide
        valid_inc: list[tuple[date, Evidence | None]] = []
        invalid_reasons: list[str] = []
        for raw, ev in inc_candidates:
            try:
                valid_inc.append((date.fromisoformat(raw), ev))
            except ValueError as exc:
                invalid_reasons.append(f"{ev.evidence_id if ev else 'incident_date'}: {exc}")

        valid_doc: list[tuple[date, Evidence | None]] = []
        for raw, ev in doc_candidates:
            try:
                valid_doc.append((date.fromisoformat(raw), ev))
            except ValueError as exc:
                invalid_reasons.append(f"{ev.evidence_id if ev else 'document_date'}: {exc}")

        if not valid_inc or not valid_doc:
            return {
                "status": "unavailable",
                "incident_date": inc_candidates[0][0],
                "document_date": doc_candidates[0][0],
                "evidence_ids": [],
                "source_refs": {},
                "reason": f"Format de date invalide : {'; '.join(invalid_reasons)}",
            }

        pair_results: list[dict[str, Any]] = []
        for inc_d, inc_ev in valid_inc:
            for doc_d, doc_ev in valid_doc:
                delta_days = (doc_d - inc_d).days
                predates = doc_d < inc_d
                pair_ids = [ev.evidence_id for ev in (inc_ev, doc_ev) if ev is not None]
                pair_refs = {
                    ev.evidence_id: ev.source_ref for ev in (inc_ev, doc_ev) if ev is not None
                }
                pair_results.append(
                    {
                        "status": "inconsistent" if predates else "consistent",
                        "incident_date": inc_d.isoformat(),
                        "document_date": doc_d.isoformat(),
                        "delta_days": delta_days,
                        "document_predates_incident": predates,
                        "evidence_ids": pair_ids,
                        "source_refs": pair_refs,
                    }
                )

        if len(pair_results) == 1:
            single = dict(pair_results[0])
            if invalid_reasons:
                single["invalid_date_candidates"] = invalid_reasons
            return single

        inconsistent_pairs = [p for p in pair_results if p["status"] == "inconsistent"]
        if len(inconsistent_pairs) == 1:
            chosen = inconsistent_pairs[0]
            result: dict[str, Any] = {
                **chosen,
                "ambiguous_candidates": True,
                "candidate_pairs": pair_results,
            }
        elif len(inconsistent_pairs) > 1:
            result = {
                "status": "inconsistent",
                "incident_date": inconsistent_pairs[0]["incident_date"],
                "document_date": inconsistent_pairs[0]["document_date"],
                "delta_days": inconsistent_pairs[0]["delta_days"],
                "document_predates_incident": True,
                "evidence_ids": [],
                "source_refs": {
                    eid: ref
                    for p in pair_results
                    for eid, ref in p["source_refs"].items()
                },
                "ambiguous_candidates": True,
                "candidate_pairs": pair_results,
            }
        else:
            result = {
                "status": "consistent",
                "incident_date": pair_results[0]["incident_date"],
                "document_date": pair_results[0]["document_date"],
                "delta_days": pair_results[0]["delta_days"],
                "document_predates_incident": False,
                "evidence_ids": [],
                "source_refs": {
                    eid: ref
                    for p in pair_results
                    for eid, ref in p["source_refs"].items()
                },
                "ambiguous_candidates": True,
                "candidate_pairs": pair_results,
            }
        if invalid_reasons:
            result["invalid_date_candidates"] = invalid_reasons
        return result

    def compare_amounts(
        self,
        declared_amount_eur: float | None = None,
        estimate_amount_eur: float | None = None,
        declared_evidence_id: str | None = None,
        estimate_evidence_id: str | None = None,
    ) -> dict[str, Any]:
        # Résolution stricte côté déclaration (jamais d'ID attribué à une surcharge scalaire)
        if declared_amount_eur is not None:
            decl_candidates: list[tuple[Any, Evidence | None]] = [(declared_amount_eur, None)]
        elif declared_evidence_id is not None:
            decl_ev = _find_evidence(
                self._store,
                evidence_id=declared_evidence_id,
                source_type="form",
                attr_key="declared_amount_eur",
            )
            if decl_ev is None:
                return {
                    "status": "unavailable",
                    "declared_amount_eur": None,
                    "estimate_amount_eur": estimate_amount_eur,
                    "evidence_ids": [],
                    "source_refs": {},
                    "reason": (
                        f"Preuve declared_evidence_id invalide ou incompatible "
                        f"(attendu form:declared_amount_eur) : {declared_evidence_id}"
                    ),
                }
            decl_candidates = [(decl_ev.attributes["declared_amount_eur"], decl_ev)]
        else:
            form_evs = _find_all_evidences(
                self._store, source_type="form", attr_key="declared_amount_eur"
            )
            if form_evs:
                decl_candidates = [(ev.attributes["declared_amount_eur"], ev) for ev in form_evs]
            else:
                decl_candidates = [(self._claim.declared_amount_eur, None)]

        # Résolution stricte côté devis
        if estimate_amount_eur is not None:
            est_candidates: list[tuple[Any, Evidence | None]] = [(estimate_amount_eur, None)]
        elif estimate_evidence_id is not None:
            est_ev = _find_evidence(
                self._store,
                evidence_id=estimate_evidence_id,
                source_type="pdf",
                attr_key="amount_eur",
            )
            if est_ev is None:
                return {
                    "status": "unavailable",
                    "declared_amount_eur": decl_candidates[0][0] if decl_candidates else None,
                    "estimate_amount_eur": None,
                    "evidence_ids": [],
                    "source_refs": {},
                    "reason": (
                        f"Preuve estimate_evidence_id invalide ou incompatible "
                        f"(attendu pdf:amount_eur) : {estimate_evidence_id}"
                    ),
                }
            est_candidates = [(est_ev.attributes["amount_eur"], est_ev)]
        else:
            pdf_evs = _find_all_evidences(
                self._store, source_type="pdf", attr_key="amount_eur"
            )
            est_candidates = [(ev.attributes["amount_eur"], ev) for ev in pdf_evs]

        if not decl_candidates or not est_candidates:
            return {
                "status": "unavailable",
                "declared_amount_eur": decl_candidates[0][0] if decl_candidates else None,
                "estimate_amount_eur": None,
                "evidence_ids": [ev.evidence_id for _, ev in decl_candidates if ev is not None],
                "source_refs": {
                    ev.evidence_id: ev.source_ref for _, ev in decl_candidates if ev is not None
                },
                "reason": "Montant absent ou invalide pour la comparaison.",
            }

        pair_results: list[dict[str, Any]] = []
        for raw_decl, decl_ev in decl_candidates:
            try:
                declared = float(raw_decl)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(declared):
                continue
            for raw_est, est_ev in est_candidates:
                try:
                    estimate = float(raw_est)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(estimate) or estimate <= 0:
                    continue
                abs_diff = abs(declared - estimate)
                rel_diff = abs_diff / estimate
                if rel_diff >= AMOUNT_INCONSISTENT_RELATIVE_DIFF:
                    status = "inconsistent"
                elif rel_diff >= AMOUNT_AMBIGUOUS_RELATIVE_DIFF:
                    status = "ambiguous"
                else:
                    status = "consistent"
                pair_ids = [ev.evidence_id for ev in (decl_ev, est_ev) if ev is not None]
                pair_refs = {
                    ev.evidence_id: ev.source_ref for ev in (decl_ev, est_ev) if ev is not None
                }
                pair_results.append(
                    {
                        "status": status,
                        "declared_amount_eur": declared,
                        "estimate_amount_eur": estimate,
                        "absolute_diff_eur": round(abs_diff, 2),
                        "relative_diff": round(rel_diff, 4),
                        "evidence_ids": pair_ids,
                        "source_refs": pair_refs,
                    }
                )

        if not pair_results:
            return {
                "status": "unavailable",
                "declared_amount_eur": decl_candidates[0][0],
                "estimate_amount_eur": est_candidates[0][0],
                "evidence_ids": [],
                "source_refs": {},
                "reason": "Montant absent ou invalide pour la comparaison.",
            }

        if len(pair_results) == 1:
            return dict(pair_results[0])

        inconsistent_pairs = [p for p in pair_results if p["status"] == "inconsistent"]
        ambiguous_pairs = [p for p in pair_results if p["status"] == "ambiguous"]
        all_refs = {eid: ref for p in pair_results for eid, ref in p["source_refs"].items()}
        if len(inconsistent_pairs) == 1:
            return {
                **inconsistent_pairs[0],
                "ambiguous_candidates": True,
                "candidate_pairs": pair_results,
            }
        if len(inconsistent_pairs) > 1:
            return {
                "status": "inconsistent",
                "declared_amount_eur": inconsistent_pairs[0]["declared_amount_eur"],
                "estimate_amount_eur": inconsistent_pairs[0]["estimate_amount_eur"],
                "absolute_diff_eur": inconsistent_pairs[0]["absolute_diff_eur"],
                "relative_diff": inconsistent_pairs[0]["relative_diff"],
                "evidence_ids": [],
                "source_refs": all_refs,
                "ambiguous_candidates": True,
                "candidate_pairs": pair_results,
            }
        if ambiguous_pairs:
            return {
                "status": "ambiguous",
                "declared_amount_eur": ambiguous_pairs[0]["declared_amount_eur"],
                "estimate_amount_eur": ambiguous_pairs[0]["estimate_amount_eur"],
                "absolute_diff_eur": ambiguous_pairs[0]["absolute_diff_eur"],
                "relative_diff": ambiguous_pairs[0]["relative_diff"],
                "evidence_ids": [],
                "source_refs": all_refs,
                "ambiguous_candidates": True,
                "candidate_pairs": pair_results,
            }
        return {
            "status": "consistent",
            "declared_amount_eur": pair_results[0]["declared_amount_eur"],
            "estimate_amount_eur": pair_results[0]["estimate_amount_eur"],
            "absolute_diff_eur": pair_results[0]["absolute_diff_eur"],
            "relative_diff": pair_results[0]["relative_diff"],
            "evidence_ids": [],
            "source_refs": all_refs,
            "ambiguous_candidates": True,
            "candidate_pairs": pair_results,
        }

    def compare_damage_locations(
        self,
        declared_text: str | None = None,
        documented_zone: str | None = None,
        visual_zones: list[str] | None = None,
        description_evidence_id: str | None = None,
        document_evidence_id: str | None = None,
    ) -> dict[str, Any]:
        # Résolution stricte côté déclaration (sans first-match silencieux)
        if declared_text:
            desc_candidates: list[tuple[str, Evidence | None]] = [(declared_text, None)]
        elif description_evidence_id is not None:
            desc_ev = _find_evidence(
                self._store,
                evidence_id=description_evidence_id,
                source_type="form",
                attr_key="description",
            )
            if desc_ev is None:
                return {
                    "status": "unavailable",
                    "declared_zones": [],
                    "documented_zones": [],
                    "visual_zones": [],
                    "description_vs_document_conflict": False,
                    "visual_conflicts": False,
                    "description_vs_document_evidence_ids": [],
                    "visual_conflict_evidence_ids": [],
                    "source_refs": {},
                    "reason": (
                        f"Preuve description_evidence_id invalide ou incompatible "
                        f"(attendu form:description) : {description_evidence_id}"
                    ),
                }
            desc_candidates = [(str(desc_ev.attributes["description"]), desc_ev)]
        else:
            form_evs = _find_all_evidences(
                self._store, source_type="form", attr_key="description"
            )
            if form_evs:
                desc_candidates = [(str(ev.attributes["description"]), ev) for ev in form_evs]
            else:
                desc_candidates = [(self._claim.incident.description, None)]

        # Résolution stricte côté devis / document
        if documented_zone:
            doc_candidates: list[tuple[str, Evidence | None]] = [(documented_zone, None)]
        elif document_evidence_id is not None:
            est_ev = _find_evidence(
                self._store,
                evidence_id=document_evidence_id,
                source_type="pdf",
                attr_key="damaged_zone",
            )
            if est_ev is None:
                return {
                    "status": "unavailable",
                    "declared_zones": sorted(
                        {z for raw, _ in desc_candidates for z in extract_spatial_zones(raw)}
                    ),
                    "documented_zones": [],
                    "visual_zones": [],
                    "description_vs_document_conflict": False,
                    "visual_conflicts": False,
                    "description_vs_document_evidence_ids": [],
                    "visual_conflict_evidence_ids": [],
                    "source_refs": {},
                    "reason": (
                        f"Preuve document_evidence_id invalide ou incompatible "
                        f"(attendu pdf:damaged_zone) : {document_evidence_id}"
                    ),
                }
            doc_candidates = [(str(est_ev.attributes["damaged_zone"]), est_ev)]
        else:
            pdf_evs = _find_all_evidences(
                self._store, source_type="pdf", attr_key="damaged_zone"
            )
            doc_candidates = [(str(ev.attributes["damaged_zone"]), ev) for ev in pdf_evs]

        # Résolution côté images
        used_vis_pairs: list[tuple[Evidence | None, set[str]]] = []
        unextractable_vis_ids: list[str] = []
        if visual_zones is None:
            raw_vis_evs = [
                ev
                for ev in self._store.evidences
                if ev.source_type == "image" and ev.attributes.get("damage_detected") is True
            ]
            for ev in raw_vis_evs:
                zone_str = str(ev.attributes.get("zone", ""))
                parsed_z = extract_spatial_zones(zone_str) if zone_str.strip() else set()
                if parsed_z:
                    used_vis_pairs.append((ev, parsed_z))
                else:
                    unextractable_vis_ids.append(ev.evidence_id)
        else:
            for z in visual_zones:
                if isinstance(z, str) and z.strip():
                    parsed_z = extract_spatial_zones(z)
                    if parsed_z:
                        used_vis_pairs.append((None, parsed_z))

        vis_sets = [z for _, z in used_vis_pairs]
        used_vis_evs = [ev for ev, _ in used_vis_pairs if ev is not None]

        # 1. Comparaisons déclaration vs document(s) sur toutes les paires candidates
        doc_pair_results: list[dict[str, Any]] = []
        for raw_desc, desc_ev in desc_candidates:
            dz = extract_spatial_zones(raw_desc)
            for raw_doc, doc_ev in doc_candidates:
                pz = extract_spatial_zones(raw_doc)
                pair_ids = (
                    [desc_ev.evidence_id, doc_ev.evidence_id]
                    if (desc_ev is not None and doc_ev is not None)
                    else []
                )
                pair_refs = {
                    ev.evidence_id: ev.source_ref
                    for ev in (desc_ev, doc_ev)
                    if ev is not None
                }
                if dz and pz and zones_conflict(dz, pz):
                    p_status = "inconsistent"
                elif not dz or not pz:
                    p_status = "ambiguous"
                else:
                    p_status = "consistent"
                doc_pair_results.append(
                    {
                        "status": p_status,
                        "declared_zones": sorted(dz),
                        "documented_zones": sorted(pz),
                        "evidence_ids": pair_ids,
                        "source_refs": pair_refs,
                    }
                )

        doc_conflict_pairs = [p for p in doc_pair_results if p["status"] == "inconsistent"]
        doc_ambiguous_pairs = [p for p in doc_pair_results if p["status"] == "ambiguous"]
        doc_conflict = len(doc_conflict_pairs) > 0

        if len(doc_pair_results) == 1:
            doc_cmp_ids = list(doc_pair_results[0]["evidence_ids"])
        elif len(doc_conflict_pairs) == 1:
            doc_cmp_ids = list(doc_conflict_pairs[0]["evidence_ids"])
        else:
            doc_cmp_ids = []

        # 2. Comparaisons visuelles (déclaration/devis vs images endommagées)
        vis_conflict_pairs: list[dict[str, Any]] = []
        vis_ambiguous = bool(unextractable_vis_ids)
        vis_decl_conflict_any = False
        vis_doc_conflict_any = False

        if vis_sets:
            for raw_desc, desc_ev in desc_candidates:
                dz = extract_spatial_zones(raw_desc)
                if not dz:
                    vis_ambiguous = True
                    continue
                if all(zones_conflict(dz, vz) for vz in vis_sets):
                    vis_decl_conflict_any = True
                    if desc_ev is not None and used_vis_evs:
                        ids = [desc_ev.evidence_id, *(ev.evidence_id for ev in used_vis_evs)]
                        refs = {
                            desc_ev.evidence_id: desc_ev.source_ref,
                            **{ev.evidence_id: ev.source_ref for ev in used_vis_evs},
                        }
                        vis_conflict_pairs.append(
                            {"status": "inconsistent", "evidence_ids": ids, "source_refs": refs}
                        )
            for raw_doc, doc_ev in doc_candidates:
                pz = extract_spatial_zones(raw_doc)
                if not pz:
                    vis_ambiguous = True
                    continue
                if all(zones_conflict(pz, vz) for vz in vis_sets):
                    vis_doc_conflict_any = True
                    if doc_ev is not None and used_vis_evs:
                        ids = [doc_ev.evidence_id, *(ev.evidence_id for ev in used_vis_evs)]
                        refs = {
                            doc_ev.evidence_id: doc_ev.source_ref,
                            **{ev.evidence_id: ev.source_ref for ev in used_vis_evs},
                        }
                        vis_conflict_pairs.append(
                            {"status": "inconsistent", "evidence_ids": ids, "source_refs": refs}
                        )

        visual_conflicts = vis_decl_conflict_any or vis_doc_conflict_any
        single_ref_mode = len(desc_candidates) <= 1 and len(doc_candidates) <= 1
        if visual_conflicts and used_vis_evs:
            if single_ref_mode:
                vis_ref_ids: list[str] = []
                if vis_decl_conflict_any and desc_candidates and desc_candidates[0][1] is not None:
                    vis_ref_ids.append(desc_candidates[0][1].evidence_id)
                if vis_doc_conflict_any and doc_candidates and doc_candidates[0][1] is not None:
                    vis_ref_ids.append(doc_candidates[0][1].evidence_id)
                vis_conflict_ids = (
                    [*vis_ref_ids, *(ev.evidence_id for ev in used_vis_evs)] if vis_ref_ids else []
                )
            elif len(vis_conflict_pairs) == 1:
                vis_conflict_ids = list(vis_conflict_pairs[0]["evidence_ids"])
            else:
                vis_conflict_ids = []
        else:
            vis_conflict_ids = []

        has_confirmed_spatial_match = any(
            p["status"] == "consistent" for p in doc_pair_results
        ) or (
            bool(vis_sets)
            and (
                any(
                    extract_spatial_zones(raw_desc)
                    and not all(zones_conflict(extract_spatial_zones(raw_desc), vz) for vz in vis_sets)
                    for raw_desc, _ in desc_candidates
                )
                or any(
                    extract_spatial_zones(raw_doc)
                    and not all(zones_conflict(extract_spatial_zones(raw_doc), vz) for vz in vis_sets)
                    for raw_doc, _ in doc_candidates
                )
            )
        )

        inconclusive_visual_ids = [
            ev.evidence_id
            for ev in self._store.evidences
            if ev.source_type == "image" and ev.attributes.get("damage_detected") is False
        ]
        if doc_conflict or visual_conflicts:
            status = "inconsistent"
        elif not doc_candidates and not vis_sets:
            status = "ambiguous" if (inconclusive_visual_ids or unextractable_vis_ids) else "unavailable"
        elif (doc_ambiguous_pairs or vis_ambiguous) and not has_confirmed_spatial_match:
            status = "ambiguous"
        else:
            status = "consistent"

        all_decl_zones = sorted({z for raw, _ in desc_candidates for z in extract_spatial_zones(raw)})
        all_doc_zones = sorted({z for raw, _ in doc_candidates for z in extract_spatial_zones(raw)})
        all_source_refs: dict[str, str] = {}
        for _, ev in (*desc_candidates, *doc_candidates):
            if ev is not None:
                all_source_refs[ev.evidence_id] = ev.source_ref
        for ev in used_vis_evs:
            all_source_refs[ev.evidence_id] = ev.source_ref

        result_dict: dict[str, Any] = {
            "declared_zones": all_decl_zones,
            "documented_zones": all_doc_zones,
            "visual_zones": [sorted(vz) for vz in vis_sets],
            "description_vs_document_conflict": doc_conflict,
            "visual_conflicts": visual_conflicts,
            "description_vs_document_evidence_ids": doc_cmp_ids,
            "visual_conflict_evidence_ids": vis_conflict_ids,
            "source_refs": all_source_refs,
            "status": status,
        }
        if len(doc_pair_results) > 1 or len(desc_candidates) > 1 or len(doc_candidates) > 1:
            result_dict["ambiguous_candidates"] = True
            result_dict["description_vs_document_candidate_pairs"] = doc_pair_results
            result_dict["visual_conflict_candidate_pairs"] = vis_conflict_pairs
        if not doc_candidates and not vis_sets and inconclusive_visual_ids:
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
