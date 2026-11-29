from app.database.database import SessionLocal
from app.database.models import Incident, User
from app.database.seed import seed_database


def test_seed_is_idempotent():
    seed_database()
    seed_database()
    db = SessionLocal()
    try:
        assert db.query(User).count() == 5
        assert db.query(Incident).count() == 4
    finally:
        db.close()
