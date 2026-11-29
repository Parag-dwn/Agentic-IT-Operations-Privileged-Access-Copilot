import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="copilot-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["CHECKPOINT_DB_PATH"] = f"{_tmp}/checkpoints.sqlite"
os.environ["LLM_PROVIDER"] = "offline"
os.environ["APP_ENV"] = "test"
os.environ["ENABLE_DEV_AUTH"] = "true"

import pytest  # noqa: E402

from app.database.init_db import init_db  # noqa: E402
from app.database.seed import seed_database  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    init_db(drop=True)
    seed_database()
    yield


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def graph():
    from app.graph.copilot_graph import build_graph

    return build_graph()


def uid(username: str) -> int:
    from app.services.access_service import get_user_by_username

    return get_user_by_username(username)["id"]
