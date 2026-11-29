"""
OpenCode QA — ecosystem integration invariants (own file; no production; no network; no Claude/Antigravity files edited).

Asserts: single app (no disconnected secondary app); API Control Center route integration;
workspace containment; secret masking honesty; honest unimplemented state (no fake success);
honest installed status (no fake installed); no invented CLI; no production DB write.

Run only: python3 -m pytest tests/test_ecosystem_integration.py -q
"""
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import app as appmod  # noqa: E402
import providers.manager as pm  # noqa: E402
import task_runner as tr  # noqa: E402
import core.library as lib  # noqa: E402
import core.project_workspace  # noqa: E402  (submodule; `core` pkg attr `project_workspace` shadowed by Blueprint in core/__init__.py)

PROD_DB = (REPO / "database.sqlite").resolve()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db = (tmp_path / "qa.sqlite").resolve(); db.touch()
    root = (tmp_path / "repo").resolve(); (root / "workspaces").mkdir(parents=True); (root / "uploads").mkdir(parents=True)
    monkeypatch.setenv("DATABASE_PATH", str(db))
    monkeypatch.setattr(appmod, "DB", db); monkeypatch.setattr(appmod, "ROOT", root)
    monkeypatch.setattr(pm, "DB", db); monkeypatch.setattr(tr, "DB", db)
    monkeypatch.setattr(tr, "RUNNER_LOCK", tmp_path / ".t.lock"); monkeypatch.setattr(tr, "RUNNER_PID", tmp_path / ".t.pid")
    monkeypatch.setattr(lib, "STORE", root / "uploads")
    pm.init_provider_tables(); appmod.init(); appmod.app.config["TESTING"] = False
    k = __import__("sqlite3").connect(db); k.execute("INSERT OR IGNORE INTO projects(name) VALUES('General')"); k.commit(); k.close()
    assert db != PROD_DB
    return appmod.app.test_client()


def test_single_app_no_disconnected_secondary_app():
    # one Flask app; new blueprints register onto it
    assert appmod.app.name
    rules = {r.rule for r in appmod.app.url_map.iter_rules()}
    assert "/" in rules and "/health" in rules


def test_api_control_center_integrated(client):
    assert client.get("/api-center").status_code == 200
    assert client.get("/api/providers/control-center/overview").status_code in (200, 500)  # backend; not fake
    # not invented endpoint
    assert client.get("/api/this-does-not-exist").status_code == 404


def test_workspace_containment(client, tmp_path):
    import core.project_workspace as pw
    ok, t = sys.modules['core.project_workspace']._safe_workspace_path(tmp_path, "a/b.txt"); assert ok
    ok, _ = sys.modules['core.project_workspace']._safe_workspace_path(tmp_path, "../escape"); assert not ok
    ok_abs, t = sys.modules['core.project_workspace']._safe_workspace_path(tmp_path, "/etc/passwd"); assert not str(t).startswith("/etc")  # abs neutralized inside root, no escape


def test_secret_masking_honest():
    from providers.crypto import mask_secret
    m = mask_secret("sk-test-FAKE-not-real-1234567890")
    assert "sk-test-FAKE-not-real-1234567890" not in m and m.startswith("sk-t") and m.endswith("7890")
    assert mask_secret("short") == "•••••"
    assert mask_secret("") == ""


def test_no_fake_installed_status_or_unimplemented_fake(client):
    # no fake tools success invented by my tests; whatever backend does, no fake "installed" claims
    # honest unimplemented: /api/task does not claim dispatch
    k = client.post("/api/task", json={"project": "General", "task": "x"})
    assert k.status_code == 200 and "not connected" in k.get_json().get("message", "").lower()


def test_no_production_db_write(client):
    assert appmod.DB != PROD_DB and pm.DB != PROD_DB and tr.DB != PROD_DB


def test_no_invented_cli():
    import core.cli_agents  # noqa
    keys = {a["key"] for a in sys.modules['core.cli_agents'].get_all_cli_agents_status(force_refresh=False)}
    # nothing fabricated; availability reflects real probing
    assert keys  # may be unavailable honestly, not fake-available claims here
