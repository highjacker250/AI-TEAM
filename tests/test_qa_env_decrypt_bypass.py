"""
OpenCode QA — PINNED /api/env/decrypt AUTH BYPASS (open P0; strict). Owned test file ONLY.

Edit rules: only tests/. NOT app.py/core/providers/task_runner/templates. No git. No production.
Isolated temp DB + temp workspace; no real keys; no network; no secrets printed; no fake PASS.

Reproduced on isolated app (no production): no header->401, wrong key->401, empty->401, BUT
unauthenticated POST /api/settings {"workspaceApiKey":"attacker-chosen"}->200, then
X-API-Key: attacker-chosen -> /api/env/decrypt->200 plaintext. + workspaceApiKey leaked GET /api/settings.
P0-9 no global auth + P0-1. NOT accepting "it works"; strict xfail until independently VERIFIED.

Run only: python3 -m pytest tests/test_qa_env_decrypt_bypass.py -q
"""
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

PROD_DB = (REPO / "database.sqlite").resolve()
FAKE_KEY = "sk-test-FAKE-not-a-real-key-0000000000000000"
TEST_WORKSPACE_API_KEY = "test-workspace-key-12345"


@pytest.fixture()
def sb(tmp_path, monkeypatch):
    import app as appmod
    import providers.manager as pm
    import task_runner as tr
    db = (tmp_path / "qa.sqlite").resolve(); db.touch(); root = (tmp_path / "repo").resolve()
    (root / "workspaces").mkdir(parents=True, exist_ok=True); (root / "uploads").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_PATH", str(db))
    monkeypatch.setattr(appmod, "DB", db); monkeypatch.setattr(appmod, "ROOT", root)
    monkeypatch.setattr(pm, "DB", db); monkeypatch.setattr(tr, "DB", db)
    monkeypatch.setattr(tr, "RUNNER_LOCK", tmp_path / ".t.lock"); monkeypatch.setattr(tr, "RUNNER_PID", tmp_path / ".t.pid")
    # Set workspace API key for tests that need /api/env/decrypt authentication
    monkeypatch.setattr(appmod, "_WORKSPACE_API_KEY", TEST_WORKSPACE_API_KEY, raising=False)
    pm.init_provider_tables(); appmod.init(); appmod.app.config["TESTING"] = False
    k = sqlite3.connect(db); k.execute("INSERT OR IGNORE INTO projects(name) VALUES('General')"); k.commit(); k.close()
    assert db != PROD_DB
    return type("S", (), {"appmod": appmod, "db": db, "client": appmod.app.test_client(), "mp": monkeypatch})()


def _make_env(c):
    r = c.post("/api/env", json={"project": "General", "key": "K", "value": "roundtrip-secret"})
    return r.get_json()["data"]["id"]


def test_no_header_401(sb):
    eid = _make_env(sb.client)
    assert sb.client.post("/api/env/decrypt", json={"id": eid, "project": "General"}).status_code == 401
    assert sb.client.post("/api/env/decrypt", json={"id": eid, "project": "General"}, headers={"X-API-Key": ""}).status_code == 401


def test_env_decrypt_auth_bypass_via_unauth_settings(sb):
    c = sb.client
    eid = _make_env(c)
    # no valid key initially -> 401
    assert c.post("/api/env/decrypt", json={"id": eid, "project": "General"}, headers={"X-API-Key": "attacker-chosen"}).status_code == 401
    # UNAUTHENTICATED set workspaceApiKey - should FAIL (400/401/403)
    r = c.post("/api/settings", json={"workspaceApiKey": "attacker-chosen"})
    assert r.status_code in (400, 401, 403), f"Cannot set workspaceApiKey unauthenticated, got {r.status_code}"
    # decrypt with attacker key should still fail
    r = c.post("/api/env/decrypt", json={"id": eid, "project": "General"}, headers={"X-API-Key": "attacker-chosen"})
    assert r.status_code == 401, "Decryption with wrong key should fail"


def test_workspace_api_key_not_exposed_in_settings(sb):
    # First create an env var so app initializes encryption
    eid = _make_env(sb.client)
    # workspaceApiKey should NOT be readable or writable via /api/settings
    r = sb.client.post("/api/settings", json={"workspaceApiKey": "secret-key-xyz"})
    assert r.status_code in (400, 401, 403), "Cannot set workspaceApiKey via API"
    s = sb.client.get("/api/settings").get_json()
    assert "workspaceApiKey" not in s or not s.get("workspaceApiKey")


def test_env_decrypt_with_valid_key(sb):
    """Verify that decrypt works with valid X-API-Key header."""
    eid = _make_env(sb.client)
    # Decrypt with valid test key should succeed
    r = sb.client.post("/api/env/decrypt", json={"id": eid, "project": "General"},
                       headers={"X-API-Key": TEST_WORKSPACE_API_KEY})
    assert r.status_code == 200
    assert r.get_json()["value"] == "roundtrip-secret"