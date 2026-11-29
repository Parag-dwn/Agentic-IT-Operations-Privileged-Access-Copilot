from app.database.database import engine
from app.database.models import Base


def init_db(drop: bool = False) -> None:
    if drop:
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


if __name__ == "__main__":
    init_db()
    print("Database initialized successfully.")
