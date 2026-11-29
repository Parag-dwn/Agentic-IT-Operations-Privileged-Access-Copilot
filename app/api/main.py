"""FastAPI service exposing the copilot graph with JWT auth and HITL approval."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.auth import current_user, issue_token, require_approver
from app.config import get_settings
from app.database.database import SessionLocal
from app.database.init_db import init_db
from app.database.models import AccessRequest
from app.graph.copilot_graph import build_graph, sqlite_checkpointer
from app.observability import configure_logging, langfuse_callbacks
from app.services.access_service import get_user_by_username
from app.services.audit_service import list_audit

_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph(sqlite_checkpointer())
    return _graph


def set_graph(graph) -> None:
    global _graph
    _graph = graph


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    init_db()
    yield


app = FastAPI(title="Agentic IT-Ops & Privileged Access Copilot", version="1.0.0", lifespan=lifespan)


class TokenRequest(BaseModel):
    username: str


class CopilotRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    resource: str | None = None
    requested_role: str | None = None
    justification: str | None = None


class DecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str = ""


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}, "callbacks": langfuse_callbacks()}


def _shape(thread_id: str, result: dict) -> dict:
    interrupts = result.get("__interrupt__") or []
    pending = interrupts[0].value if interrupts else None
    return {
        "thread_id": thread_id,
        "status": "pending_approval" if pending else result.get("status"),
        "response": result.get("response"),
        "request_id": result.get("request_id"),
        "risk": result.get("risk"),
        "pending_approval": pending,
        "incident_findings": result.get("incident_findings"),
        "trace": result.get("trace", []),
    }


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "llm_provider": get_settings().llm_provider}


@app.post("/auth/dev-token")
def dev_token(body: TokenRequest) -> dict:
    s = get_settings()
    if not s.enable_dev_auth or s.app_env not in {"development", "test"}:
        raise HTTPException(404)
    if get_user_by_username(body.username) is None:
        raise HTTPException(404, "Unknown user")
    return {"access_token": issue_token(body.username), "token_type": "bearer"}  # nosec B105 - OAuth token type, not a secret


@app.post("/copilot/requests")
def submit(body: CopilotRequest, user: dict = Depends(current_user)) -> dict:
    thread_id = str(uuid.uuid4())
    state = {
        "thread_id": thread_id,
        "requester": user["username"],  # identity comes from the token, not the body
        "message": body.message,
        "resource": body.resource,
        "requested_role": body.requested_role,
        "justification": body.justification or "",
        "trace": [],
    }
    result = get_graph().invoke(state, _config(thread_id))
    return _shape(thread_id, result)


@app.get("/copilot/threads/{thread_id}")
def thread(thread_id: str, user: dict = Depends(current_user)) -> dict:
    snap = get_graph().get_state({"configurable": {"thread_id": thread_id}})
    if not snap.values:
        raise HTTPException(404, "Thread not found")
    if snap.values.get("requester") != user["username"] and user["app_role"] not in {"approver", "admin"}:
        raise HTTPException(403, "Not your thread")
    result = dict(snap.values)
    if snap.interrupts:
        result["__interrupt__"] = snap.interrupts
    return {**_shape(thread_id, result), "next": list(snap.next)}


@app.post("/copilot/threads/{thread_id}/decision")
def decide(thread_id: str, body: DecisionRequest, approver: dict = Depends(require_approver)) -> dict:
    graph = get_graph()
    snap = graph.get_state({"configurable": {"thread_id": thread_id}})
    if not snap.interrupts:
        raise HTTPException(409, "Thread is not waiting for approval")
    result = graph.invoke(
        Command(resume={"approver": approver["username"], "decision": body.decision, "reason": body.reason}),
        _config(thread_id),
    )
    shaped = _shape(thread_id, result)
    if shaped["status"] == "pending_approval":
        raise HTTPException(403, shaped["pending_approval"].get("previous_error") or "Approval refused")
    return shaped


@app.get("/approvals/pending")
def pending(_: dict = Depends(require_approver)) -> list[dict]:
    db = SessionLocal()
    try:
        rows = db.scalars(select(AccessRequest).where(AccessRequest.status == "pending")).all()
        return [
            {"id": r.id, "user_id": r.user_id, "resource": r.resource, "role": r.requested_role,
             "risk": r.risk, "risk_score": r.risk_score, "thread_id": r.thread_id}
            for r in rows
        ]
    finally:
        db.close()


@app.get("/audit")
def audit(thread_id: str | None = None, _: dict = Depends(require_approver)) -> list[dict]:
    return list_audit(thread_id=thread_id)
