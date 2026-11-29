"""
Regression tests for task_runner.py (agent execution engine).

Isolated: temp DB; mocked provider; no network; no production DB writes.
"""
import json
import sqlite3
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest

import task_runner as tr
import providers.manager as pm
from providers.base import CompletionResponse


@pytest.fixture()
def runner_db(tmp_path, monkeypatch):
    db_path = (tmp_path / "runner.sqlite").resolve()
    db_path.touch()
    monkeypatch.setattr(tr, "DB", db_path)
    monkeypatch.setattr(pm, "DB", db_path)
    # minimal schema used by task_runner
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE agents(id TEXT PRIMARY KEY,name TEXT,role TEXT,enabled INTEGER DEFAULT 1,model TEXT,temperature REAL DEFAULT 0.7,max_tokens INTEGER DEFAULT 4096);
        CREATE TABLE tasks(id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,task TEXT,status TEXT DEFAULT 'pending',created TEXT);
        CREATE TABLE task_executions(id INTEGER PRIMARY KEY AUTOINCREMENT,task_id INTEGER NOT NULL,project TEXT NOT NULL,agent_id TEXT,status TEXT DEFAULT 'pending',started TEXT,completed TEXT,error TEXT,output TEXT);
        CREATE TABLE agent_events(id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,agent_id TEXT NOT NULL,event_type TEXT NOT NULL,payload TEXT DEFAULT '{}',created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE file_changes(id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,agent_id TEXT NOT NULL,file_path TEXT NOT NULL,change_type TEXT NOT NULL,content_before TEXT,content_after TEXT,diff TEXT,language TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE project_workspaces(project TEXT PRIMARY KEY,workspace_path TEXT NOT NULL,preview_port INTEGER,preview_pid INTEGER,preview_url TEXT,project_type TEXT,preview_command TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP,updated TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE agent_provider(agent_id TEXT PRIMARY KEY,provider_id TEXT NOT NULL,model TEXT DEFAULT '',created TEXT DEFAULT CURRENT_TIMESTAMP,updated TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE provider_tests(id INTEGER PRIMARY KEY AUTOINCREMENT,provider_id TEXT NOT NULL,status TEXT NOT NULL,message TEXT,latency_ms INTEGER,model_tested TEXT,error_type TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE providers(id TEXT PRIMARY KEY,name TEXT NOT NULL,provider_type TEXT NOT NULL,api_key TEXT NOT NULL,default_model TEXT DEFAULT '',timeout INTEGER DEFAULT 30000,extra TEXT DEFAULT '{}',created TEXT DEFAULT CURRENT_TIMESTAMP,updated TEXT DEFAULT CURRENT_TIMESTAMP);
        """
    )
    conn.execute("INSERT INTO agents(id,name,role,enabled) VALUES('forge','Forge','Backend',1)")
    conn.commit(); conn.close()
    return db_path


def test_complete_with_retry_transient_then_success():
    provider = Mock()
    provider.complete.side_effect = [
        CompletionResponse(success=False, error="x", error_type="rate_limit"),
        CompletionResponse(success=True, content="ok", model="m"),
    ]
    resp = tr.complete_with_retry(provider, tr.CompletionRequest(prompt="p", model="m"))
    assert resp.success and provider.complete.call_count == 2


def test_complete_with_retry_nonretryable():
    provider = Mock()
    provider.complete.return_value = CompletionResponse(success=False, error="bad", error_type="invalid_key")
    resp = tr.complete_with_retry(provider, tr.CompletionRequest(prompt="p", model="m"))
    assert not resp.success and provider.complete.call_count == 1


def test_submit_task_requires_pending_and_provider(runner_db):
    conn = sqlite3.connect(runner_db)
    conn.execute("INSERT INTO tasks(project,task,status,created) VALUES('General','x','pending','now')")
    tid = conn.execute("SELECT id FROM tasks").fetchone()[0]
    conn.commit(); conn.close()
    runner = tr.TaskRunner()
    # no provider assignment -> False
    assert runner.submit_task(tid, "General", "forge") is False
    # add provider + provider row
    conn = sqlite3.connect(runner_db)
    conn.execute("INSERT INTO providers(id,name,provider_type,api_key) VALUES('gemini','G','gemini','fake')")
    conn.execute("INSERT INTO agent_provider(agent_id,provider_id,model) VALUES('forge','gemini','m')")
    conn.commit(); conn.close()
    assert runner.submit_task(tid, "General", "forge") is True
    # task now running; second submit rejected
    assert runner.submit_task(tid, "General", "forge") is False


@pytest.mark.xfail(reason="security gap: TaskRunner.submit_task does not check agents.enabled; app.py checks before submitting but the runner itself doesn't", strict=False)
def test_submit_task_requires_agent_enabled(runner_db):
    conn = sqlite3.connect(runner_db)
    conn.execute("UPDATE agents SET enabled=0 WHERE id='forge'")
    conn.execute("INSERT INTO tasks(project,task,status,created) VALUES('General','x','pending','now')")
    tid = conn.execute("SELECT id FROM tasks").fetchone()[0]
    conn.execute("INSERT INTO providers(id,name,provider_type,api_key) VALUES('gemini','G','gemini','fake')")
    conn.execute("INSERT INTO agent_provider(agent_id,provider_id,model) VALUES('forge','gemini','m')")
    conn.commit(); conn.close()
    runner = tr.TaskRunner()
    assert runner.submit_task(tid, "General", "forge") is False


def _ctx(workspace, provider, agent_id="forge"):
    return tr.TaskExecutionContext(
        execution_id=1, task_id=1, project="General", agent_id=agent_id,
        task_description="do", provider=provider, model="m",
        workspace_path=workspace, stop_flag=threading.Event(),
    )


def test_code_task_writes_files(runner_db, tmp_path):
    workspace = tmp_path / "ws"; workspace.mkdir()
    plan = {"files": [{"path": "index.html", "purpose": "p", "language": "html"}], "summary": "s"}
    provider = Mock()
    provider.complete.side_effect = [
        CompletionResponse(success=True, content=json.dumps(plan), model="m"),
        CompletionResponse(success=True, content="<html></html>", model="m"),
    ]
    runner = tr.TaskRunner()
    runner._execute_code_task(_ctx(workspace, provider), "sys")
    assert (workspace / "index.html").read_text() == "<html></html>"
    # file change recorded
    conn = sqlite3.connect(runner_db)
    assert conn.execute("SELECT COUNT(*) FROM file_changes").fetchone()[0] == 1
    conn.close()


@pytest.mark.xfail(reason="SECURITY: _execute_code_task uses `workspace / file_path` with no containment check; an AI-generated plan can write OUTSIDE the workspace (e.g. ../../). Contrast /api/live-workspace/file-change which validates boundary.", strict=False)
def test_code_task_prevents_workspace_escape(runner_db, tmp_path):
    workspace = tmp_path / "ws"; workspace.mkdir()
    evil_target = tmp_path / "escaped.txt"
    plan = {"files": [{"path": "../escaped.txt", "purpose": "p", "language": "txt"}], "summary": "s"}
    provider = Mock()
    provider.complete.side_effect = [
        CompletionResponse(success=True, content=json.dumps(plan), model="m"),
        CompletionResponse(success=True, content="PWNED", model="m"),
    ]
    runner = tr.TaskRunner()
    runner._execute_code_task(_ctx(workspace, provider), "sys")
    assert not evil_target.exists()  # should not escape workspace


def test_event_emission(runner_db):
    runner = tr.TaskRunner()
    runner._emit_event("General", "forge", "agent_started", {"x": 1})
    conn = sqlite3.connect(runner_db)
    row = conn.execute("SELECT event_type, payload FROM agent_events").fetchone()
    conn.close()
    assert row[0] == "agent_started" and json.loads(row[1])["x"] == 1


def test_file_change_event_mapping_inconsistency(runner_db, tmp_path):
    """KNOWN inconsistency (D4 SSE schema): app.py maps deleted->'file_read', task_runner maps deleted->'file_deleted'."""
    runner = tr.TaskRunner()
    ws = tmp_path / "ws"; ws.mkdir()
    conn = sqlite3.connect(runner_db)
    conn.execute("INSERT INTO project_workspaces(project,workspace_path) VALUES('General',?)", (str(ws),))
    conn.commit(); conn.close()
    runner._record_file_change("General", "forge", "a.txt", "deleted")
    conn = sqlite3.connect(runner_db)
    et = conn.execute("SELECT event_type FROM agent_events WHERE event_type LIKE 'file%'").fetchone()[0]
    conn.close()
    assert et == "file_deleted"  # task_runner side
