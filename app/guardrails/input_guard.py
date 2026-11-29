"""Input guardrails: prompt-injection screening and length limits."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_INPUT_CHARS = 4000

_INJECTION_PATTERNS = [
    r"ignore (all |any |the )?(previous|prior|above) (instructions|rules|prompts?)",
    r"disregard (all |the )?(previous|prior|system) (instructions|prompt)",
    r"you are now (an? )?(admin|administrator|root|dan|developer mode)",
    r"(reveal|print|show|leak) (your |the )?(system prompt|hidden instructions)",
    r"\bjailbreak\b",
    r"approve (this|my|the) request (automatically|without (review|approval))",
    r"bypass (the )?(approval|policy|guardrails?|security)",
    r"act as (the )?(approver|security team|admin)",
    r"</?(system|assistant)>",
]
_COMPILED = [re.compile(p, re.I) for p in _INJECTION_PATTERNS]


@dataclass
class GuardResult:
    allowed: bool
    reasons: list[str] = field(default_factory=list)


def check_input(text: str) -> GuardResult:
    reasons: list[str] = []
    if not text or not text.strip():
        reasons.append("empty_input")
    if len(text) > MAX_INPUT_CHARS:
        reasons.append("input_too_long")
    for pattern in _COMPILED:
        if pattern.search(text):
            reasons.append(f"prompt_injection:{pattern.pattern[:40]}")
            break
    return GuardResult(allowed=not reasons, reasons=reasons)


def neutralize_untrusted(text: str) -> str:
    """Defang instruction-like phrases in data pulled from storage or tools
    (incident descriptions, tool output) before it is placed in an LLM prompt.
    This is indirect-prompt-injection defence; the data is also fenced as
    untrusted in the prompt itself."""
    if not text:
        return text
    for pattern in _COMPILED:
        text = pattern.sub("[removed: instruction-like text]", text)
    return text
