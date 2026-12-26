import os
import tempfile

# must run before the app is imported, so tests never touch your real database
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

for name in ("RATE_MINT_PER_HOUR", "RATE_LOGIN_PER_5MIN", "RATE_GENIE_PER_MINUTE", "GENIE_DAILY_CAP"):
    os.environ[name] = "100000"
os.environ["EVAL_KEY"] = ""

import pytest
from fastapi.testclient import TestClient
from app import rules
from app.main import app
from scripts.import_data import main as import_data


@pytest.fixture(scope="session")
def client():
    import_data()
    return TestClient(app)


@pytest.fixture(autouse=True)
def fixed_hours(monkeypatch, request):
    if "past_midnight" not in request.node.name:  # results must not depend on the clock
        monkeypatch.setattr(rules, "is_open_now", lambda r, at=None: r.is_open)


@pytest.fixture(scope="session", autouse=True)
def _lifespan(client):
    with client:  # runs app startup, which the MCP session manager needs
        yield
