"""LLM access layer with timeouts, retries and a deterministic offline mode.

Every prompt is PII-redacted before it leaves the process. In "offline" mode
(the default, used in tests and CI) responses are produced by templates so the
whole graph runs without network access or API keys.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Protocol

from app.config import get_settings
from app.guardrails.pii import redact

log = logging.getLogger(__name__)


class ChatModel(Protocol):
    def complete(self, system: str, user: str) -> str: ...


class OfflineModel:
    """Deterministic stand-in for a chat model."""

    def complete(self, system: str, user: str) -> str:
        if "CLASSIFY" in system:
            text = user.lower()
            access_words = ("access", "permission", "role", "grant", "admin", "read-only")
            incident_words = ("incident", "outage", "down", "slow", "error", "failing", "vpn")
            if any(w in text for w in access_words):
                return json.dumps({"intent": "access_request"})
            if any(w in text for w in incident_words):
                return json.dumps({"intent": "incident"})
            return json.dumps({"intent": "unknown"})
        if "EXTRACT" in system:
            resource = re.search(r"\b([a-z]+-(?:db|api|k8s|admin|env|support))\b|\bwiki\b", user)
            role = re.search(
                r"\b(read-only|reader|viewer|writer|operator|developer|editor|admin|owner|dba|cluster-admin|security-admin)\b",
                user,
                re.I,
            )
            return json.dumps(
                {
                    "resource": resource.group(0) if resource else None,
                    "requested_role": role.group(1).lower() if role else None,
                }
            )
        # Summaries / explanations: echo the structured facts in prose.
        return "Summary: " + user.split("FACTS:", 1)[-1].strip()[:1200]


class LangChainModel:
    def __init__(self, llm: Any) -> None:
        self._llm = llm

    def complete(self, system: str, user: str) -> str:
        from langchain_core.messages import HumanMessage, SystemMessage

        result = self._llm.invoke([SystemMessage(system), HumanMessage(user)])
        return str(result.content)


def _build_model() -> ChatModel:
    s = get_settings()
    provider = s.llm_provider.lower()
    if provider == "offline":
        return OfflineModel()
    if provider == "openai":
        from langchain_openai import ChatOpenAI

        return LangChainModel(
            ChatOpenAI(model=s.llm_model, api_key=s.openai_api_key, timeout=s.llm_timeout_seconds, temperature=0)
        )
    if provider == "azure":
        from langchain_openai import AzureChatOpenAI

        return LangChainModel(
            AzureChatOpenAI(
                azure_endpoint=s.azure_openai_endpoint,
                api_key=s.azure_openai_api_key,
                azure_deployment=s.azure_openai_deployment,
                api_version=s.azure_openai_api_version,
                timeout=s.llm_timeout_seconds,
                temperature=0,
            )
        )
    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return LangChainModel(
            ChatGoogleGenerativeAI(model=s.llm_model, google_api_key=s.gemini_api_key, temperature=0)
        )
    raise ValueError(f"Unknown LLM_PROVIDER '{s.llm_provider}'")


_model: ChatModel | None = None
_fallback = OfflineModel()


def get_model() -> ChatModel:
    global _model
    if _model is None:
        _model = _build_model()
    return _model


def set_model(model: ChatModel | None) -> None:
    """Override the model (used by tests to inject failures)."""
    global _model
    _model = model


def complete(system: str, user: str, *, metrics: dict | None = None) -> str:
    """Call the model with PII redaction, retries with backoff, and fallback
    to the offline model if every attempt fails."""
    s = get_settings()
    safe_user, redactions = redact(user)
    if metrics is not None and redactions:
        metrics.setdefault("pii_redactions", {})
        for k, v in redactions.items():
            metrics["pii_redactions"][k] = metrics["pii_redactions"].get(k, 0) + v
    model = get_model()
    last_error: Exception | None = None
    for attempt in range(s.llm_max_retries + 1):
        start = time.perf_counter()
        try:
            out = model.complete(system, safe_user)
            if metrics is not None:
                metrics["llm_calls"] = metrics.get("llm_calls", 0) + 1
                metrics["llm_ms"] = metrics.get("llm_ms", 0.0) + (time.perf_counter() - start) * 1000
            return out
        except Exception as exc:  # network errors, rate limits, timeouts
            last_error = exc
            log.warning("LLM call failed (attempt %s): %s", attempt + 1, exc)
            time.sleep(min(0.05 * (2**attempt), 1.0))
    if metrics is not None:
        metrics["llm_fallbacks"] = metrics.get("llm_fallbacks", 0) + 1
    log.error("LLM unavailable, using offline fallback: %s", last_error)
    return _fallback.complete(system, safe_user)


def complete_json(system: str, user: str, *, metrics: dict | None = None) -> dict:
    raw = complete(system, user, metrics=metrics)
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        raw = _fallback.complete(system, redact(user)[0])
        match = re.search(r"\{.*\}", raw, re.S)
    try:
        return json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        return json.loads(_fallback.complete(system, redact(user)[0]))
