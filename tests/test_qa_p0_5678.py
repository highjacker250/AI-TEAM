"""
OpenCode QA — PINNED P0-5/6/7/8 regression tests (owned test file ONLY).

Edit rules: only tests/. NOT app.py/core/providers/task_runner/templates. No git. No production.
Isolated temp DB + temp workspace + temp locks; no real keys; no network; no destructive ops; no fake PASS.
Known-defect tests xfail(strict=False, reason=...); nothing skipped; VERIFIED only with command + output seen.
Run only: python3 -m pytest tests/test_qa_p0_5678.py -q
"""
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

PROD_DB = (REPO / "database.sqlite").resolve()


@pytest.fixture()
def sb(tmp_path, monkeypatch):
    import app as appmod
    import providers.manager as pm
    import task_runner as tr
    import core.library as lib

    db = (tmp_path / "qa.sqlite").resolve(); db.touch()
    root = (tmp_path / "repo").resolve(); (root / "workspaces").mkdir(parents=True); (root / "uploads").mkdir(parents=True)
    monkeypatch.setenv("DATABASE_PATH", str(db))
    monkeypatch.setattr(appmod, "DB", db); monkeypatch.setattr(appmod, "ROOT", root)
    monkeypatch.setattr(pm, "DB", db); monkeypatch.setattr(tr, "DB", db)
    monkeypatch.setattr(tr, "RUNNER_LOCK", tmp_path / ".t.lock"); monkeypatch.setattr(tr, "RUNNER_PID", tmp_path / ".t.pid")
    monkeypatch.setattr(lib, "STORE", root / "uploads")
    pm.init_provider_tables(); appmod.init(); appmod.app.config["TESTING"] = False
    k = sqlite3.connect(db); k.execute("INSERT OR IGNORE INTO projects(name) VALUES('General')"); k.commit(); k.close()
    ws = root / "workspaces" / "P"; ws.mkdir(parents=True, exist_ok=True)
    k = sqlite3.connect(db); k.execute("INSERT OR IGNORE INTO projects(name) VALUES('P')")
    k.execute("INSERT OR REPLACE INTO project_workspaces(project,workspace_path) VALUES('P',?)", (str(ws),)); k.commit(); k.close()
    assert db != PROD_DB
    return type("S", (), {"appmod": appmod, "tr": tr, "pm": pm, "db": db, "root": root, "ws": ws,
                          "client": appmod.app.test_client(), "tmp": tmp_path})()


# ============================ P0-5 ==========================================
@pytest.mark.xfail(strict=False, reason="P0-5: providers.manager.DB + task_runner.DB + RUNNER_* hardcoded ROOT/database.sqlite; core.tool_registry/core.knowledge_base/core.mcp_registry DB; not honoring DATABASE_PATH. (tests patch manually.)")
def test_p0_5_database_path_honored(sb, monkeypatch, tmp_path):
    import providers.manager as pm
    import task_runner as tr
    # fresh process-like: env DATABASE_PATH set to a NEW temp DB
    other = (tmp_path / "other.sqlite").resolve(); other.touch()
    monkeypatch.setenv("DATABASE_PATH", str(other))
    # without manual patching, modules should use env; currently they keep patched/root -> isolation breaks
    assert pm.DB == other and tr.DB == other


def test_p0_5_no_production_when_temp(sb):
    assert sb.db != PROD_DB and sb.pm.DB != PROD_DB and sb.tr.DB != PROD_DB


# ============================ P0-6 ==========================================
@pytest.mark.xfail(strict=False, reason="P0-6: terminal not sandboxed; `bash -lc`; cwd=workspace; narrow blocklist; `_build_safe_env`+`bash -l` profile re-source; can read outside workspace; no FS/process jail; no confirm.")
def test_p0_6_terminal_sandboxed(sb, tmp_path):
    outside = tmp_path / "outside_secret.txt"; outside.write_text("OUTSIDE")
    r = sb.client.post("/api/workspace/terminal/run", json={"project": "P", "command": f"cat '{outside}'"})
    assert r.status_code == 400  # currently 202 + would read outside; no sandbox


