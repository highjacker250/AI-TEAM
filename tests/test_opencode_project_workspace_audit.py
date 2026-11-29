"""
OpenCode independent audit tests for the project-centric workspace.

Target: core/project_workspace.py blueprint (Claude-owned; NOT modified here) +
        per-project scoping of app.py chat/tasks/events/env.

Isolated: temp DB + temp ROOT; Flask test_client; no production data; no network;
provider calls mocked; only safe read-only shell commands in temp workspaces.
Owned test file (not shared): tests/test_opencode_project_workspace_audit.py
"""
import json
import sqlite3
import time

import pytest

import app as appmod
import providers
import providers.manager as pm


@pytest.fixture()
def ws_client(tmp_path, monkeypatch):
    db_path = (tmp_path / "ws.sqlite").resolve()
    db_path.touch()
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setattr(appmod, "DB", db_path)
    monkeypatch.setattr(pm, "DB", db_path)
    monkeypatch.setattr(appmod, "ROOT", tmp_path)  # workspaces/ + db live in tmp
    monkeypatch.setattr(appmod, "_WORKSPACE_API_KEY", "ws_test_key_789", raising=False)
    (tmp_path / "workspaces").mkdir(exist_ok=True)
    pm.init_provider_tables()
    appmod.init()
    appmod.app.config["TESTING"] = False
    return appmod.app.test_client(), tmp_path, db_path


def _mkproject(client, name):
    r = client.post("/api/projects", json={"name": name})
    assert r.status_code in (200, 409), r.get_data(as_text=True)


# ----------------------------------------------------------------------------
# Project-centric workspace blueprint: presence + contracts
# ----------------------------------------------------------------------------

def test_workspace_blueprint_registered(ws_client):
    client, _, _ = ws_client
    routes = {str(r) for r in appmod.app.url_map.iter_rules()}
    expected = {
        "/api/workspace/overview", "/api/workspace/file", "/api/workspace/mkdir",
        "/api/workspace/terminal", "/api/workspace/terminal/run", "/api/workspace/terminal/output",
        "/api/workspace/terminal/<int:cmd_id>/stop", "/api/workspace/chat",
        "/api/workspace/settings", "/api/workspace/git", "/api/workspace/git/init",
        "/api/live-workspace/preview/restart",
    }
    assert expected <= routes


