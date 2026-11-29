"""MCP server exposing incident, policy and access tools with audit logging.

Note: approval is deliberately NOT exposed as an MCP tool. Privileged
decisions go through the LangGraph human-approval step / REST API, so an
MCP client (or a prompt-injected agent) cannot approve access by itself.
"""

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from mcp.server import MCPServer  # noqa: E402

from app.agents.risk_engine import assess  # noqa: E402
from app.rag.retriever import get_retriever  # noqa: E402
from app.services import access_service, audit_service, incident_service  # noqa: E402

mcp = MCPServer("IT Operations Server")


def _audit(tool: str, args: dict, decision: str) -> None:
    audit_service.write_audit(actor="mcp-client", agent="mcp", tool=tool, arguments=args, decision=decision)


@mcp.tool()
def search_incidents(query: str, limit: int = 10) -> list[dict]:
    """Search IT incidents by keywords in title or description (max 50 results)."""
    result = incident_service.search_incidents(query, limit=limit)
    _audit("search_incidents", {"query": query}, f"hits={len(result)}")
    return result


@mcp.tool()
def get_incident(incident_id: int) -> dict:
    """Retrieve a specific IT incident by numeric ID."""
    incident = incident_service.get_incident(incident_id)
    _audit("get_incident", {"incident_id": incident_id}, "found" if incident else "not_found")
    return incident or {"error": f"Incident {incident_id} was not found."}


@mcp.tool()
def create_incident(title: str, description: str, priority: str) -> dict:
    """Create a new IT incident. Priority must be P1, P2, P3 or P4."""
    try:
        result = incident_service.create_incident(title, description, priority)
    except ValueError as error:
        _audit("create_incident", {"title": title, "priority": priority}, "invalid")
        return {"error": str(error)}
    _audit("create_incident", {"title": title, "priority": priority}, f"created:{result['id']}")
    return result


@mcp.tool()
def search_policies(query: str, top_k: int = 3) -> list[dict]:
    """Search enterprise access and incident policies; returns cited sections."""
    hits = get_retriever().search(query, top_k=max(1, min(top_k, 8)))
    return [{"citation": h.chunk.citation, "text": h.chunk.text} for h in hits]


@mcp.tool()
def evaluate_access_request(user_id: int, resource: str, requested_role: str, justification: str = "") -> dict:
    """Dry-run the policy risk engine for a prospective access request."""
    ctx = access_service.get_user_context(user_id)
    if ctx is None:
        return {"error": f"User {user_id} was not found."}
    risk = assess(
        department=ctx["department"], is_active=ctx["is_active"], resource=resource,
        requested_role=requested_role, justification=justification, existing=ctx["entitlements"],
    )
    _audit("evaluate_access_request", {"user_id": user_id, "resource": resource}, f"risk_{risk.tier}")
    return risk.to_dict()


@mcp.tool()
def create_access_request(user_id: int, resource: str, requested_role: str, justification: str = "") -> dict:
    """Create a pending access request; risk is computed by the policy engine."""
    ctx = access_service.get_user_context(user_id)
    if ctx is None:
        return {"error": f"User {user_id} was not found."}
    risk = assess(
        department=ctx["department"], is_active=ctx["is_active"], resource=resource,
        requested_role=requested_role, justification=justification, existing=ctx["entitlements"],
    )
    try:
        result = access_service.create_access_request(
            user_id=user_id, resource=resource, requested_role=requested_role, risk=risk.tier,
            justification=justification, risk_score=risk.score,
            policy_citations=sorted({h["citation"] for h in risk.rule_hits}),
        )
    except ValueError as error:
        return {"error": str(error)}
    _audit("create_access_request", {"user_id": user_id, "resource": resource}, f"pending:{result['id']}")
    return result


@mcp.tool()
def get_access_request(request_id: int) -> dict:
    """Retrieve an access request by ID."""
    request = access_service.get_access_request(request_id)
    return request or {"error": f"Access request {request_id} was not found."}


def main():
    mcp.run()


if __name__ == "__main__":
    main()
