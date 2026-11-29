from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class CopilotState(TypedDict, total=False):
    thread_id: str
    requester: str
    message: str
    # Optional structured fields (API callers may send them directly)
    resource: str | None
    requested_role: str | None
    justification: str

    intent: str
    guard: dict
    user_ctx: dict
    policy_hits: list[dict]
    risk: dict
    request_id: int
    approval_error: str | None
    decision: dict
    incident_findings: dict
    status: str  # blocked | needs_info | pending_approval | approved | auto_approved | rejected | answered
    response: str
    metrics: dict
    trace: Annotated[list[dict[str, Any]], operator.add]
