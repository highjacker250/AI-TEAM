"""
OpenCode independent QA regression tests (own file; does not modify Qwen/Claude/Antigravity files).

Fully isolated: fresh temp SQLite DB per test; appmod.DB/appmod.ROOT, providers.manager.DB,
task_runner.DB, task_runner.RUNNER_LOCK/PID, core.library.STORE redirected to tmp.
No production database.sqlite; no real keys; no network; no provider network; no destructive ops.

These tests PIN CORRECT behavior. On current code, known-bug tests are marked xfail(strict=False)
with reason=... ; when Claude fixes the bug the xfail will XPASS. Nothing is silently skipped.

Run ONLY this file (safe):  python3 -m pytest tests/test_qa_opencode_regression.py -q
Do NOT run bare `pytest` at root (root test_runner.py; use `python3 -m pytest tests -q` or --ignore).
"""
import json
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import app as appmod  # noqa: E402
import providers.manager as pm  # noqa: E402
import task_runner as tr  # noqa: E402
import core.library as lib  # noqa: E402
from providers import CompletionResponse  # noqa: E402

PROD_DB = (REPO / "database.sqlite").resolve()
FAKE = "sk-test-FAKE-not-a-real-key-0000000000000000"
TEST_WORKSPACE_API_KEY = "test-workspace-key-12345"


@pytest.fixture()
def sb(tmp_path, monkeypatch):
    db = (tmp_path / "qa.sqlite").resolve(); db.touch()
    root = (tmp_path / "repo").resolve()
    (root / "workspaces").mkdir(parents=True, exist_ok=True); (root / "uploads").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_PATH", str(db))
    monkeypatch.setattr(appmod, "DB", db); monkeypatch.setattr(appmod, "ROOT", root)
    monkeypatch.setattr(pm, "DB", db); monkeypatch.setattr(tr, "DB", db)
    monkeypatch.setattr(tr, "RUNNER_LOCK", tmp_path / ".t.lock"); monkeypatch.setattr(tr, "RUNNER_PID", tmp_path / ".t.pid")
    monkeypatch.setattr(lib, "STORE", root / "uploads")
    # Set workspace API key for tests that need /api/env/decrypt authentication
    monkeypatch.setattr(appmod, "_WORKSPACE_API_KEY", TEST_WORKSPACE_API_KEY, raising=False)
    pm.init_provider_tables(); appmod.init()
    appmod.app.config["TESTING"] = False
    assert db != PROD_DB and appmod.DB != PROD_DB and pm.DB != PROD_DB and tr.DB != PROD_DB
    return type("S", (), {"db": db, "root": root, "client": appmod.app.test_client(), "tmp": tmp_path, "mp": monkeypatch})()


def con(db):
    x = sqlite3.connect(db); x.row_factory = sqlite3.Row; return x


def proj(sb, name, ws=None):
    k = con(sb.db); k.execute("INSERT OR IGNORE INTO projects(name) VALUES(?)", (name,))
    w = Path(ws) if ws else sb.root / "workspaces" / name; w.mkdir(parents=True, exist_ok=True)
    k.execute("INSERT OR REPLACE INTO project_workspaces(project,workspace_path) VALUES(?,?)", (name, str(w.resolve())))
    k.commit(); k.close(); return w.resolve()


# ---- production safety invariant -------------------------------------------------
def test_never_uses_production_db(sb):
    assert sb.db != PROD_DB
    assert appmod.DB != PROD_DB and pm.DB != PROD_DB and tr.DB != PROD_DB


# ---- P0-1 / P0-2 settings + encryption key -------------------------------------
@pytest.mark.xfail(strict=False, reason="P0-1 GET /api/settings leaks env_encryption_key (app.py get_settings no allowlist)")
def test_settings_does_not_expose_env_encryption_key(sb):
    proj(sb, "S"); sb.client.post("/api/env", json={"project": "S", "key": "K", "value": "v"})
    assert "env_encryption_key" not in sb.client.get("/api/settings").get_json()