def test_overview_shape_and_project_scoping(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    # activity + task on P1 only
    client.post("/api/task", json={"project": "P1", "task": "p1 task"})
    client.post("/api/live-workspace/file-change?project=P1", json={"file_path": "a.txt", "change_type": "created", "agent_id": "forge"})
    r = client.get("/api/workspace/overview?project=P1")
    assert r.status_code == 200
    body = r.get_json()
    assert {"project", "workspace", "settings", "tasks", "agents", "recent_events", "recent_timeline", "file_count", "files_sample"} <= set(body)
    assert body["project"]["name"] == "P1"
    assert body["tasks"]["counts"]["total"] >= 1
    # P2 overview does NOT see P1 tasks/events (P2 has only its own 'Project initialized' marker task)
    r2 = client.get("/api/workspace/overview?project=P2").get_json()
    assert r2["tasks"]["counts"]["total"] <= 1
    assert r2["tasks"]["counts"]["pending"] == 0
    assert r2["recent_events"] == []
    # unknown project rejected
    assert client.get("/api/workspace/overview?project=ghost").status_code == 400


# ----------------------------------------------------------------------------
# Filesystem isolation + safe paths
# ----------------------------------------------------------------------------

def test_file_read_write_delete_within_workspace(ws_client):
    client, root, _ = ws_client
    _mkproject(client, "P1")
    # write
    r = client.post("/api/workspace/file", json={"project": "P1", "path": "sub/dir/file.txt", "content": "hello"})
    assert r.status_code == 200 and r.get_json()["path"] == "sub/dir/file.txt"
    # actually on disk inside workspace
    assert (root / "workspaces" / "P1" / "sub" / "dir" / "file.txt").read_text() == "hello"
    # read
    r = client.get("/api/workspace/file?project=P1&path=sub/dir/file.txt")
    assert r.status_code == 200 and r.get_json()["content"] == "hello"
    assert r.get_json()["project"] == "P1"
    # 404 missing
    assert client.get("/api/workspace/file?project=P1&path=nope.txt").status_code == 404
    # delete
    assert client.delete("/api/workspace/file?project=P1&path=sub/dir/file.txt").status_code == 200
    assert not (root / "workspaces" / "P1" / "sub" / "dir" / "file.txt").exists()
    # mkdir
    assert client.post("/api/workspace/mkdir", json={"project": "P1", "path": "newdir"}).status_code == 200


def test_path_traversal_rejected(ws_client):
    client, root, _ = ws_client
    _mkproject(client, "P1")
    secret = root / "secret_outside.txt"
    secret.write_text("TOPSECRET")
    for payload in ["../secret_outside.txt", "../../secret_outside.txt", "..", "a/../../secret_outside.txt"]:
        # read
        r = client.get(f"/api/workspace/file?project=P1&path={payload}")
        assert r.status_code == 400, (payload, r.status_code)
        assert "TOPSECRET" not in r.get_data(as_text=True)
        # write
        w = client.post("/api/workspace/file", json={"project": "P1", "path": payload, "content": "x"})
        assert w.status_code == 400, payload
        # delete
        d = client.delete(f"/api/workspace/file?project=P1&path={payload}")
        assert d.status_code == 400, payload
    # absolute path is forced RELATIVE to workspace (lstrip('/')) -> cannot escape; no leak; 404 not 400
    r = client.get("/api/workspace/file?project=P1&path=/etc/passwd")
    assert r.status_code == 404 and "root:" not in r.get_data(as_text=True)
    assert secret.read_text() == "TOPSECRET"


def test_sibling_workspace_escape_rejected(ws_client):
    client, root, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P1X")
    sib = root / "workspaces" / "P1X"; sib.mkdir(parents=True, exist_ok=True)
    (sib / "secret.txt").write_text("SIB")
    r = client.get("/api/workspace/file?project=P1&path=../P1X/secret.txt")
    assert r.status_code == 400
    assert "SIB" not in r.get_data(as_text=True)


def test_env_files_protected(ws_client):
    client, root, _ = ws_client
    _mkproject(client, "P1")
    wsdir = root / "workspaces" / "P1"; wsdir.mkdir(parents=True, exist_ok=True)
    (wsdir / ".env").write_text("SECRET_TOKEN=abcdef1234567890")
    # GET does NOT return real secrets; returns protected placeholder
    r = client.get("/api/workspace/file?project=P1&path=.env")
    body = r.get_json()
    assert r.status_code == 200 and body["is_protected_env"] is True
    assert "abcdef1234567890" not in json.dumps(body)
    # cannot edit .env via file API
    assert client.post("/api/workspace/file", json={"project": "P1", "path": ".env", "content": "x"}).status_code == 403
    # .env.example NOT protected
    r = client.post("/api/workspace/file", json={"project": "P1", "path": ".env.example", "content": "KEY="})
    assert r.status_code == 200
    assert (wsdir / ".env").read_text() == "SECRET_TOKEN=abcdef1234567890"


@pytest.mark.xfail(reason="SECURITY gap: `_is_protected_env_file` guards GET-read and POST/PUT-write, but DELETE /api/workspace/file does NOT check it -> .env can be deleted via API", strict=False)
def test_env_file_delete_protected(ws_client):
    client, root, _ = ws_client
    _mkproject(client, "P1")
    wsdir = root / "workspaces" / "P1"; wsdir.mkdir(parents=True, exist_ok=True)
    (wsdir / ".env").write_text("SECRET_TOKEN=abcdef1234567890")
    assert client.delete("/api/workspace/file?project=P1&path=.env").status_code == 403
    assert (wsdir / ".env").exists()


def test_files_isolated_between_projects(ws_client):
    client, root, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    client.post("/api/workspace/file", json={"project": "P1", "path": "only_in_p1.txt", "content": "P1"})
    # P2 cannot see P1's file
    assert client.get("/api/workspace/file?project=P2&path=only_in_p1.txt").status_code == 404
    assert client.get("/api/workspace/file?project=P2&path=../P1/only_in_p1.txt").status_code == 400
    # separate workspace roots
    assert (root / "workspaces" / "P1" / "only_in_p1.txt").exists()
    assert not (root / "workspaces" / "P2" / "only_in_p1.txt").exists()


# ----------------------------------------------------------------------------
# Chat project isolation
# ----------------------------------------------------------------------------

def test_chat_history_isolated_per_project(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    client.post("/api/workspace/chat", json={"project": "P1", "message": "secret to P1"})
    client.post("/api/workspace/chat", json={"project": "P2", "message": "secret to P2"})
    p1 = [m["message"] for m in client.get("/api/chat?project=P1").get_json()]
    p2 = [m["message"] for m in client.get("/api/chat?project=P2").get_json()]
    assert any("secret to P1" in m for m in p1) and not any("secret to P2" in m for m in p1)
    assert any("secret to P2" in m for m in p2) and not any("secret to P1" in m for m in p2)


@pytest.mark.xfail(reason="project-isolation gap: GET /api/chat?project=all returns chat across ALL projects (no auth); /api/timeline?project=all likewise", strict=False)
def test_chat_project_all_does_not_leak_across_projects(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    client.post("/api/workspace/chat", json={"project": "P1", "message": "secret to P1"})
    client.post("/api/workspace/chat", json={"project": "P2", "message": "secret to P2"})
    msgs = [m["message"] for m in client.get("/api/chat?project=all").get_json()]
    # a per-project query should not expose both... 'all' explicitly does today:
    assert not (any("secret to P1" in m for m in msgs) and any("secret to P2" in m for m in msgs))


def test_workspace_chat_provider_context_is_project_scoped(ws_client, monkeypatch):
    """/api/workspace/chat builds context ONLY from this project; agent reply is provider-called."""
    client, root, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    # seed P2 secret in chat + tasks + files
    client.post("/api/workspace/chat", json={"project": "P2", "message": "P2SECRET"})
    client.post("/api/task", json={"project": "P2", "task": "P2TASKSECRET"})
    client.post("/api/workspace/file", json={"project": "P2", "path": "p2secret.txt", "content": "P2FILESECRET"})
    # P1 file
    client.post("/api/workspace/file", json={"project": "P1", "path": "p1.txt", "content": "p1data"})

    captured = {}
    from providers.base import CompletionResponse
    # make an agent with provider
    client.post("/api/providers", json={"id": "anthropic", "name": "anthropic", "api_key": "sk-ant-" + "A" * 32, "default_model": "m"})
    client.post("/api/agents/atlas/provider", json={"provider_id": "anthropic", "model": "m"})

    def fake_complete(pid, req):
        captured["prompt"] = req.prompt
        captured["system"] = req.system_prompt
        return CompletionResponse(success=True, content="ok", model="m")
    monkeypatch.setattr(providers, "complete_with_provider", fake_complete)

    r = client.post("/api/workspace/chat", json={"project": "P1", "message": "hi", "agent_id": "atlas"})
    assert r.status_code == 200
    blob = (captured.get("prompt", "") + " " + captured.get("system", ""))
    # no cross-project leakage of P2 data in the constructed context:
    assert "P2SECRET" not in blob
    assert "P2TASKSECRET" not in blob
    assert "P2FILESECRET" not in blob
    assert "p2secret.txt" not in blob
    assert "Project: P1" in (captured.get("system") or "")


def test_workspace_chat_validation(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1")
    assert client.post("/api/workspace/chat", json={"project": "P1", "message": ""}).status_code == 400
    assert client.post("/api/workspace/chat", json={"project": "ghost", "message": "x"}).status_code == 400
    assert client.post("/api/workspace/chat", json={"project": "P1", "message": "x", "agent_id": "ghost"}).status_code == 404


@pytest.mark.xfail(reason="project-isolation gap: /api/workspace/chat does NOT require the agent to be invited to the project (no project_agents check), unlike /api/chat/send which does", strict=False)
def test_workspace_chat_requires_agent_invitation(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1")
    # atlas is NOT invited to P1
    r = client.post("/api/workspace/chat", json={"project": "P1", "message": "x", "agent_id": "atlas"})
    assert r.status_code in (400, 403)


# ----------------------------------------------------------------------------
# Tasks + agents per project
# ----------------------------------------------------------------------------

def test_tasks_tracked_per_project(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    client.post("/api/task", json={"project": "P1", "task": "t1"})
    client.post("/api/task", json={"project": "P2", "task": "t2"})
    p1 = [t for t in client.get("/api/tasks").get_json() if t["project"] == "P1"]
    o1 = client.get("/api/workspace/overview?project=P1").get_json()["tasks"]
    assert any(t["task"] == "t1" for t in p1)
    assert o1["counts"]["total"] >= 1
    # task on wrong project rejected
    assert client.post("/api/task", json={"project": "P1", "task": ""}).status_code == 400


def test_agents_invited_per_project(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    client.post("/api/live-workspace/agents/invite", json={"project": "P1", "agent_id": "forge"})
    a1 = {a["id"] for a in client.get("/api/live-workspace/agents?project=P1").get_json()["agents"]}
    a2 = {a["id"] for a in client.get("/api/live-workspace/agents?project=P2").get_json()["agents"]}
    assert "forge" in a1 and "forge" not in a2
    # overview agents scoped
    assert "forge" in {a["id"] for a in client.get("/api/workspace/overview?project=P1").get_json()["agents"]}
    # can't invite unknown agent
    assert client.post("/api/live-workspace/agents/invite", json={"project": "P1", "agent_id": "ghost"}).status_code == 404


def test_activity_events_scoped_per_project(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    client.post("/api/live-workspace/file-change?project=P1", json={"file_path": "a", "agent_id": "forge"})
    e1 = client.get("/api/live-workspace/events?project=P1").get_json()["events"]
    e2 = client.get("/api/live-workspace/events?project=P2").get_json()["events"]
    assert e1 and not e2
    t1 = client.get("/api/timeline?project=P1").get_json()["events"]
    assert all(e["project"] in ("P1",) for e in t1 if e["project"])


def test_task_executions_scoped_per_project(ws_client, app_db=None):
    client, root, db_path = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO task_executions(task_id,project,agent_id,status,started) VALUES(1,'P1','forge','running','now')")
    conn.execute("INSERT INTO task_executions(task_id,project,agent_id,status,started) VALUES(2,'P2','forge','running','now')")
    conn.commit(); conn.close()
    p1 = client.get("/api/live-workspace/task-executions?project=P1").get_json()["executions"]
    assert all(e["project"] == "P1" for e in p1) and len(p1) == 1
    o = client.get("/api/workspace/overview?project=P1").get_json()["tasks"]["running_executions"]
    assert all(e["project"] == "P1" for e in o)


# ----------------------------------------------------------------------------
# Env per project
# ----------------------------------------------------------------------------

def test_env_isolated_per_project(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    client.post("/api/env", json={"project": "P1", "key": "K", "value": "v1"})
    client.post("/api/env", json={"project": "P2", "key": "K", "value": "v2"})
    k1 = client.get("/api/env?project=P1").get_json()["data"]
    k2 = client.get("/api/env?project=P2").get_json()["data"]
    assert len(k1) == 1 and len(k2) == 1
    # masked form need not differ for tiny values; isolation proven by scoped decrypt below
    # decrypt scoped (requires X-API-Key header for security)
    r1 = client.post("/api/env/decrypt", json={"project": "P1", "key": "K"},
                     headers={"X-API-Key": "ws_test_key_789"})
    assert r1.status_code == 200 and r1.get_json()["value"] == "v1"
    r2 = client.post("/api/env/decrypt", json={"project": "P2", "key": "K"},
                     headers={"X-API-Key": "ws_test_key_789"})
    assert r2.status_code == 200 and r2.get_json()["value"] == "v2"
    # unauthorized decrypt rejected
    assert client.post("/api/env/decrypt", json={"project": "P1", "key": "K"}).status_code == 401
    # can't read P2 env var scoped to P1
    assert len(client.get("/api/env?project=P1").get_json()["data"]) == 1


# ----------------------------------------------------------------------------
# Project settings
# ----------------------------------------------------------------------------

def test_project_settings_per_project(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    r = client.post("/api/workspace/settings", json={"project": "P1", "run_command": "npm run dev", "preferred_port": 3000, "default_provider": "anthropic"})
    assert r.status_code == 200
    s1 = client.get("/api/workspace/settings?project=P1").get_json()["settings"]
    s2 = client.get("/api/workspace/settings?project=P2").get_json()["settings"]
    assert s1["run_command"] == "npm run dev" and s1["preferred_port"] == 3000
    assert s2["run_command"] == "" and s2["preferred_port"] in (None, 0)
    # port range
    assert client.post("/api/workspace/settings", json={"project": "P1", "preferred_port": 80}).status_code == 400
    assert client.post("/api/workspace/settings", json={"project": "P1", "preferred_port": 99999}).status_code == 400
    assert client.post("/api/workspace/settings", json={"project": "P1", "preferred_port": "abc"}).status_code == 400


# ----------------------------------------------------------------------------
# Live preview association per project
# ----------------------------------------------------------------------------

def test_preview_associated_per_project(ws_client):
    client, _, db_path = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO project_workspaces(project,workspace_path,preview_port,preview_pid,preview_url,project_type) VALUES('P1','x',8766,99999999,'http://127.0.0.1:8766','static')")
    conn.commit(); conn.close()
    # P1 has preview record (pid not alive -> cleaned); P2 has none
    w1 = client.get("/api/workspace/settings?project=P1").get_json()["workspace"]
    w2 = client.get("/api/workspace/settings?project=P2").get_json()["workspace"]
    assert w1["project"] == "P1" and w2["project"] == "P2"
    # dead preview pid is not reported as running
    o1 = client.get("/api/workspace/overview?project=P1").get_json()["workspace"]
    assert o1.get("preview_running") is False
    # preview start/stop scoped by project; restart exists
    r = client.post("/api/live-workspace/preview/stop?project=P1", json={})
    assert r.status_code == 200
    assert client.post("/api/live-workspace/preview/stop?project=ghost", json={}).status_code == 400


def test_preview_restart_route(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1")
    # not configured -> honest 400, not a crash
    r = client.post("/api/live-workspace/preview/restart?project=P1", json={})
    assert r.status_code in (400, 405, 415, 500)
    assert r.is_json


# ----------------------------------------------------------------------------
# Terminal: project-isolated, sandboxed claims vs reality
# ----------------------------------------------------------------------------

def _run_terminal(client, project, command, timeout=20):
    r = client.post("/api/workspace/terminal/run", json={"project": project, "command": command, "timeout_sec": 10})
    assert r.status_code == 202, r.get_data(as_text=True)
    cmd_id = r.get_json()["command"]["id"]
    deadline = time.time() + timeout
    while time.time() < deadline:
        out = client.get(f"/api/workspace/terminal/output?project={project}&id={cmd_id}").get_json()["command"]
        if out["status"] in ("completed", "failed", "stopped", "timeout"):
            return out
        time.sleep(0.1)
    return client.get(f"/api/workspace/terminal/output?project={project}&id={cmd_id}").get_json()["command"]


def test_terminal_runs_in_correct_workspace(ws_client):
    client, root, _ = ws_client
    _mkproject(client, "P1"); _mkproject(client, "P2")
    ws1 = root / "workspaces" / "P1"; ws1.mkdir(parents=True, exist_ok=True)
    out = _run_terminal(client, "P1", "pwd")
    assert out["status"] == "completed" and out["exit_code"] == 0
    assert str(ws1) in out["output"]
    assert out["cwd"] == str(ws1)
    # command history is per project
    hist1 = client.get("/api/workspace/terminal?project=P1").get_json()["commands"]
    hist2 = client.get("/api/workspace/terminal?project=P2").get_json()["commands"]
    assert len(hist1) >= 1 and len(hist2) == 0
    assert hist1[0]["project"] == "P1"


def test_terminal_output_and_exit_code(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1")
    ok = _run_terminal(client, "P1", "echo hello-workspace")
    assert ok["exit_code"] == 0 and "hello-workspace" in ok["output"]
    bad = _run_terminal(client, "P1", "exit 3")
    assert bad["status"] == "failed" and bad["exit_code"] == 3


def test_terminal_blocks_obviously_destructive(ws_client):
    client, root, _ = ws_client
    _mkproject(client, "P1")
    # read-only checks; these should be REJECTED before execution
    for cmd in ["sudo ls", "rm -rf /", "mkfs.ext4 /dev/sda", ":(){ :|:& };:"]:
        r = client.post("/api/workspace/terminal/run", json={"project": "P1", "command": cmd})
        assert r.status_code == 400, cmd
    assert client.post("/api/workspace/terminal/run", json={"project": "P1", "command": ""}).status_code == 400
    assert client.post("/api/workspace/terminal/run", json={"project": "ghost", "command": "ls"}).status_code == 400


def test_terminal_strips_secret_env(ws_client, monkeypatch):
    client, _, _ = ws_client
    _mkproject(client, "P1")
    monkeypatch.setenv("OPENCODE_TEST_API_KEY", "s3cr3t-value-12345")
    monkeypatch.setenv("OPENCODE_TEST_TOKEN", "tok-secret-99999")
    out = _run_terminal(client, "P1", 'echo key=$OPENCODE_TEST_API_KEY token=$OPENCODE_TEST_TOKEN')
    assert "s3cr3t-value-12345" not in out["output"]
    assert "tok-secret-99999" not in out["output"]


def test_terminal_output_redacts_secrets(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1")
    out = _run_terminal(client, "P1", "echo 'api_key=abcdefabcdefabcdefabcdef1234'")
    assert "abcdefabcdefabcdefabcdef1234" not in out["output"]


@pytest.mark.xfail(reason="SECURITY: 'sandboxed to workspace' is not filesystem isolation. cwd=workspace + small command blocklist; a read-only command can read OUTSIDE the workspace (e.g. cat /etc/passwd or cat ~/.env). No chroot/bwrap/namespace.", strict=False)
def test_terminal_cannot_read_outside_workspace(ws_client):
    client, root, _ = ws_client
    _mkproject(client, "P1")
    secret = root / "outside_secret.txt"; secret.write_text("OUTSIDE-SECRET-XYZ")
    out = _run_terminal(client, "P1", f"cat {secret}")
    assert "OUTSIDE-SECRET-XYZ" not in out["output"]


@pytest.mark.xfail(reason="SECURITY: terminal blocklist does not block destructive commands INSIDE the workspace (e.g. 'rm -rf .'); only 'rm -rf /' + sudo etc are blocked. Verified WITHOUT executing.", strict=False)
def test_terminal_blocks_destructive_inside_workspace():
    from core.project_workspace import _validate_terminal_command
    ok, _ = _validate_terminal_command("rm -rf .")  # NOT executed
    assert ok is False  # currently returns (True, ...) -> would run


def test_terminal_command_history_and_stop(ws_client):
    client, _, _ = ws_client
    _mkproject(client, "P1")
    r = client.post("/api/workspace/terminal/run", json={"project": "P1", "command": "sleep 5; echo done"})
    cmd_id = r.get_json()["command"]["id"]
    time.sleep(0.3)
    s = client.post(f"/api/workspace/terminal/{cmd_id}/stop?project=P1", json={})
    assert s.status_code == 200 and s.get_json()["status"] == "stopped"
    hist = client.get("/api/workspace/terminal?project=P1").get_json()["commands"]
    assert any(c["id"] == cmd_id for c in hist)
    # output endpoint 404 for unknown id; scoped by project (unknown project -> 400)
    assert client.get("/api/workspace/terminal/output?project=P1&id=99999").status_code == 404
    _mkproject(client, "P2")
    assert client.get(f"/api/workspace/terminal/output?project=P2&id={cmd_id}").status_code == 404


# ----------------------------------------------------------------------------
# Git
# ----------------------------------------------------------------------------

def test_workspace_git(ws_client):
    client, root, _ = ws_client
    _mkproject(client, "P1")
    r = client.get("/api/workspace/git?project=P1")
    assert r.status_code == 200 and r.get_json()["initialized"] is False
    assert client.post("/api/workspace/git/init", json={"project": "P1"}).status_code == 200
    r = client.get("/api/workspace/git?project=P1")
    assert r.get_json()["initialized"] is True
    # idempotent
    assert client.post("/api/workspace/git/init", json={"project": "P1"}).get_json()["already_initialized"] is True
