"""Idempotent seed data for local development, demos and tests."""

from sqlalchemy import select

from app.database.database import SessionLocal
from app.database.models import Entitlement, Incident, User

USERS = [
    ("rahul.sharma", "Rahul Sharma", "Finance", "requester"),
    ("priya.verma", "Priya Verma", "IT", "requester"),
    ("admin.user", "Admin User", "Security", "approver"),
    ("neha.iyer", "Neha Iyer", "Security", "approver"),
    ("arjun.mehta", "Arjun Mehta", "Engineering", "requester"),
]

ENTITLEMENTS = [
    ("rahul.sharma", "finance-db", "read-only"),
    ("priya.verma", "it-support", "operator"),
    ("admin.user", "production-db", "security-admin"),
    ("arjun.mehta", "staging-k8s", "developer"),
]

INCIDENTS = [
    (
        "VPN Authentication Failure",
        "Users are experiencing intermittent VPN authentication failures "
        "after the RADIUS certificate rotation.",
        "P1",
        "investigating",
        None,
    ),
    (
        "Finance Application Slow",
        "Finance application response times are higher than normal during "
        "month-end close; database CPU above 90 percent.",
        "P2",
        "monitoring",
        None,
    ),
    (
        "VPN certificate expired on gateway",
        "VPN gateway rejected all logins because the server certificate expired.",
        "P1",
        "resolved",
        "Renewed gateway certificate and added expiry alert 30 days ahead.",
    ),
    (
        "Production DB connection pool exhausted",
        "Payments API returned 503s; database connection pool exhausted after "
        "a deploy doubled worker count.",
        "P1",
        "resolved",
        "Rolled back worker count, set pool max to 50 and added saturation alert.",
    ),
]


def seed_database() -> None:
    db = SessionLocal()
    try:
        by_name: dict[str, User] = {}
        for username, full_name, dept, app_role in USERS:
            user = db.scalar(select(User).where(User.username == username))
            if user is None:
                user = User(
                    username=username,
                    full_name=full_name,
                    department=dept,
                    email=f"{username}@example.com",
                    app_role=app_role,
                )
                db.add(user)
                db.flush()
            by_name[username] = user

        for username, resource, role in ENTITLEMENTS:
            uid = by_name[username].id
            exists = db.scalar(
                select(Entitlement).where(
                    Entitlement.user_id == uid,
                    Entitlement.resource == resource,
                    Entitlement.role == role,
                )
            )
            if exists is None:
                db.add(Entitlement(user_id=uid, resource=resource, role=role))

        for title, desc, prio, status, resolution in INCIDENTS:
            exists = db.scalar(select(Incident).where(Incident.title == title))
            if exists is None:
                db.add(
                    Incident(
                        title=title,
                        description=desc,
                        priority=prio,
                        status=status,
                        resolution=resolution,
                    )
                )
        db.commit()
        print("Database seeded successfully.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