@pytest.mark.xfail(strict=False, reason="P0-2 /api/settings/reset DELETE FROM settings wipes env_encryption_key -> decrypt 500")
def test_settings_reset_preserves_env_encryption_key(sb):
    proj(sb, "S"); r = sb.client.post("/api/env", json={"project": "S", "key": "K", "value": "roundtrip"})
    eid = r.get_json()["data"]["id"]
    assert sb.client.post("/api/env/decrypt", json={"id": eid, "project": "S"}).get_json()["value"] == "roundtrip"
    sb.client.post("/api/settings/reset")
    assert sb.client.post("/api/env/decrypt", json={"id": eid, "project": "S"}).status_code == 200


# ---- P0-3 provider key storage + masking ---------------------------------------
@pytest.mark.xfail(strict=False, reason="P0-3 provider api_key stored PLAINTEXT (no encryption at rest)")
def test_provider_key_not_plaintext_at_rest(sb):
    sb.client.post("/api/providers", json={"id": "openai", "name": "OpenAI", "api_key": FAKE})
    raw = con(sb.db).execute("SELECT api_key FROM providers WHERE id='openai'").fetchone()[0]
    assert raw != FAKE


def test_registered_provider_never_returns_raw_key(sb):
    sb.client.post("/api/providers", json={"id": "openai", "name": "OpenAI", "api_key": FAKE})
    assert FAKE not in sb.client.get("/api/providers/openai").get_data(as_text=True)
    assert FAKE not in sb.client.get("/api/providers").get_data(as_text=True)


@pytest.mark.xfail(strict=False, reason="P0-3 mask_key identity fallback + ProviderRegistry.get(provider_id): unregistered id raw key leaked")
def test_unregistered_provider_id_does_not_leak_raw_key(sb):
    k = con(sb.db); k.execute("INSERT OR REPLACE INTO providers(id,name,provider_type,api_key,default_model,timeout,extra) "
                              "VALUES('rogue','R','openai',?, '', 30000, '{}')", (FAKE,)); k.commit(); k.close()
    body = sb.client.get("/api/providers/rogue").get_data(as_text=True)
    assert FAKE not in body


# ---- P0-8 .env protection ------------------------------------------------------
def test_env_read_and_write_protected(sb):
    ws = proj(sb, "P"); (ws / ".env").write_text("SECRET=1")
    assert sb.client.get("/api/workspace/file", query_string={"project": "P", "path": ".env"}).status_code == 200
    assert "SECRET=1" not in sb.client.get("/api/workspace/file", query_string={"project": "P", "path": ".env"}).get_data(as_text=True)
    assert sb.client.post("/api/workspace/file", json={"project": "P", "path": ".env", "content": "SECRET=2"}).status_code == 403
    assert (ws / ".env").read_text() == "SECRET=1"


@pytest.mark.xfail(strict=False, reason="P0-8 DELETE /api/workspace/file can delete .env (no _is_protected_env_file in api_workspace_delete_file)")
def test_env_delete_protected(sb):
    ws = proj(sb, "P"); (ws / ".env").write_text("SECRET=1")
    r = sb.client.delete("/api/workspace/file", query_string={"project": "P", "path": ".env"})
    assert r.status_code == 403 and (ws / ".env").exists()


# ---- workspace containment -----------------------------------------------------
def test_workspace_path_traversal_rejected(sb):
    ws = proj(sb, "P"); outside = sb.tmp / "outside_secret.txt"; outside.write_text("OUTSIDE")
    for evil in ["../outside_secret.txt", "../../etc/passwd", "..\\outside_secret.txt", "/etc/passwd"]:
        r = sb.client.get("/api/workspace/file", query_string={"project": "P", "path": evil})
        assert r.status_code in (400, 404) and "OUTSIDE" not in r.get_data(as_text=True)
    r = sb.client.post("/api/workspace/file", json={"project": "P", "path": "../evil.txt", "content": "x"})
    assert r.status_code == 400 and not (sb.tmp / "evil.txt").exists()


