"""Deterministic, policy-aligned risk scoring for access requests.

The LLM never decides whether privileged access is granted. This engine
produces the score, the risk tier and the rule hits (each tied to a policy
citation); the LLM is only used to explain the decision in plain language.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

TIER_0 = {"production-db", "payments-api", "iam-admin", "prod-k8s"}
TIER_1 = {"finance-db", "hr-db", "staging-k8s"}
TIER_2 = {"it-support", "wiki", "test-env"}

DEPARTMENT_OWNERS = {"finance-db": "Finance", "hr-db": "HR"}

READ_ROLES = {"read-only", "reader", "viewer"}
WRITE_ROLES = {"writer", "operator", "developer", "editor"}
ADMIN_ROLES = {"admin", "owner", "security-admin", "dba", "cluster-admin"}


@dataclass
class RiskAssessment:
    score: float
    tier: str  # low | medium | high
    resource_tier: int
    auto_approvable: bool
    rule_hits: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "score": self.score,
            "tier": self.tier,
            "resource_tier": self.resource_tier,
            "auto_approvable": self.auto_approvable,
            "rule_hits": self.rule_hits,
        }


def resource_tier(resource: str) -> int:
    if resource in TIER_0:
        return 0
    if resource in TIER_1:
        return 1
    if resource in TIER_2:
        return 2
    return 1  # unknown resources are treated as sensitive by default


def role_level(role: str) -> str:
    role = role.lower()
    if role in ADMIN_ROLES:
        return "admin"
    if role in WRITE_ROLES:
        return "write"
    if role in READ_ROLES:
        return "read"
    return "write"  # unknown roles are treated as write


_REASON_MARKERS = (" for ", " to ", " because ", " so that ", "incident", "ticket", "inc-")


def has_business_reason(justification: str) -> bool:
    """A justification must be a sentence that states why (PAM-001 §3)."""
    text = f" {justification.strip().lower()} "
    # Remove the request itself ("access to wiki") so only the reason remains.
    text = re.sub(r"\b(access|permission|role)s? (to|on|in) \S+", " ", text)
    return len(text.strip()) >= 15 and any(m in text for m in _REASON_MARKERS)


def assess(
    *,
    department: str,
    is_active: bool,
    resource: str,
    requested_role: str,
    justification: str,
    existing: list[dict],
) -> RiskAssessment:
    hits: list[dict] = []
    score = 0.0
    tier_num = resource_tier(resource)
    level = role_level(requested_role)

    def hit(rule: str, points: float, citation: str) -> None:
        nonlocal score
        score += points
        hits.append({"rule": rule, "points": points, "citation": citation})

    if not is_active:
        hit("inactive_user", 100, "PAM-001 §1")

    hit(f"resource_tier_{tier_num}", {0: 40, 1: 20, 2: 0}[tier_num], "PAM-001 §2")
    hit(f"role_{level}", {"admin": 35, "write": 15, "read": 0}[level], "PAM-001 §3")

    if tier_num == 0 and level in {"write", "admin"}:
        hit("tier0_elevated_access", 25, "PAM-001 §2")

    owner = DEPARTMENT_OWNERS.get(resource)
    if owner and owner != department:
        hit("department_mismatch", 25, "PAM-001 §4")

    has_read = any(
        e["resource"] == resource and role_level(e["role"]) == "read" for e in existing
    )
    if level in {"write", "admin"} and not has_read and tier_num < 2:
        hit("no_prior_read_access", 10, "PAM-001 §3")

    reason_ok = has_business_reason(justification)
    if not reason_ok:
        hit("weak_justification", 15, "PAM-001 §3")

    already = any(
        e["resource"] == resource and e["role"] == requested_role for e in existing
    )
    if already:
        hit("duplicate_entitlement", 0, "PAM-001 §3")

    score = min(score, 100.0)
    tier = "high" if score >= 60 else "medium" if score >= 25 else "low"
    if tier_num == 0 and level == "admin":
        tier = "high"
    if owner and owner != department and tier == "low":
        tier = "medium"

    auto = (
        is_active
        and tier_num == 2
        and level == "read"
        and reason_ok
        and tier == "low"
    )
    return RiskAssessment(
        score=score, tier=tier, resource_tier=tier_num, auto_approvable=auto, rule_hits=hits
    )
