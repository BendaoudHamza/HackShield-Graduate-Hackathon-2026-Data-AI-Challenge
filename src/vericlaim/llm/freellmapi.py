"""FreeLLMAPI gateway health probe and ready-model discovery."""

from __future__ import annotations

import httpx
from pydantic import BaseModel, Field


class FreellmapiStatus(BaseModel):
    """Operational readiness snapshot of a local or remote FreeLLMAPI gateway."""

    base_url: str
    reachable: bool = False
    ready: bool = False
    ready_upstreams: int = 0
    reason: str | None = None
    ready_models: list[str] = Field(default_factory=list)
    vision_models: list[str] = Field(default_factory=list)


async def probe_freellmapi(
    gateway_url: str,
    *,
    api_key: str = "",
    timeout_seconds: float = 2.5,
    client: httpx.AsyncClient | None = None,
) -> FreellmapiStatus:
    """Probe /livez, /readyz, and optionally /v1/models?execution_status=ready."""
    base = gateway_url.strip().rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]

    status_out = FreellmapiStatus(base_url=base)
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=timeout_seconds)

    try:
        live_res = await http.get(f"{base}/livez")
        if live_res.status_code != 200:
            status_out.reason = f"livez_http_{live_res.status_code}"
            return status_out
        status_out.reachable = True

        ready_res = await http.get(f"{base}/readyz")
        ready_json = ready_res.json() if ready_res.content else {}
        if ready_res.status_code == 200 and ready_json.get("status") == "ok":
            status_out.ready = True
            status_out.ready_upstreams = int(ready_json.get("ready_upstreams", 0))
        else:
            fallback_reason = f"readyz_http_{ready_res.status_code}"
            status_out.reason = str(ready_json.get("reason") or fallback_reason)

        headers: dict[str, str] = {}
        if api_key.strip():
            headers["Authorization"] = f"Bearer {api_key.strip()}"

        try:
            models_res = await http.get(
                f"{base}/v1/models",
                params={"execution_status": "ready"},
                headers=headers,
            )
            if models_res.status_code == 200:
                payload = models_res.json()
                for row in payload.get("data", []):
                    mid = str(row.get("id", "")).strip()
                    if not mid:
                        continue
                    status_out.ready_models.append(mid)
                    if row.get("supports_vision") or "vision" in mid.lower() or "vl" in mid.lower():
                        status_out.vision_models.append(mid)
        except Exception:
            pass

        return status_out
    except Exception as exc:
        status_out.reason = f"unreachable: {exc.__class__.__name__}"
        return status_out
    finally:
        if owns_client:
            await http.aclose()
