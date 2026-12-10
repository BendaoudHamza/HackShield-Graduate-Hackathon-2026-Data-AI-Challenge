"""Interface LLM indépendante du fournisseur + adaptateur HTTP OpenAI-compatible et backend local."""

import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from vericlaim.analysis.consistency import analyze_evidence_consistency
from vericlaim.schemas.claim import IngestionError
from vericlaim.schemas.evidence import (
    ConsistencyReport,
    Evidence,
    EvidenceStore,
    FraudAssessment,
)

logger = logging.getLogger(__name__)
_RETRY_AFTER_BODY_RE = re.compile(r"try again in ([0-9]+(?:\.[0-9]+)?)s", re.IGNORECASE)
_SECRET_REDACT_RE = re.compile(r"\b(?:(?:org|gsk|sk)[_-][A-Za-z0-9_-]+|AIza[A-Za-z0-9_-]+)\b")


def _sanitize_provider_text(text: str) -> str:
    """Masque clés API, tokens et identifiants privés d'organisation avant log ou erreur."""
    return _SECRET_REDACT_RE.sub("[REDACTED]", text)


def _extract_retry_delay_seconds(exc: urllib.error.HTTPError, detail: str) -> float:
    header_val = exc.headers.get("Retry-After") if exc.headers else None
    if header_val:
        try:
            return min(20.0, max(1.0, float(header_val)))
        except ValueError:
            pass
    match = _RETRY_AFTER_BODY_RE.search(detail)
    if match:
        return min(20.0, max(1.0, float(match.group(1)) + 0.5))
    return 5.0


class LLMProviderError(IngestionError):
    """Erreur explicite d'appel ou de configuration du fournisseur LLM."""


def load_env_file(env_path: Path | str = ".env") -> dict[str, str]:
    """Charge les paires CLE=VALEUR d'un fichier .env local sans dépendance externe."""
    path = Path(env_path)
    if not path.is_file():
        return {}

    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        if key:
            values[key] = val
    return values


class ToolCallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    extra_content: dict[str, Any] | None = None


class LLMResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str | None = None
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    http_429_count: int = 0
    retry_count: int = 0
    retry_sleep_seconds: float = 0.0


class LLMBackend(Protocol):
    """Contrat minimal agnostique au fournisseur (OpenAI, Gemini, Mistral, Ollama, mock)."""

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse: ...


class OpenAICompatibleLLMBackend:
    """Client HTTP léger (stdlib uniquement) compatible /v1/chat/completions."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float = 30.0,
        max_rate_limit_retries: int = 0,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("LLM_API_KEY", "")
        self.model = model if model is not None else os.environ.get("LLM_MODEL", "")
        self.base_url = (
            base_url
            if base_url is not None
            else os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_rate_limit_retries = max_rate_limit_retries

    @classmethod
    def from_env(
        cls,
        env_path: Path | str = ".env",
        *,
        timeout_seconds: float = 30.0,
        max_rate_limit_retries: int = 2,
    ) -> "OpenAICompatibleLLMBackend":
        """Construit le backend depuis les variables d'environnement ou un fichier .env."""
        file_vars = load_env_file(env_path)
        api_key = os.environ.get("LLM_API_KEY") or file_vars.get("LLM_API_KEY", "")
        model = os.environ.get("LLM_MODEL") or file_vars.get("LLM_MODEL", "")
        base_url = (
            os.environ.get("LLM_BASE_URL")
            or file_vars.get("LLM_BASE_URL")
            or "https://api.openai.com/v1"
        )
        return cls(
            api_key=api_key,
            model=model,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            max_rate_limit_retries=max_rate_limit_retries,
        )

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        if not self.model.strip():
            raise LLMProviderError(
                "extraction_failed",
                "Modèle LLM non configuré (paramètre 'model' ou variable LLM_MODEL).",
            )
        if not self.api_key.strip():
            raise LLMProviderError(
                "extraction_failed",
                "Clé API LLM non configurée (paramètre 'api_key' ou variable LLM_API_KEY).",
            )

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.0,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        attempt = 0
        http_429_count = 0
        retry_sleep_seconds = 0.0
        while True:
            req = urllib.request.Request(
                f"{self.base_url}/chat/completions",
                data=json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.api_key}",
                    "User-Agent": "VeriClaim/0.1",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                raw_detail = exc.read().decode("utf-8", errors="replace")[:300]
                detail = _sanitize_provider_text(raw_detail)
                if exc.code == 429:
                    http_429_count += 1
                    if attempt < self.max_rate_limit_retries:
                        attempt += 1
                        delay = _extract_retry_delay_seconds(exc, raw_detail)
                        retry_sleep_seconds += delay
                        logger.warning(
                            "Limitation de débit HTTP 429 du fournisseur LLM, nouvel essai dans %.1f s (tentative %s/%s).",
                            delay,
                            attempt,
                            self.max_rate_limit_retries,
                        )
                        time.sleep(delay)
                        continue
                raise LLMProviderError(
                    "extraction_failed",
                    f"Erreur HTTP {exc.code} du fournisseur LLM : {detail}",
                ) from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
                raise LLMProviderError(
                    "extraction_failed",
                    f"Échec d'appel au fournisseur LLM : {_sanitize_provider_text(str(exc))}",
                ) from exc

        choices = body.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise LLMProviderError("extraction_failed", "Réponse LLM sans choix exploitable.")
        message = choices[0].get("message") or {}

        parsed_calls: list[ToolCallRequest] = []
        raw_tool_calls = message.get("tool_calls") or []
        for raw_call in raw_tool_calls:
            fn = raw_call.get("function") or {}
            raw_args = fn.get("arguments", "{}")
            try:
                if raw_args is None or raw_args == "":
                    args = {}
                elif isinstance(raw_args, str):
                    args = json.loads(raw_args)
                else:
                    args = dict(raw_args)
            except (json.JSONDecodeError, TypeError) as exc:
                raise LLMProviderError(
                    "extraction_failed", f"Arguments d'outil LLM invalides : {exc}"
                ) from exc
            extra_content = raw_call.get("extra_content")
            parsed_calls.append(
                ToolCallRequest(
                    id=str(raw_call.get("id", "call-1")),
                    name=str(fn.get("name", "")),
                    arguments=args,
                    extra_content=extra_content if isinstance(extra_content, dict) else None,
                )
            )

        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        return LLMResponse(
            content=message.get("content"),
            tool_calls=parsed_calls,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            http_429_count=http_429_count,
            retry_count=attempt,
            retry_sleep_seconds=round(retry_sleep_seconds, 2),
        )