def test_project_isolation_and_no_project_all(sb):
    proj(sb, "A"); wb = proj(sb, "B"); (wb / "secret.txt").write_text("PROJB")
    r = sb.client.get("/api/workspace/file", query_string={"project": "A", "path": "../B/secret.txt"})
    assert r.status_code in (400, 404) and "PROJB" not in r.get_data(as_text=True)
    assert sb.client.get("/api/workspace/file", query_string={"project": "all", "path": "secret.txt"}).status_code == 400
    assert sb.client.get("/api/workspace/file", query_string={"project": "Nope", "path": "x"}).status_code == 400


def test_workspace_files_not_startswith_sibling(sb):
    root = sb.root / "workspaces"; proj(sb, "General"); (root / "General_evil").mkdir(parents=True, exist_ok=True)
    (root / "General_evil" / "loot.txt").write_text("X")
    k = con(sb.db); k.execute("UPDATE project_workspaces SET workspace_path=? WHERE project='General'", (str((root / "General").resolve()),)); k.commit(); k.close()
    r = sb.client.get("/api/workspace/files", query_string={"project": "General", "path": "../General_evil"})
    assert r.status_code != 200 or not any(f["name"] == "loot.txt" for f in r.get_json().get("files", []))


# ---- P0-7 task runner workspace escape -----------------------------------------
class _FP:
    def __init__(self, content): self.content = content
    def complete(self, request): return CompletionResponse(success=True, content=self.content, error=None, error_type=None)


@pytest.mark.xfail(strict=False, reason="P0-7 task_runner _execute_code_task no workspace containment; AI path ../ escapes; .env unprotected")
def test_task_runner_no_workspace_escape(sb, tmp_path):
    ws = proj(sb, "P"); plan = json.dumps({"files": [{"path": "../escaped.txt", "purpose": "x", "language": "txt"}], "summary": "x"})
    calls = {"n": 0}
    def fake(provider, request, max_attempts=2):
        calls["n"] += 1
        return CompletionResponse(success=True, content=(plan if calls["n"] == 1 else "X"), error=None, error_type=None)
    sb.mp.setattr(tr, "complete_with_retry", fake)
    ctx = tr.TaskExecutionContext(execution_id=1, task_id=1, project="P", agent_id="forge",
                                  task_description="t", provider=_FP(plan), model="m", workspace_path=ws, stop_flag=threading.Event())
    tr.TaskRunner()._execute_code_task(ctx, "sys")
    assert not (ws.parent / "escaped.txt").exists()


@pytest.mark.xfail(strict=False, reason="submit_task does not check agents.enabled")
def test_submit_task_rejects_disabled_agent(sb):
    ws = proj(sb, "P"); k = con(sb.db)
    k.execute("INSERT OR IGNORE INTO agents(id,name,role,enabled,model,temperature,max_tokens) VALUES('off','Off','t',0,'m',0.7,4096)")
    k.execute("INSERT INTO tasks(project,task,status,created) VALUES('P','x','pending','t')"); tid = k.execute("SELECT last_insert_rowid()").fetchone()[0]
    k.execute("INSERT OR REPLACE INTO providers(id,name,provider_type,api_key,default_model,timeout,extra) VALUES('openai','O','openai','sk-fake','',30000,'{}')")
    k.execute("INSERT OR REPLACE INTO agent_provider(agent_id,provider_id,model) VALUES('off','openai','m')"); k.commit(); k.close()
    assert not tr.TaskRunner().submit_task(tid, "P", "off")


# ---- P0-9 no auth + secret returning -------------------------------------------
@pytest.mark.xfail(strict=False, reason="P0-9 no authentication/authorization on any endpoint; no 401")
def test_sensitive_endpoints_require_auth(sb):
    proj(sb, "P"); sb.client.post("/api/env", json={"project": "P", "key": "K", "value": "x"})
    assert sb.client.get("/api/settings").status_code == 401
    assert sb.client.get("/api/providers").status_code == 401


