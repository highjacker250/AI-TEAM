"""
OpenCode QA — orchestrator persistence regression tests (owned test file ONLY), per AI_TEAM_DEV/QA_ORCHESTRATOR_TEST_PLAN.md.

Edit rules: only tests/. NOT app.py/core/providers/task_runner/templates. No git. No production.
Isolated temp SQLite + temp workspace + temp locks; restart test reopens SAME temp DB; no network; no real keys.
Mocked provider; no fake output. Known-defect xfail(strict=False, reason=...); nothing skipped; VERIFIED only with command + output.

Run only: python3 -m pytest tests/test_qa_orchestrator_persistence.py -q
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


def fresh_app(db, root, monkeypatch):
    import app as appmod
    import providers.manager as pm
    import task_runner as tr
    monkeypatch.setattr(appmod, "DB", db); monkeypatch.setattr(appmod, "ROOT", root)
    monkeypatch.setattr(pm, "DB", db); monkeypatch.setattr(tr, "DB", db)
    monkeypatch.setattr(tr, "RUNNER_LOCK", root / ".t.lock"); monkeypatch.setattr(tr, "RUNNER_PID", root / ".t.pid")
    pm.init_provider_tables(); appmod.init(); appmod.app.config["TESTING"] = False
    return appmod, pm, tr


def make_task(appmod, project="P", task="do x", status="pending"):
    k = sqlite3.connect(appmod.DB); k.execute("INSERT OR IGNORE INTO projects(name) VALUES(?)", (project,))
    k.execute("INSERT INTO tasks(project,task,status,created) VALUES(?,?,?,?)", (project, task, status, "t"))
    tid = k.execute("SELECT last_insert_rowid()").fetchone()[0]; k.commit(); k.close(); return tid


def con(db):
    x = sqlite3.connect(db); x.row_factory = sqlite3.Row; return x


def test_task_persisted_pending_and_transitions(tmp_path, monkeypatch):
    db = (tmp_path / "t.sqlite").resolve(); db.touch(); root = tmp_path / "repo"; (root / "workspaces").mkdir(parents=True)
    appmod, pm, tr = fresh_app(db, root, monkeypatch)
    assert db != PROD_DB
    tid = make_task(appmod)
    k = con(db); row = k.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone(); k.close()
    assert row["status"] == "pending" and row["project"] == "P" and row["task"] == "do x" and row["created"]
    # transitions persisted
    k = sqlite3.connect(db); k.execute("UPDATE tasks SET status='running' WHERE id=?", (tid,)); k.commit(); k.close()
    assert con(db).execute("SELECT status FROM tasks WHERE id=?", (tid,)).fetchone()[0] == "running"


def test_task_and_events_survive_restart(tmp_path, monkeypatch):
    db = (tmp_path / "t.sqlite").resolve(); db.touch(); root = tmp_path / "repo"; (root / "workspaces").mkdir(parents=True)
    appmod, pm, tr = fresh_app(db, root, monkeypatch)
    tid = make_task(appmod)
    k = sqlite3.connect(db)
    k.execute("INSERT INTO task_executions(task_id,project,agent_id,status,started) VALUES(?,?,?,'running','t')", (tid, "P", "forge"))
    k.execute("INSERT INTO agent_events(project,agent_id,event_type,payload,created) VALUES('P','forge','agent_started','{}','t')")
    k.execute("INSERT INTO file_changes(project,agent_id,file_path,change_type,created) VALUES('P','forge','f','created','t')")
    k.execute("INSERT INTO terminal_commands(project,actor,command,cwd,status,started) VALUES('P','user','x','.','completed','t')")
    k.commit(); k.close()
    # snapshot
    before = con(db).execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    # "restart": reopen fresh app on SAME temp db (CREATE TABLE IF NOT EXISTS; no DROP/reset)
    appmod2, _, _ = fresh_app(db, root, monkeypatch)
    k = con(db)
    assert k.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == before == 1
    assert k.execute("SELECT COUNT(*) FROM task_executions").fetchone()[0] == 1
    assert k.execute("SELECT COUNT(*) FROM agent_events").fetchone()[0] == 1
    assert k.execute("SELECT COUNT(*) FROM file_changes").fetchone()[0] == 1
    assert k.execute("SELECT COUNT(*) FROM terminal_commands").fetchone()[0] == 1
    k.close()


def test_no_duplicate_dispatch(tmp_path, monkeypatch):
    db = (tmp_path / "t.sqlite").resolve(); db.touch(); root = tmp_path / "repo"; (root / "workspaces").mkdir(parents=True)
    appmod, pm, tr = fresh_app(db, root, monkeypatch)
    ws = root / "workspaces" / "P"; ws.mkdir(parents=True, exist_ok=True)
    k = sqlite3.connect(db); k.execute("INSERT OR REPLACE INTO project_workspaces(project,workspace_path) VALUES('P',?)", (str(ws),)); k.commit(); k.close()
    tid = make_task(appmod)
    # provider assigned (not actually called; submit gate only)
    k = sqlite3.connect(db); k.execute("INSERT OR REPLACE INTO providers(id,name,provider_type,api_key,default_model,timeout,extra) VALUES('openai','O','openai','sk-fake','',30000,'{}')")
    k.execute("INSERT OR REPLACE INTO agent_provider(agent_id,provider_id,model) VALUES('forge','openai','m')"); k.commit(); k.close()
    runner = tr.TaskRunner()
    first = runner.submit_task(tid, "P", "forge")
    second = runner.submit_task(tid, "P", "forge")  # status now 'running', not pending
    assert first is True
    assert second is False, "duplicate dispatch!"
    assert con(db).execute("SELECT COUNT(*) FROM task_executions").fetchone()[0] in (0, 1)  # not double (we didn't start worker)
    assert con(db).execute("SELECT status FROM tasks WHERE id=?", (tid,)).fetchone()[0] == "running"


@pytest.mark.xfail(strict=False, reason="orchestrator: no idempotency key; POST /api/task no dispatch; cancel resets 'pending' can re-run; not verified single-runner vs races; P0-11.")
def test_idempotent_no_duplicate_submit(tmp_path, monkeypatch):
    db = (tmp_path / "t.sqlite").resolve(); db.touch(); root = tmp_path / "repo"; (root / "workspaces").mkdir(parents=True)
    appmod, pm, tr = fresh_app(db, root, monkeypatch)
    tid = make_task(appmod)
    c = appmod.app.test_client()
    r1 = c.post("/api/task", json={"project": "P", "task": "x", "idempotency_key": "k"})
    r2 = c.post("/api/task", json={"project": "P", "task": "x", "idempotency_key": "k"})
    assert con(db).execute("SELECT COUNT(*) FROM tasks WHERE project='P' AND task='x'").fetchone()[0] == 1


@pytest.mark.xfail(strict=False, reason="orchestrator cancellation: `_complete_execution('completed')` can overwrite `cancelled` tasks status; `_execute_deploy_task` no stop_flag; not verified honest cancelled.")
def test_stopped_cancel_not_marked_completed(tmp_path, monkeypatch):
    db = (tmp_path / "t.sqlite").resolve(); db.touch(); root = tmp_path / "repo"; (root / "workspaces").mkdir(parents=True)
    appmod, pm, tr = fresh_app(db, root, monkeypatch)
    tid = make_task(appmod, status="running")
    k = sqlite3.connect(db); k.execute("INSERT INTO task_executions(task_id,project,agent_id,status,started) VALUES(?,?,?,'running','t')", (tid, "P", "forge")); eid = k.execute("SELECT last_insert_rowid()").fetchone()[0]; k.commit(); k.close()
    appmod.app.config["TESTING"] = False
    appmod.app.test_client().post(f"/api/live-workspace/task/{eid}/cancel", query_string={"project": "P"})
    assert con(db).execute("SELECT status FROM tasks WHERE id=?", (tid,)).fetchone()[0] != "completed"
    assert con(db).execute("SELECT status FROM task_executions WHERE id=?", (eid,)).fetchone()[0] == "cancelled"


def test_honest_no_dispatch_and_no_fake(tmp_path, monkeypatch):
    db = (tmp_path / "t.sqlite").resolve(); db.touch(); root = tmp_path / "repo"; (root / "workspaces").mkdir(parents=True)
    appmod, pm, tr = fresh_app(db, root, monkeypatch); appmod.app.config["TESTING"] = False
    k = sqlite3.connect(db); k.execute("INSERT OR IGNORE INTO projects(name) VALUES('General')"); k.commit(); k.close()
    c = appmod.app.test_client()
    before = con(db).execute("SELECT COUNT(*) FROM task_executions").fetchone()[0]
    r = c.post("/api/task", json={"project": "General", "task": "x"})
    assert r.status_code == 200 and "not connected" in r.get_json().get("message", "").lower()
    assert con(db).execute("SELECT COUNT(*) FROM task_executions").fetchone()[0] == before  # no dispatch, no fake
