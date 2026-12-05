"""
Prompt loader and hardened Gemini structured-JSON client with Pydantic repair,
PII redaction, exponential backoff, circuit breaker, quota, and deterministic fallback.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from backend.app.config import get_settings
from backend.app.services.cache_pubsub import shared_cache_store

logger = logging.getLogger("nutricircle.llm")

T = TypeVar("T", bound=BaseModel)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s\-]{8,14}\d)(?!\d)")
_SENSITIVE_KEYS = frozenset(
    {
        "email",
        "phone",
        "mobile",
        "full_name",
        "password",
        "password_hash",
        "access_token",
        "token",
        "api_key",
        "allergies",
        "allergies_enforced",
        "intolerances",
        "medical_notes",
    }
)

_PROMPT_META_CACHE: dict[str, tuple[str, str, str]] = {}


class AIQuotaExceededError(RuntimeError):
    """Raised when a user exceeds their configured per-day Gemini API call quota."""

    def __init__(self, message: str = "Daily AI usage quota reached; please try again tomorrow.") -> None:
        super().__init__(message)
        self.status_code = 429


@dataclass
class LLMResult:
    """Structured outcome returned by StructuredLLMClient.generate()."""

    data: BaseModel | None
    source: Literal["gemini", "fallback"]
    latency_ms: float
    prompt_version: str
    prompt_hash: str
    error_code: str | None = None
    degraded: bool = False
    cached: bool = False


def load_agent_prompt_meta(prompt_filename: str) -> tuple[str, str, str]:
    """Load system prompt from `/prompts/<file>`, parse version header, and log SHA-256 hash."""
    path = Path(get_settings().prompts_dir) / prompt_filename
    if not path.exists():
        raise FileNotFoundError(f"Missing agent prompt file: {path}")
    text = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    version = "1.0.0"
    for line in text.splitlines()[:5]:
        if line.strip().upper().startswith("# PROMPT_VERSION:"):
            version = line.split(":", 1)[1].strip()
            break

    cached = _PROMPT_META_CACHE.get(prompt_filename)
    if cached is None or cached[2] != digest:
        _PROMPT_META_CACHE[prompt_filename] = (text, version, digest)
        logger.info("Prompt loaded | name=%s version=%s hash=%s", prompt_filename, version, digest)
    return text, version, digest


def load_agent_prompt(prompt_filename: str) -> str:
    """Return prompt content while ensuring hash & version metadata are logged."""
    text, _, _ = load_agent_prompt_meta(prompt_filename)
    return text


def redact_pii(value: Any) -> Any:
    """Recursively strip/mask PII and raw allergy profiles before any outbound LLM request."""
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            low = str(k).lower()
            if low in ("allergies", "allergies_enforced", "intolerances", "medical_notes"):
                cnt = len(v) if isinstance(v, (list, tuple, set)) else (1 if v else 0)
                sanitized["dietary_safety_code"] = f"HARD_FILTER_ACTIVE_{cnt}"
            elif low in _SENSITIVE_KEYS:
                sanitized[k] = "[REDACTED]"
            else:
                sanitized[k] = redact_pii(v)
        return sanitized
    if isinstance(value, list):
        return [redact_pii(item) for item in value]
    if isinstance(value, str):
        masked = _EMAIL_RE.sub("[EMAIL_REDACTED]", value)
        masked = _PHONE_RE.sub("[PHONE_REDACTED]", masked)
        return masked
    return value


def _sanitize_gemini_schema(schema: dict[str, Any], defs: dict[str, Any] | None = None) -> dict[str, Any]:
    """Convert Pydantic JSON Schema into Gemini `responseSchema` format (no $defs/additionalProperties)."""
    if defs is None:
        defs = schema.get("$defs", {})

    if "$ref" in schema:
        ref_name = str(schema["$ref"]).split("/")[-1]
        return _sanitize_gemini_schema(dict(defs.get(ref_name, {})), defs=defs)

    out: dict[str, Any] = {}
    if "anyOf" in schema:
        non_null = [s for s in schema["anyOf"] if s.get("type") != "null"]
        chosen = _sanitize_gemini_schema(non_null[0], defs=defs) if non_null else {"type": "string"}
        chosen["nullable"] = True
        return chosen

    for k, v in schema.items():
        if k in ("$defs", "$schema", "additionalProperties", "title", "default"):
            continue
        if k == "properties" and isinstance(v, dict):
            out["properties"] = {pk: _sanitize_gemini_schema(pv, defs=defs) for pk, pv in v.items()}
        elif k == "items" and isinstance(v, dict):
            out["items"] = _sanitize_gemini_schema(v, defs=defs)
        elif k == "const":
            out["enum"] = [v]
        else:
            out[k] = v

    if "type" not in out and "enum" in out:
        val = out["enum"][0]
        out["type"] = "boolean" if isinstance(val, bool) else ("number" if isinstance(val, (int, float)) else "string")
    return out


class StructuredLLMClient:
    """Hardened Gemini REST client with structured responseSchema validation, repair, and circuit breaker."""

    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        circuit_threshold: int = 3,
        circuit_cooldown_s: float = 60.0,
    ) -> None:
        settings = get_settings()
        self.api_key = settings.gemini_api_key.strip()
        self.model = settings.gemini_model.strip()
        self.timeout_s = max(1.0, float(settings.gemini_timeout_s))
        self.max_retries = max(0, int(settings.gemini_max_retries))
        self.ai_mode = settings.ai_mode.strip().lower()
        self.daily_quota = max(1, int(settings.ai_daily_quota_per_user))
        self._transport = transport
        self.circuit_threshold = max(1, int(circuit_threshold))
        self.circuit_cooldown_s = float(circuit_cooldown_s)
        self._failure_count = 0
        self._circuit_open_until = 0.0

    def reset_circuit_breaker(self) -> None:
        self._failure_count = 0
        self._circuit_open_until = 0.0

    @property
    def is_circuit_open(self) -> bool:
        return time.monotonic() < self._circuit_open_until

    @property
    def is_live_enabled(self) -> bool:
        if self.ai_mode == "offline":
            return False
        return bool(self.api_key) and not self.is_circuit_open

    def _record_failure(self) -> None:
        self._failure_count += 1
        if self._failure_count >= self.circuit_threshold:
            self._circuit_open_until = time.monotonic() + self.circuit_cooldown_s
            logger.warning(
                "LLM circuit breaker opened | failures=%d cooldown_s=%.1f",
                self._failure_count,
                self.circuit_cooldown_s,
            )

    def _record_success(self) -> None:
        self._failure_count = 0
        self._circuit_open_until = 0.0

    def _call_gemini_http(
        self,
        system_prompt: str,
        user_payload: dict[str, Any],
        response_schema: dict[str, Any],
    ) -> tuple[str | None, str | None]:
        """Execute HTTP POST with exponential backoff + jitter on 429/5xx/timeouts."""
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": json.dumps(user_payload, ensure_ascii=False)}],
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
                "responseSchema": response_schema,
            },
        }

        last_err = "unknown_error"
        for attempt in range(self.max_retries + 1):
            try:
                client_kwargs: dict[str, Any] = {"timeout": self.timeout_s}
                if self._transport is not None:
                    client_kwargs["transport"] = self._transport
                with httpx.Client(**client_kwargs) as client:
                    resp = client.post(url, params={"key": self.api_key}, json=body)

                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates") or []
                    parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
                    text = parts[0].get("text") if parts and isinstance(parts[0], dict) else None
                    if not text or not str(text).strip():
                        return None, "empty_response"
                    return str(text), None

                if resp.status_code in (429, 500, 502, 503, 504):
                    last_err = f"http_{resp.status_code}"
                    if attempt < self.max_retries:
                        delay = min(1.5, (0.08 * (2**attempt)) + random.uniform(0.01, 0.05))
                        time.sleep(delay)
                        continue
                    return None, last_err

                return None, f"http_{resp.status_code}"
            except httpx.TimeoutException:
                last_err = "timeout"
                if attempt < self.max_retries:
                    time.sleep(0.05 * (attempt + 1))
                    continue
                return None, last_err
            except httpx.HTTPError:
                last_err = "http_transport_error"
                if attempt < self.max_retries:
                    time.sleep(0.05 * (attempt + 1))
                    continue
                return None, last_err
            except Exception:
                return None, "unexpected_client_error"
        return None, last_err

    def generate(
        self,
        prompt_name: str,
        payload: dict[str, Any],
        schema: type[T],
        *,
        user_id: str | None = None,
        cache_public: bool = False,
    ) -> LLMResult:
        """
        Generate strict schema-validated JSON via Gemini with PII redaction,
        single-repair retry, Redis/TTL caching for non-private queries, and clean fallback.
        """
        t0 = time.perf_counter()
        system_prompt, prompt_version, prompt_hash = load_agent_prompt_meta(prompt_name)

        def _finish(
            *,
            data: BaseModel | None,
            source: Literal["gemini", "fallback"],
            error_code: str | None = None,
            degraded: bool = False,
            cached: bool = False,
        ) -> LLMResult:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            logger.info(
                "LLM call | prompt=%s version=%s hash=%s source=%s status=%s latency_ms=%.2f",
                prompt_name,
                prompt_version,
                prompt_hash,
                source,
                error_code or "ok",
                latency_ms,
            )
            return LLMResult(
                data=data,
                source=source,
                latency_ms=latency_ms,
                prompt_version=prompt_version,
                prompt_hash=prompt_hash,
                error_code=error_code,
                degraded=degraded,
                cached=cached,
            )

        if self.ai_mode == "offline":
            return _finish(data=None, source="fallback", error_code="offline_mode", degraded=False)

        if not self.api_key:
            return _finish(
                data=None,
                source="fallback",
                error_code="missing_api_key",
                degraded=(self.ai_mode == "live"),
            )

        if self.is_circuit_open:
            return _finish(data=None, source="fallback", error_code="circuit_open", degraded=True)

        safe_payload = redact_pii(payload)
        cache_key = ""
        if cache_public:
            canonical = json.dumps(safe_payload, sort_keys=True, ensure_ascii=False)
            input_hash = hashlib.sha256(f"{prompt_version}:{prompt_hash}:{canonical}".encode()).hexdigest()[:24]
            cache_key = f"llm_cache:{prompt_name}:{input_hash}"
            cached_raw = shared_cache_store.get_json(cache_key)
            if isinstance(cached_raw, dict):
                try:
                    parsed_cached = schema.model_validate(cached_raw)
                    return _finish(data=parsed_cached, source="gemini", degraded=False, cached=True)
                except ValidationError:
                    pass

        if user_id:
            allowed, _ = shared_cache_store.consume_daily_quota("gemini", user_id, self.daily_quota)
            if not allowed:
                raise AIQuotaExceededError()

        gemini_schema = _sanitize_gemini_schema(schema.model_json_schema())
        raw_text, err_code = self._call_gemini_http(system_prompt, safe_payload, gemini_schema)
        if raw_text is None:
            self._record_failure()
            return _finish(data=None, source="fallback", error_code=err_code, degraded=True)

        # First validation pass + single schema repair retry on malformed JSON or Pydantic ValidationError
        validation_err_detail = ""
        for repair_pass in range(2):
            candidate_text = raw_text
            if repair_pass == 1:
                repair_payload = {
                    **safe_payload,
                    "_schema_repair_instruction": (
                        f"Your prior JSON failed validation ({validation_err_detail}). "
                        "Return ONLY valid JSON matching the exact schema with no extra keys."
                    ),
                }
                retry_text, retry_err = self._call_gemini_http(system_prompt, repair_payload, gemini_schema)
                if retry_text is None:
                    self._record_failure()
                    return _finish(data=None, source="fallback", error_code=retry_err or "repair_failed", degraded=True)
                candidate_text = retry_text

            try:
                parsed_json = json.loads(candidate_text)
                validated = schema.model_validate(parsed_json)
                self._record_success()
                if cache_public and cache_key:
                    shared_cache_store.set_json(cache_key, validated.model_dump(mode="json"), ttl_seconds=300)
                return _finish(data=validated, source="gemini", degraded=False)
            except json.JSONDecodeError as exc:
                validation_err_detail = f"Invalid JSON: {exc.msg}"
                err_code = "malformed_json"
            except ValidationError as exc:
                validation_err_detail = exc.errors()[0].get("msg", "schema validation error")
                err_code = "schema_mismatch"

        self._record_failure()
        return _finish(data=None, source="fallback", error_code=err_code or "validation_failed", degraded=True)

    def generate_json(self, system_prompt: str, user_payload: dict[str, Any]) -> dict[str, Any] | None:
        """Legacy helper retained for compatibility; callers should prefer `generate(prompt_name, ...)`."""
        if not self.is_live_enabled:
            return None
        safe_payload = redact_pii(user_payload)
        raw, _ = self._call_gemini_http(system_prompt, safe_payload, {"type": "object"})
        if not raw:
            self._record_failure()
            return None
        try:
            parsed = json.loads(raw)
            self._record_success()
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            self._record_failure()
            return None