class DeterministicToolUsingBackend:
    """Backend local sans réseau exploitant les outils Python pour une exécution reproductible.

    Tour 1 : émet des appels structurés aux outils pertinents selon le contenu de l'EvidenceStore.
    Tour 2 : synthétise une sortie JSON conforme aux modèles Pydantic et validée par les outils.
    """

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> LLMResponse:
        context = self._extract_initial_context(messages)
        store = self._reconstruct_store(context)
        description = self._extract_description(context, store)
        has_tool_results = any(m.get("role") == "tool" for m in messages) or bool(
            context.get("precomputed_tool_results")
        )

        if not has_tool_results:
            calls = self._plan_tool_calls(description, store)
            return LLMResponse(tool_calls=calls)

        analysis = analyze_evidence_consistency(store)
        rel_map = analysis.relevance_by_id()
        payload = {
            "incident_category": analysis.incident_category,
            "relevance_assessments": [
                {
                    "evidence_id": rel.evidence_id,
                    "status": rel.status,
                    "reason": rel.reason,
                    "evidence_domain": rel.evidence_domain,
                }
                for rel in analysis.relevance
            ],
            "consistency_findings": [
                {
                    "check": f.check,
                    "outcome": f.outcome,
                    "message": f.message,
                    "evidence_ids": [
                        eid
                        for eid in f.evidence_ids
                        if not (
                            f.outcome == "inconsistent"
                            and rel_map.get(eid) is not None
                            and rel_map[eid].status != "relevant"
                        )
                    ],
                    "excluded_evidence_ids": f.excluded_evidence_ids,
                }
                for f in analysis.findings
            ],
            "limitations": [
                "Analyse produite par le backend local déterministe utilisant les outils Python (aucun appel LLM externe)."
            ],
        }
        return LLMResponse(content=json.dumps(payload, ensure_ascii=False))

    @staticmethod
    def _reconstruct_store(context: dict[str, Any]) -> EvidenceStore:
        if "evidence_store" in context:
            return EvidenceStore.model_validate(context["evidence_store"])
        issues = list(context.get("ingestion_issues") or [])
        evidences = [
            Evidence.model_validate(
                {
                    "evidence_id": item["evidence_id"],
                    "source_type": item["source_type"],
                    "source_ref": item.get("source_ref", ""),
                    "claim": item.get("claim") or f"Preuve {item['evidence_id']}",
                    "confidence": item.get("confidence", 1.0),
                    "attributes": item.get("attributes", {}),
                }
            )
            for item in context["evidences"]
        ]
        return EvidenceStore(
            claim_id=context["claim_id"],
            domain="auto",
            evidences=evidences,
            fraud=FraudAssessment(score=0.0, signals=[]),
            consistency=ConsistencyReport(
                status="ambiguous" if issues else "consistent",
                issues=issues,
            ),
        )

    @staticmethod
    def _extract_description(context: dict[str, Any], store: EvidenceStore) -> str:
        if "description" in context and context["description"]:
            return str(context["description"])
        if "claim" in context:
            return str(context["claim"]["incident"]["description"])
        for ev in store.evidences:
            if ev.source_type == "form" and "description" in ev.attributes:
                return str(ev.attributes["description"])
        return ""

    @staticmethod
    def _extract_initial_context(messages: list[dict[str, Any]]) -> dict[str, Any]:
        for msg in messages:
            if msg.get("role") == "user":
                return json.loads(msg["content"])
        raise LLMProviderError("extraction_failed", "Contexte utilisateur introuvable.")

    @staticmethod
    def _plan_tool_calls(description: str, store: EvidenceStore) -> list[ToolCallRequest]:
        calls = [
            ToolCallRequest(
                id="call-lex",
                name="analyze_text_lexically",
                arguments={"text": description},
            ),
            ToolCallRequest(
                id="call-dates",
                name="compare_dates",
                arguments={},
            ),
            ToolCallRequest(
                id="call-amounts",
                name="compare_amounts",
                arguments={},
            ),
            ToolCallRequest(
                id="call-locations",
                name="compare_damage_locations",
                arguments={},
            ),
        ]
        if any(ev.source_type == "image" for ev in store.evidences):
            calls.append(ToolCallRequest(id="call-svg", name="get_svg_analysis", arguments={}))
        calls.append(
            ToolCallRequest(
                id="call-validate",
                name="validate_evidence_references",
                arguments={"evidence_ids": [ev.evidence_id for ev in store.evidences]},
            )
        )
        return calls
