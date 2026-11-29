from __future__ import annotations

import json

from sqlalchemy import select, update

from app.database.database import SessionLocal
from app.database.models import AccessRequest, Entitlement, User

ALLOWED_RISKS = {"low", "medium", "high"}


def _serialize_request(request: AccessRequest) -> dict:
    return {
        "id": request.id,
        "user_id": request.user_id,
        "resource": request.resource,
        "requested_role": request.requested_role,
        "justification": request.justification,
        "risk": request.risk,
        "risk_score": request.risk_score,
        "status": request.status,
        "approved_by": request.approved_by,
        "decision_reason": request.decision_reason,
        "policy_citations": json.loads(request.policy_citations or "[]"),
        "thread_id": request.thread_id,
    }


def get_user_context(user_id: int) -> dict | None:
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if user is None:
            return None
        ents = db.scalars(
            select(Entitlement).where(
                Entitlement.user_id == user_id, Entitlement.status == "active"
            )
        ).all()
        return {
            "id": user.id,
            "username": user.username,
            "department": user.department,
            "app_role": user.app_role,
            "is_active": user.is_active,
            "entitlements": [{"resource": e.resource, "role": e.role} for e in ents],
        }
    finally:
        db.close()


def get_user_by_username(username: str) -> dict | None:
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.username == username))
        return None if user is None else get_user_context(user.id)
    finally:
        db.close()


def create_access_request(
    user_id: int,
    resource: str,
    requested_role: str,
    risk: str,
    justification: str = "",
    risk_score: float | None = None,
    policy_citations: list[str] | None = None,
    thread_id: str | None = None,
) -> dict:
    if risk not in ALLOWED_RISKS:
        raise ValueError(
            f"Invalid risk '{risk}'. Allowed values: {sorted(ALLOWED_RISKS)}"
        )
    if not resource.strip() or not requested_role.strip():
        raise ValueError("Resource and requested role are required")

    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if user is None:
            raise ValueError(f"User {user_id} was not found")
        if not user.is_active:
            raise ValueError(f"User {user_id} is inactive")

        request = AccessRequest(
            user_id=user_id,
            resource=resource.strip(),
            requested_role=requested_role.strip(),
            justification=justification.strip(),
            risk=risk,
            risk_score=risk_score,
            status="pending",
            policy_citations=json.dumps(policy_citations or []),
            thread_id=thread_id,
        )
        db.add(request)
        db.commit()
        db.refresh(request)
        return _serialize_request(request)
    finally:
        db.close()


def get_access_request(request_id: int) -> dict | None:
    db = SessionLocal()
    try:
        request = db.get(AccessRequest, request_id)
        return None if request is None else _serialize_request(request)
    finally:
        db.close()


def _decide(
    request_id: int, decided_by: str, status: str, reason: str | None
) -> dict:
    if not decided_by.strip():
        raise ValueError("An approver is required")
    db = SessionLocal()
    try:
        request = db.get(AccessRequest, request_id)
        if request is None:
            raise ValueError(f"Access request {request_id} was not found")
        if request.status != "pending":
            raise ValueError(
                f"Access request {request_id} is already {request.status}"
            )
        approver = db.scalar(select(User).where(User.username == decided_by.strip()))
        if approver is not None and approver.id == request.user_id:
            raise PermissionError(
                "Segregation of duties: a user may not decide their own request "
                "(PAM-001 §5)"
            )
        # Compare-and-set: only one concurrent decision can move the row out of
        # 'pending'. The entitlement is inserted in the same transaction, so a
        # request can never be granted twice.
        result = db.execute(
            update(AccessRequest)
            .where(AccessRequest.id == request_id, AccessRequest.status == "pending")
            .values(status=status, approved_by=decided_by.strip(), decision_reason=reason)
        )
        if result.rowcount != 1:
            db.rollback()
            current = db.get(AccessRequest, request_id)
            db.refresh(current)
            raise ValueError(f"Access request {request_id} is already {current.status}")
        if status in {"approved", "auto_approved"}:
            db.add(
                Entitlement(
                    user_id=request.user_id,
                    resource=request.resource,
                    role=request.requested_role,
                    granted_via_request_id=request.id,
                )
            )
        db.commit()
        db.refresh(request)
        return _serialize_request(request)
    finally:
        db.close()


def approve_access_request(
    request_id: int, approved_by: str, reason: str | None = None, *, auto: bool = False
) -> dict:
    return _decide(request_id, approved_by, "auto_approved" if auto else "approved", reason)


def reject_access_request(request_id: int, rejected_by: str, reason: str) -> dict:
    return _decide(request_id, rejected_by, "rejected", reason)
