"""Append-only audit trail for every tool call and privileged decision."""

from __future__ import annotations

import json

from sqlalchemy import select

from app.database.database import SessionLocal
from app.database.models import AuditLog
from app.guardrails.pii import redact


def write_audit(
    *,
    actor: str,
    agent: str,
    tool: str,
    arguments: dict,
    decision: str,
    thread_id: str | None = None,
) -> int:
    payload, _ = redact(json.dumps(arguments, default=str, sort_keys=True))
    db = SessionLocal()
    try:
        row = AuditLog(
            user_id=actor,
            agent=agent,
            tool=tool,
            arguments=payload,
            decision=decision,
            thread_id=thread_id,
        )
        db.add(row)
        db.commit()
        return row.id
    finally:
        db.close()


def list_audit(thread_id: str | None = None, limit: int = 100) -> list[dict]:
    db = SessionLocal()
    try:
        stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
        if thread_id:
            stmt = stmt.where(AuditLog.thread_id == thread_id)
        return [
            {
                "id": r.id,
                "actor": r.user_id,
                "agent": r.agent,
                "tool": r.tool,
                "arguments": json.loads(r.arguments),
                "decision": r.decision,
                "thread_id": r.thread_id,
                "timestamp": r.timestamp.isoformat(),
            }
            for r in db.scalars(stmt)
        ]
    finally:
        db.close()
