from __future__ import annotations

from sqlalchemy import or_, select

from app.database.database import SessionLocal
from app.database.models import Incident
from app.rag.retriever import tokenize

ALLOWED_PRIORITIES = {"P1", "P2", "P3", "P4"}


def _escape_like(term: str) -> str:
    """Treat user input literally inside LIKE: escape \\, % and _."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _serialize(incident: Incident) -> dict:
    return {
        "id": incident.id,
        "title": incident.title,
        "description": incident.description,
        "priority": incident.priority,
        "status": incident.status,
        "resolution": incident.resolution,
    }


def search_incidents(query: str, limit: int = 10) -> list[dict]:
    """Keyword search; multi-word queries match any significant term and are
    ranked by the number of matching terms."""
    terms = tokenize(query) or [query.strip().lower()]
    terms = [t for t in terms if t]
    if not terms:
        return []
    terms = [t for t in terms if "-" not in t][:8] or terms[:8]
    db = SessionLocal()
    try:
        clauses = []
        for t in terms:
            pattern = f"%{_escape_like(t)}%"
            clauses.append(Incident.title.ilike(pattern, escape="\\"))
            clauses.append(Incident.description.ilike(pattern, escape="\\"))
        rows = db.scalars(select(Incident).where(or_(*clauses))).all()
        scored = []
        for r in rows:
            hay = f"{r.title} {r.description}".lower()
            scored.append((sum(t in hay for t in terms), r))
        scored.sort(key=lambda x: (-x[0], x[1].id))
        return [_serialize(r) for _, r in scored[: max(1, min(limit, 50))]]
    finally:
        db.close()


def get_incident(incident_id: int) -> dict | None:
    db = SessionLocal()
    try:
        incident = db.get(Incident, incident_id)
        return None if incident is None else _serialize(incident)
    finally:
        db.close()


def create_incident(title: str, description: str, priority: str) -> dict:
    if priority not in ALLOWED_PRIORITIES:
        raise ValueError(
            f"Invalid priority '{priority}'. Allowed values: {sorted(ALLOWED_PRIORITIES)}"
        )
    if not title.strip():
        raise ValueError("Title is required")
    db = SessionLocal()
    try:
        incident = Incident(
            title=title.strip(),
            description=description.strip(),
            priority=priority,
            status="open",
        )
        db.add(incident)
        db.commit()
        db.refresh(incident)
        return _serialize(incident)
    finally:
        db.close()
