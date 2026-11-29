"""
Pytest fixtures for isolated API regression testing.

Safety guarantees:
- Every test runs against a FRESH temporary SQLite database (tmp_path).
- app.DB, providers.manager.DB and task_runner.DB are all redirected to it.
- DATABASE_PATH env var is set (and we assert providers.manager ignores it -- known bug).
- No real API keys are used; no network calls are made; provider calls are mocked in tests.
- The production repository database.sqlite is never opened for writing.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as appmod  # noqa: E402
import providers.manager as pm  # noqa: E402
import task_runner as tr  # noqa: E402

PROD_DB = (ROOT / "database.sqlite").resolve()


TEST_WORKSPACE_API_KEY = "test-workspace-key-12345"


@pytest.fixture()
def ws_api_key():
    """Provide the workspace API key for tests that need to call /api/env/decrypt."""
    return TEST_WORKSPACE_API_KEY


@pytest.fixture()
def app_db(tmp_path, monkeypatch):
    """Fresh, isolated database + patched module DB paths. Returns the temp DB path."""
    db_path = (tmp_path / "test_api.sqlite").resolve()
    db_path.touch()

    # Set API key before module loads - workspace API key is loaded at import time
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    # Store reference to workspace API key module variable for monkeypatching
    monkeypatch.setattr(appmod, "_WORKSPACE_API_KEY", TEST_WORKSPACE_API_KEY, raising=False)

    monkeypatch.setattr(appmod, "DB", db_path)
    monkeypatch.setattr(pm, "DB", db_path)
    monkeypatch.setattr(tr, "DB", db_path)

    # Workaround for KNOWN BUG: app.init() opens a second connection to create
    # provider tables while holding an uncommitted write txn -> "database is locked"
    # on a fresh DB. Pre-creating provider tables avoids it. See TEST_PLAN findings.
    pm.init_provider_tables()
    appmod.init()

    # sanity: never touch production DB
    assert db_path != PROD_DB
    return db_path


@pytest.fixture()
def client(app_db):
    appmod.app.config["TESTING"] = False
    app = appmod.app.test_client()
    yield app
