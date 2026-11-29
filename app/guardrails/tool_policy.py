"""Tool authorization: which agent may call which tool, and which tools are
privileged (require a recorded human approval before execution)."""

from __future__ import annotations

TOOL_PERMISSIONS: dict[str, set[str]] = {
    "incident_agent": {"search_incidents", "get_incident", "search_policies"},
    "access_agent": {
        "get_user_context",
        "search_policies",
        "evaluate_access_risk",
        "create_access_request",
    },
    "executor": {"grant_entitlement", "reject_access_request"},
}

PRIVILEGED_TOOLS = {"grant_entitlement"}


class ToolNotAuthorizedError(PermissionError):
    pass


def authorize_tool(agent: str, tool: str, *, approved: bool = False) -> None:
    allowed = TOOL_PERMISSIONS.get(agent, set())
    if tool not in allowed:
        raise ToolNotAuthorizedError(f"Agent '{agent}' may not call '{tool}'")
    if tool in PRIVILEGED_TOOLS and not approved:
        raise ToolNotAuthorizedError(
            f"Tool '{tool}' is privileged and requires a recorded approval"
        )