@pytest.mark.xfail(strict=False, reason="P0-9 POST /api/env/decrypt returns plaintext with no auth")
def test_env_decrypt_requires_auth(sb):
    proj(sb, "P"); r = sb.client.post("/api/env", json={"project": "P", "key": "K", "value": "x"})
    assert sb.client.post("/api/env/decrypt", json={"id": r.get_json()["data"]["id"], "project": "P"}).status_code == 401


# ---- cross-project -------------------------------------------------------------
@pytest.mark.xfail(strict=False, reason="cross-project: GET /api/tasks has no project filter")
def test_api_tasks_scoped_by_project(sb):
    proj(sb, "A"); proj(sb, "B"); k = con(sb.db)
    k.execute("INSERT INTO tasks(project,task,status,created) VALUES('A','A-TASK','pending','t')")
    k.execute("INSERT INTO tasks(project,task,status,created) VALUES('B','B-TASK','pending','t')"); k.commit(); k.close()
    t = sb.client.get("/api/tasks", query_string={"project": "A"}).get_data(as_text=True)
    assert "A-TASK" in t and "B-TASK" not in t


@pytest.mark.xfail(strict=False, reason="cross-project: project=all returns all chat/timeline")
def test_project_all_rejected(sb):
    proj(sb, "A"); proj(sb, "B")
    assert sb.client.get("/api/chat", query_string={"project": "all"}).status_code == 400
    assert sb.client.get("/api/timeline", query_string={"project": "all"}).status_code == 400


@pytest.mark.xfail(strict=False, reason="POST /api/live-workspace/workspace str.startswith sibling workspaces_evil escape")
def test_workspace_path_must_be_inside_workspaces(sb):
    proj(sb, "P"); sibling = sb.root / "workspaces_evil"; sibling.mkdir(parents=True, exist_ok=True)
    r = sb.client.post("/api/live-workspace/workspace", query_string={"project": "P"}, json={"workspace_path": str(sibling)})
    assert r.status_code == 400


# ---- /api/chat/send partial commit + invitation --------------------------------
@pytest.mark.xfail(strict=False, reason="/api/chat/send commits chat message before agent validation (partial commit)")
def test_chat_send_atomic(sb):
    proj(sb, "P"); k = con(sb.db)
    k.execute("INSERT OR IGNORE INTO agents(id,name,role,enabled,model,temperature,max_tokens) VALUES('d','D','t',0,'m',0.7,4096)")
    k.execute("INSERT OR IGNORE INTO project_agents(project,agent_id) VALUES('P','d')"); k.commit(); k.close()
    before = k.execute("SELECT COUNT(*) FROM chat WHERE project='P'").fetchone()[0]
    r = sb.client.post("/api/chat/send", json={"project": "P", "message": "hi", "agent_id": "d"})
    after = k.execute("SELECT COUNT(*) FROM chat WHERE project='P'").fetchone()[0]; k.close()
    assert r.status_code in (400, 404) and after == before


@pytest.mark.xfail(strict=False, reason="/api/workspace/chat does not require project_agents invitation")
def test_workspace_chat_requires_invitation(sb):
    proj(sb, "P"); k = con(sb.db)
    k.execute("INSERT OR IGNORE INTO agents(id,name,role,enabled,model,temperature,max_tokens) VALUES('x','X','t',1,'m',0.7,4096)"); k.commit(); k.close()
    r = sb.client.post("/api/workspace/chat", json={"project": "P", "message": "hi", "agent_id": "x"})
    assert r.status_code in (400, 403)