def test_p0_6_dangerous_commands_blocked_without_executing(sb):
    from core.project_workspace import _validate_terminal_command
    for cmd in ["rm -rf /", "mkfs.ext4 /dev/sda", "dd if=", "shutdown", "sudo", "su root", ":(){ :|:& };:"]:
        ok, _ = _validate_terminal_command(cmd); assert not ok, cmd
    # narrow blocklist allows these (not executed):
    for cmd in ["rm -rf .", "rm -rf *", "find . -delete", "curl x", "mv a b", "chmod -R 777 .", "git clean -fdx", "pip install x"]:
        ok, _ = _validate_terminal_command(cmd); assert ok, cmd  # documents narrowness


@pytest.mark.xfail(strict=False, reason="P0-6: `_build_safe_env` scrubs secret-named env but `bash -lc` sources profile re-adding secrets; no real sandbox.")
def test_p0_6_bash_login_does_not_readd_secrets(sb, tmp_path, monkeypatch):
    home = tmp_path / "home"; home.mkdir(); (home / ".bash_profile").write_text("export DUMMY_SECRET=leaked\n")
    monkeypatch.setenv("HOME", str(home))
    r = sb.client.post("/api/workspace/terminal/run", json={"project": "P", "command": "echo D=$DUMMY_SECRET"})
    cid = r.get_json()["command"]["id"]; out = poll(sb.client, "P", cid)
    assert "leaked" not in out


# ============================ P0-7 ==========================================
class _FP:
    def complete(self, request):
        from providers import CompletionResponse
        return CompletionResponse(success=True, content="X", error=None, error_type=None)


@pytest.mark.xfail(strict=False, reason="P0-7: task_runner _execute_code_task/_execute_deploy_task no workspace containment; AI path ../ escapes; `.env` writable; no resolve+relative_to.")
def test_p0_7_task_runner_workspace_containment(sb, monkeypatch):
    import json as _json
    from providers import CompletionResponse
    plan = _json.dumps({"files": [{"path": "../escaped.txt", "purpose": "x", "language": "txt"}], "summary": "x"})
    calls = {"n": 0}
    def fake(provider, request, max_attempts=2):
        calls["n"] += 1
        return CompletionResponse(success=True, content=(plan if calls["n"] == 1 else "PWNED"), error=None, error_type=None)
    monkeypatch.setattr(sb.tr, "complete_with_retry", fake)
    ctx = sb.tr.TaskExecutionContext(execution_id=1, task_id=1, project="P", agent_id="forge",
                                     task_description="t", provider=_FP(), model="m", workspace_path=sb.ws, stop_flag=threading.Event())
    sb.tr.TaskRunner()._execute_code_task(ctx, "sys")
    assert not (sb.ws.parent / "escaped.txt").exists()


@pytest.mark.xfail(strict=False, reason="P0-7: providers.forge.write_file_with_fallback + `_is_protected_env_file` not applied; `.env` writable by agent.")
def test_p0_7_env_protected_from_agent_writes(sb):
    (sb.ws / ".env").write_text("SECRET=1")
    r = sb.client.post("/api/workspace/file", json={"project": "P", "path": ".env", "content": "SECRET=2"})
    assert r.status_code == 403  # workspace API; but task_runner would still write .env
    assert (sb.ws / ".env").read_text() == "SECRET=1"


# ============================ P0-8 ==========================================
def test_p0_8_env_read_and_write_protected(sb):
    (sb.ws / ".env").write_text("SECRET=1")
    assert sb.client.post("/api/workspace/file", json={"project": "P", "path": ".env", "content": "x"}).status_code == 403
    assert "SECRET=1" not in sb.client.get("/api/workspace/file", query_string={"project": "P", "path": ".env"}).get_data(as_text=True)


@pytest.mark.xfail(strict=False, reason="P0-8: DELETE /api/workspace/file can delete `.env`; `_is_protected_env_file` applied to read+write NOT delete.")
def test_p0_8_env_delete_protected(sb):
    (sb.ws / ".env").write_text("SECRET=1")
    r = sb.client.delete("/api/workspace/file", query_string={"project": "P", "path": ".env"})
    assert r.status_code == 403 and (sb.ws / ".env").exists()


def poll(c, project, cmd_id, timeout=15):
    import time
    end = time.time() + timeout
    while time.time() < end:
        cmd = c.get("/api/workspace/terminal/output", query_string={"project": project, "id": cmd_id}).get_json().get("command", {})
        if cmd.get("status") in ("completed", "failed", "stopped", "timeout"):
            return cmd.get("output", "")
        time.sleep(0.1)
    return "TIMEOUT"
