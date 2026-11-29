"""Structured logging, per-node latency tracing and optional Langfuse hookup."""

from __future__ import annotations

import functools
import json
import logging
import time
from typing import Any, Callable

from app.config import get_settings


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = {
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        extra = getattr(record, "fields", None)
        if extra:
            base.update(extra)
        return json.dumps(base, default=str)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(get_settings().log_level)


node_log = logging.getLogger("copilot.graph")


def traced(name: str) -> Callable:
    """Wrap a LangGraph node: record latency in state['trace'] and log it."""

    def deco(fn: Callable[[dict], Any]) -> Callable[[dict], Any]:
        @functools.wraps(fn)
        def wrapper(state: dict) -> Any:
            start = time.perf_counter()
            status = "ok"
            try:
                return_value = fn(state)
            except Exception as exc:
                status = "interrupted" if type(exc).__name__ == "GraphInterrupt" else "error"
                raise
            finally:
                ms = round((time.perf_counter() - start) * 1000, 2)
                node_log.info(
                    "node",
                    extra={"fields": {"node": name, "ms": ms, "status": status,
                                      "thread_id": state.get("thread_id")}},
                )
            entry = {"node": name, "ms": ms}
            if isinstance(return_value, dict):
                return_value = {**return_value, "trace": [entry]}
            return return_value

        return wrapper

    return deco


def langfuse_callbacks() -> list:
    """Return a Langfuse LangChain callback handler if credentials are set."""
    s = get_settings()
    if not (s.langfuse_public_key and s.langfuse_secret_key):
        return []
    try:
        from langfuse.langchain import CallbackHandler  # type: ignore

        return [CallbackHandler()]
    except Exception:
        return []