# ---- cancellation --------------------------------------------------------------
def test_task_cancel_does_not_mark_completed(sb):
    # contract-level: cancel sets cancelled + pending; runner must not then mark tasks completed
    # (deep async race verified separately; here pin DB transitions API performs)
    ws = proj(sb, "P"); k = con(sb.db)
    k.execute("INSERT INTO tasks(project,task,status,created) VALUES('P','x','running','t')"); tid = k.execute("SELECT last_insert_rowid()").fetchone()[0]
    k.execute("INSERT INTO task_executions(task_id,project,agent_id,status,started) VALUES(?,?,?,'running','t')", (tid, "P", "forge")); eid = k.execute("SELECT last_insert_rowid()").fetchone()[0]
    k.commit(); k.close()
    r = sb.client.post(f"/api/live-workspace/task/{eid}/cancel", query_string={"project": "P"})
    assert r.status_code == 200
    k = con(sb.db)
    assert k.execute("SELECT status FROM task_executions WHERE id=?", (eid,)).fetchone()[0] == "cancelled"
    assert k.execute("SELECT status FROM tasks WHERE id=?", (tid,)).fetchone()[0] != "completed"; k.close()


# ---- DB integrity --------------------------------------------------------------
@pytest.mark.xfail(strict=False, reason="PRAGMA foreign_keys not enabled; rename/delete no cascade; orphans")
def test_foreign_keys_and_cascade(sb):
    k = con(sb.db); assert k.execute("PRAGMA foreign_keys").fetchone()[0] == 1; k.close()
    ws = proj(sb, "P"); k = con(sb.db)
    k.execute("INSERT INTO tasks(project,task,status,created) VALUES('P','x','pending','t')"); k.commit(); k.close()
    sb.client.post("/api/projects/delete", json={"name": "P", "confirm": True})
    k = con(sb.db); n = k.execute("SELECT COUNT(*) FROM project_workspaces WHERE project='P'").fetchone()[0]; k.close()
    assert n == 0


# ---- API contract (Claude changes) --------------------------------------------
def test_api_contract_basics(sb):
    assert sb.client.get("/health").status_code == 200
    assert sb.client.get("/api/agents").headers.get("X-API-Version") == "1"
    r = sb.client.get("/api/no-such"); assert r.status_code == 404 and r.is_json and r.get_json()["code"] == "NOT_FOUND"
    assert sb.client.delete("/api/agents").status_code == 405


@pytest.mark.xfail(strict=False, reason="malformed JSON returns HTML 400, not JSON")
def test_malformed_json_returns_json(sb):
    r = sb.client.post("/api/settings", data="{not json", content_type="application/json")
    assert r.status_code == 400 and r.is_json


def test_agent_crud(sb):
    c = sb.client
    assert c.post("/api/agents", json={"id": "qa", "name": "QA", "role": "tester"}).status_code in (200, 201)
    assert c.post("/api/agents", json={"id": "qa", "name": "QA", "role": "tester"}).status_code == 409
    assert c.patch("/api/agents/qa", json={"name": "QA2"}).status_code == 200
    assert c.delete("/api/agents/qa").status_code == 200
    assert c.delete("/api/agents/atlas").status_code in (400, 403)


def test_env_crud_encrypted(sb):
    proj(sb, "E"); c = sb.client
    r = c.post("/api/env", json={"project": "E", "key": "MY_SECRET", "value": "supersecret-value-123"})
    eid = r.get_json()["data"]["id"]
    assert "supersecret-value-123" not in json.dumps(c.get("/api/env?project=E").get_json())
    raw = con(sb.db).execute("SELECT value_encrypted FROM env_vars WHERE key='MY_SECRET'").fetchone()[0]
    assert "supersecret-value-123" not in raw
    assert c.post("/api/env/decrypt", json={"id": eid, "project": "E"},
                  headers={"X-API-Key": "test-workspace-key-12345"}).get_json()["value"] == "supersecret-value-123"
    assert c.delete(f"/api/env/{eid}", query_string={"project": "E"}).status_code == 200


# ---- unimplemented / honest (not fake PASS) ------------------------------------
def test_api_task_honestly_not_dispatched(sb):
    proj(sb, "P"); before = con(sb.db).execute("SELECT COUNT(*) FROM task_executions").fetchone()[0]
    r = sb.client.post("/api/task", json={"project": "P", "task": "x"})
    assert r.status_code == 200 and con(sb.db).execute("SELECT COUNT(*) FROM task_executions").fetchone()[0] == before
