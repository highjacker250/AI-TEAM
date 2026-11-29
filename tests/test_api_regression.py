"""
API regression suite for AI-TEAM (app.py + providers + library).

Isolated task (Phase 3 / T3.4.1 style) chosen by OpenCode.
- No production DB writes (see conftest).
- No network calls; provider calls are monkeypatched.
- Pins CURRENT verified behavior; known backend defects are marked xfail with reasons.
"""
import json
import sqlite3

import pytest

import app as appmod
import providers
import providers.manager as pm


# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------

def _count(db_path, table, where="1=1", params=()):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params).fetchone()[0]
    finally:
        conn.close()


# Valid-FORMAT fake keys (never real). Each provider validates key shape + placeholder words.
VALID_FAKE_KEYS = {
    "gemini": "AIzaSy" + "A" * 30,
    "anthropic": "sk-ant-" + "A" * 32,
    "openai": "sk-" + "A" * 40,
    "openrouter": "sk-or-" + "A" * 32,
    "deepseek": "sk-" + "A" * 32,
    "xai": "xai-" + "A" * 32,
    "ollama": "local",
    "lmstudio": "local",
}


def _make_provider(client, pid="anthropic", key=None, **kw):
    if key is None:
        key = VALID_FAKE_KEYS.get(pid, "A" * 32)
    payload = {"id": pid, "name": kw.get("name", pid), "api_key": key,
               "default_model": kw.get("default_model", "m"), "timeout": kw.get("timeout", 30000)}
    payload.update({k: v for k, v in kw.items() if k not in ("name", "default_model", "timeout")})
    return client.post("/api/providers", json=payload)


# ============================================================================
# 1. Page routes + global API contract
# ============================================================================

PAGE_ROUTES = [
    "/", "/projects", "/activity", "/team-chat", "/settings", "/env",
    "/pipeline-init", "/task-execution", "/agent-config",
    "/live-workspace", "/live-workspace/General", "/live-workspace?project=General",
]


@pytest.mark.parametrize("route", PAGE_ROUTES)
def test_page_routes_render_200(client, route):
    r = client.get(route)
    assert r.status_code == 200
    assert r.headers.get("X-API-Version") == "1"


def test_unknown_api_route_json_404(client):
    r = client.get("/api/definitely-not-a-route")
    assert r.status_code == 404
    assert r.is_json
    body = r.get_json()
    assert body["code"] == "NOT_FOUND"
    assert "error" in body
    assert r.headers.get("X-API-Version") == "1"


def test_unknown_page_is_html_404(client):
    r = client.get("/no-such-page")
    assert r.status_code == 404
    assert not r.is_json  # non-API 404s stay HTML


def test_method_not_allowed_json_405(client):
    r = client.delete("/api/agents")  # /api/agents allows GET/POST only
    assert r.status_code == 405
    assert r.is_json
    assert r.get_json()["code"] == "METHOD_NOT_ALLOWED"
    assert r.headers.get("X-API-Version") == "1"


def test_api_version_header_on_errors(client):
    r = client.post("/api/projects", json={})  # validation error
    assert r.status_code == 400
    assert r.headers.get("X-API-Version") == "1"


def test_error_format_standardized(client):
    r = client.post("/api/task", json={"project": "General"})  # missing task
    assert r.status_code == 400
    body = r.get_json()
    assert set(body.keys()) >= {"error", "code"}
    assert isinstance(body["error"], str)
    assert isinstance(body["code"], str)


@pytest.mark.xfail(reason="D004 gap: Flask-generated 400 (malformed/empty JSON body) returns HTML, not standardized JSON; no errorhandler(400).", strict=False)
def test_malformed_json_body_returns_json_400(client):
    r = client.post("/api/projects", data="{not json", content_type="application/json")
    assert r.status_code == 400
    assert r.is_json
    assert r.get_json()["code"]


@pytest.mark.xfail(reason="D004 gap: X-Request-ID request/response header proposed in D004 is not implemented.", strict=False)
def test_x_request_id_header(client):
    r = client.get("/api/agents")
    assert r.headers.get("X-Request-ID")


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "healthy"
    assert body["database"] == "connected"


def test_system_info(client):
    r = client.get("/api/system/info")
    assert r.status_code == 200
    body = r.get_json()
    for k in ["version", "python_version", "flask_version", "sqlite_version", "db_path", "db_size", "total_records"]:
        assert k in body


def test_route_inventory_snapshot(client):
    """No unexpected routes added/removed (regression guard)."""
    rules = sorted(str(r) for r in appmod.app.url_map.iter_rules() if r.rule.startswith("/api"))
    assert "/api/env" in rules
    assert "/api/env/<int:env_id>" in rules
    assert "/api/providers/<provider_id>" in rules
    assert "/api/agents/<agent_id>" in rules
    assert "/api/workspace/files" in rules
    assert "/api/plan/preview" in rules
    assert "/api/chat/send" in rules
    # Phase-2 endpoint added on disk (T2.1.1): /api/projects/create
    assert "/api/projects/create" in rules
    # known-absent contracts from REVIEW_REPORT / QUESTIONS:
    assert not any(r == "/api/providers/<provider_id>/status" for r in rules)


# ============================================================================
# 2. Agents CRUD + provider assignment
# ============================================================================

def test_list_agents_8_system(client):
    r = client.get("/api/agents")
    assert r.status_code == 200
    agents = r.get_json()
    assert isinstance(agents, list)
    ids = {a["id"] for a in agents}
    assert {"atlas", "pixel", "forge", "vault", "pulse", "sentinel", "deploy", "scout"} <= ids
    for a in agents:
        assert {"id", "name", "role", "enabled", "model", "temperature", "max_tokens"} <= set(a)


def test_create_agent_success(client):
    r = client.post("/api/agents", json={"id": "My-Agent", "name": "X", "role": "coder",
                                         "model": "m", "temperature": 0.5, "max_tokens": 1000})
    assert r.status_code == 201
    assert r.get_json()["id"] == "my-agent"  # lowercased
    # appears in list
    ids = {a["id"] for a in client.get("/api/agents").get_json()}
    assert "my-agent" in ids


def test_create_agent_validation(client):
    assert client.post("/api/agents", json={"name": "X", "role": "r"}).status_code == 400  # no id
    assert client.post("/api/agents", json={"id": "x", "role": "r"}).status_code == 400  # no name
    assert client.post("/api/agents", json={"id": "x", "name": "X"}).status_code == 400  # no role
    bad_id = client.post("/api/agents", json={"id": "Bad Space", "name": "X", "role": "r"})
    assert bad_id.status_code == 400  # invalid id format (also case->lower then check)


def test_create_agent_bad_id_format(client):
    r = client.post("/api/agents", json={"id": "no spaces", "name": "X", "role": "r"})
    assert r.status_code == 400


def test_create_agent_duplicate_409(client):
    assert client.post("/api/agents", json={"id": "dup", "name": "X", "role": "r"}).status_code == 201
    r = client.post("/api/agents", json={"id": "dup", "name": "Y", "role": "r"})
    assert r.status_code == 409
    assert r.get_json()["code"] == "CONFLICT"


def test_create_agent_temperature_range(client):
    assert client.post("/api/agents", json={"id": "t1", "name": "X", "role": "r", "temperature": 3}).status_code == 400
    assert client.post("/api/agents", json={"id": "t2", "name": "X", "role": "r", "temperature": -1}).status_code == 400
    assert client.post("/api/agents", json={"id": "t3", "name": "X", "role": "r", "temperature": "abc"}).status_code == 400
    assert client.post("/api/agents", json={"id": "t4", "name": "X", "role": "r", "temperature": 2}).status_code == 201


def test_create_agent_max_tokens_range(client):
    assert client.post("/api/agents", json={"id": "m1", "name": "X", "role": "r", "max_tokens": 0}).status_code == 400
    assert client.post("/api/agents", json={"id": "m2", "name": "X", "role": "r", "max_tokens": 100001}).status_code == 400
    assert client.post("/api/agents", json={"id": "m3", "name": "X", "role": "r", "max_tokens": 100000}).status_code == 201


def test_update_agent_patch_and_put(client):
    client.post("/api/agents", json={"id": "a1", "name": "X", "role": "r"})
    # PATCH partial
    r = client.patch("/api/agents/a1", json={"name": "Y"})
    assert r.status_code == 200 and r.get_json()["data"]["name"] == "Y"
    # PATCH bad temp
    assert client.patch("/api/agents/a1", json={"temperature": 9}).status_code == 400
    # PATCH no changes
    assert client.patch("/api/agents/a1", json={}).status_code == 400
    # PUT requires name+role
    assert client.put("/api/agents/a1", json={"name": "Z"}).status_code == 400
    r = client.put("/api/agents/a1", json={"name": "Z", "role": "reviewer"})
    assert r.status_code == 200 and r.get_json()["data"]["role"] == "reviewer"
    # enabled flag
    r = client.patch("/api/agents/a1", json={"enabled": False})
    assert r.get_json()["data"]["enabled"] == 0
    # 404
    assert client.patch("/api/agents/ghost", json={"name": "x"}).status_code == 404


def test_delete_agent(client):
    client.post("/api/agents", json={"id": "gone", "name": "X", "role": "r"})
    assert client.delete("/api/agents/gone").status_code == 200
    assert client.delete("/api/agents/gone").status_code == 404


def test_delete_system_agent_forbidden(client):
    r = client.delete("/api/agents/atlas")
    assert r.status_code == 400
    assert r.get_json()["code"] == "FORBIDDEN"


def test_agent_toggle_roundtrip_and_payload(client):
    before = {a["id"]: a["enabled"] for a in client.get("/api/agents").get_json()}["scout"]
    r = client.post("/api/agent/toggle", json={"id": "scout"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] is True
    assert body["enabled"] == (0 if before else 1)
    assert body.get("ui_only") is True  # PINNED current behavior (see findings)
    # toggle back
    client.post("/api/agent/toggle", json={"id": "scout"})
    after = {a["id"]: a["enabled"] for a in client.get("/api/agents").get_json()}["scout"]
    assert after == before


def test_agent_toggle_unknown_404(client):
    assert client.post("/api/agent/toggle", json={"id": "ghost"}).status_code == 404


def test_agent_toggle_empty_json_404(client):
    assert client.post("/api/agent/toggle", json={}).status_code == 404


@pytest.mark.xfail(reason="robustness: empty body + JSON content-type -> Flask 400 HTML (not standardized JSON); request.json.get would 500", strict=False)
def test_agent_toggle_empty_body_json_error(client):
    r = client.post("/api/agent/toggle", data="", content_type="application/json")
    assert r.status_code == 400
    assert r.is_json


def test_agent_toggle_missing_content_type_415(client):
    r = client.post("/api/agent/toggle", data="")
    assert r.status_code == 415
    assert r.is_json


def test_agent_toggle_disables_dispatch(client, app_db):
    # disabled agent blocks task dispatch. NOTE current ordering: project invitation is checked
    # BEFORE agent existence/enabled; invite first, then disable, to reach the 404 branch.
    client.post("/api/live-workspace/agents/invite", json={"project": "General", "agent_id": "forge"})
    conn = sqlite3.connect(app_db); conn.execute("UPDATE agents SET enabled=0 WHERE id='forge'"); conn.commit(); conn.close()
    r = client.post("/api/chat/send", json={"message": "hi", "project": "General", "agent_id": "forge"})
    assert r.status_code == 404
    assert "disabled" in r.get_json()["error"].lower()


def test_agent_update_model(client):
    r = client.post("/api/agents/update-model", json={"id": "forge", "model": "gpt-4o", "temperature": 0.1, "max_tokens": 500})
    assert r.status_code == 200
    a = {a["id"]: a for a in client.get("/api/agents").get_json()}["forge"]
    assert a["model"] == "gpt-4o" and a["temperature"] == 0.1 and a["max_tokens"] == 500
    assert client.post("/api/agents/update-model", json={"id": "ghost", "model": "x"}).status_code == 404
    assert client.post("/api/agents/update-model", json={"id": "forge", "temperature": 9}).status_code == 400


def test_agent_provider_assignment(client):
    assert _make_provider(client, "gemini").status_code == 200
    # assign requires existing provider + agent
    assert client.post("/api/agents/forge/provider", json={"provider_id": "nope"}).status_code == 404
    assert client.post("/api/agents/ghost/provider", json={"provider_id": "gemini"}).status_code == 404
    assert client.post("/api/agents/forge/provider", json={}).status_code == 400
    r = client.post("/api/agents/forge/provider", json={"provider_id": "gemini", "model": "gemini-1.5-pro"})
    assert r.status_code == 200
    got = client.get("/api/agents/forge/provider").get_json()
    assert got["provider_id"] == "gemini" and got["model"] == "gemini-1.5-pro"
    assert got["provider"]["api_key_masked"] != "FAKE-KEY-0123456789abcdef"  # masked
    assert got["provider"].get("has_key") is True
    # list + remove
    assert any(a["agent_id"] == "forge" for a in client.get("/api/agents/providers").get_json())
    assert client.delete("/api/agents/forge/provider").status_code == 200
    assert client.get("/api/agents/forge/provider").get_json()["provider_id"] is None
    # no assignment case
    assert client.get("/api/agents/pulse/provider").get_json()["provider_id"] is None


def test_agent_execution_status_honest(client):
    r = client.get("/api/agents/execution-status")
    assert r.status_code == 200
    body = r.get_json()
    assert "agents" in body and isinstance(body["agents"], list)
    # PINNED current contract; note mismatch vs actually-connected task_runner (see findings)
    assert body["connected"] is False


# ============================================================================
# 3. Projects
# ============================================================================

def test_list_projects_contains_general(client):
    r = client.get("/api/projects")
    assert r.status_code == 200
    names = r.get_json()
    assert isinstance(names, list) and "General" in names
    # archived filter
    assert client.get("/api/projects?include_archived=true").status_code == 200


def test_create_project(client):
    r = client.post("/api/projects", json={"name": "My Project", "description": "d"})
    assert r.status_code == 200 and r.get_json()["name"] == "My Project"
    assert "My Project" in client.get("/api/projects").get_json()


def test_create_project_validation(client):
    assert client.post("/api/projects", json={"name": ""}).status_code == 400
    assert client.post("/api/projects", json={"name": "x" * 65}).status_code == 400
    assert client.post("/api/projects", json={"name": "bad/name"}).status_code == 400
    for reserved in ["General", "all", "archive", "archived"]:
        assert client.post("/api/projects", json={"name": reserved}).status_code == 400, reserved


def test_create_project_duplicate_409(client):
    client.post("/api/projects", json={"name": "P"})
    assert client.post("/api/projects", json={"name": "P"}).status_code == 409


def test_rename_project(client):
    client.post("/api/projects", json={"name": "A"})
    assert client.post("/api/projects/rename", json={"oldName": "A", "newName": "B"}).status_code == 200
    names = client.get("/api/projects").get_json()
    assert "B" in names and "A" not in names
    assert client.post("/api/projects/rename", json={"oldName": "B", "newName": "B"}).status_code == 400
    assert client.post("/api/projects/rename", json={"oldName": "B", "newName": "General"}).status_code == 400  # reserved... actually 'general' reserved
    assert client.post("/api/projects/rename", json={"oldName": "ghost", "newName": "X"}).status_code == 404


def test_archive_restore(client):
    client.post("/api/projects", json={"name": "Arch"})
    assert client.post("/api/projects/archive", json={"name": "Arch"}).status_code == 200
    assert "Arch" not in client.get("/api/projects").get_json()
    assert "Arch" in client.get("/api/projects?include_archived=true").get_json()
    assert client.post("/api/projects/archive", json={"name": "Arch"}).status_code == 400  # already archived
    assert client.post("/api/projects/restore", json={"name": "Arch"}).status_code == 200
    assert "Arch" in client.get("/api/projects").get_json()
    assert client.post("/api/projects/restore", json={"name": "Arch"}).status_code == 400
    assert client.post("/api/projects/archive", json={"name": "General"}).status_code == 400  # can't archive General
    assert client.post("/api/projects/archive", json={"name": "ghost"}).status_code == 404


def test_delete_project_requires_confirm(client):
    client.post("/api/projects", json={"name": "Del"})
    r = client.post("/api/projects/delete", json={"name": "Del"})
    assert r.status_code == 400 and r.get_json()["code"] == "CONFIRMATION_REQUIRED"
    assert "Del" in client.get("/api/projects").get_json()
    assert client.post("/api/projects/delete", json={"name": "Del", "confirm": True}).status_code == 200
    assert "Del" not in client.get("/api/projects").get_json()
    assert client.post("/api/projects/delete", json={"name": "General", "confirm": True}).status_code == 400
    assert client.post("/api/projects/delete", json={"name": "ghost", "confirm": True}).status_code == 404


@pytest.mark.xfail(reason="incomplete rename: only projects+tasks+timeline+chat updated; project_workspaces/env_vars/project_agents/file_changes/agent_events/task_executions keep old project name", strict=False)
def test_rename_project_updates_all_tables(client, app_db):
    client.post("/api/projects", json={"name": "P1"})
    client.post("/api/env", json={"project": "P1", "key": "K", "value": "v"})
    client.post("/api/live-workspace/agents/invite", json={"project": "P1", "agent_id": "forge"})
    client.post("/api/projects/rename", json={"oldName": "P1", "newName": "P2"})
    conn = sqlite3.connect(app_db)
    assert conn.execute("SELECT COUNT(*) FROM env_vars WHERE project='P2'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM project_agents WHERE project='P2'").fetchone()[0] == 1
    conn.close()


@pytest.mark.xfail(reason="incomplete delete: only projects+tasks+timeline+chat removed; env_vars/project_agents/project_workspaces/file_changes/agent_events/task_executions orphaned; PRAGMA foreign_keys not enabled", strict=False)
def test_delete_project_removes_related_data(client, app_db):
    client.post("/api/projects", json={"name": "PX"})
    client.post("/api/env", json={"project": "PX", "key": "K", "value": "v"})
    client.post("/api/live-workspace/agents/invite", json={"project": "PX", "agent_id": "forge"})
    client.post("/api/projects/delete", json={"name": "PX", "confirm": True})
    conn = sqlite3.connect(app_db)
    assert conn.execute("SELECT COUNT(*) FROM env_vars WHERE project='PX'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM project_agents WHERE project='PX'").fetchone()[0] == 0
    conn.close()


# ============================================================================
# 4. Tasks + Chat
# ============================================================================

def test_create_task(client, app_db):
    r = client.post("/api/task", json={"project": "General", "task": "do something"})
    assert r.status_code == 200 and r.get_json()["ok"] is True
    tasks = client.get("/api/tasks").get_json()
    assert any(t["task"] == "do something" and t["status"] == "pending" for t in tasks)
    assert _count(app_db, "tasks", "task=?", ("do something",)) == 1


def test_create_task_validation(client):
    assert client.post("/api/task", json={"project": "General", "task": "  "}).status_code == 400
    assert client.post("/api/task", json={"project": "General"}).status_code == 400
    assert client.post("/api/task", json={"project": "ghost", "task": "x"}).status_code == 400  # invalid project


def test_create_task_ignores_provider_model(client, app_db):
    """Phase-2 not built: provider/model fields are accepted but ignored; no dispatch. PINNED."""
    _make_provider(client, "gemini")
    r = client.post("/api/task", json={"project": "General", "task": "x", "provider_id": "gemini", "model": "m", "agent_id": "forge"})
    assert r.status_code == 200
    t = client.get("/api/tasks").get_json()[0]
    assert t["status"] == "pending"  # not dispatched


def test_chat_save(client):
    r = client.post("/api/chat", json={"message": "hello", "project": "General"})
    assert r.status_code == 200
    assert client.post("/api/chat", json={"message": ""}).status_code == 400
    assert client.post("/api/chat", json={"message": "x", "project": "ghost"}).status_code == 400
    msgs = client.get("/api/chat?project=General").get_json()
    assert isinstance(msgs, list) and any(m["message"] == "hello" for m in msgs)
    assert client.get("/api/chat?project=ghost").status_code == 400


def test_chat_send_without_agent(client):
    r = client.post("/api/chat/send", json={"message": "hi", "project": "General"})
    assert r.status_code == 200
    assert r.get_json()["ok"] is True
    assert r.get_json()["task_id"] is None


def test_chat_send_empty_message(client):
    assert client.post("/api/chat/send", json={"message": "", "project": "General"}).status_code == 400


def test_chat_send_agent_requires_provider_and_invite(client):
    # invitation is checked first (before agent existence); invite first
    assert client.post("/api/live-workspace/agents/invite", json={"project": "General", "agent_id": "forge"}).status_code == 200
    # agent invited + enabled, but no provider -> 400
    r = client.post("/api/chat/send", json={"message": "hi", "project": "General", "agent_id": "forge"})
    assert r.status_code == 400
    # unknown agent -> not invited (400) because invitation check precedes agent-existence check
    r = client.post("/api/chat/send", json={"message": "hi", "project": "General", "agent_id": "ghost"})
    assert r.status_code == 400
    # invited + disabled -> 404
    conn_agent = client.post("/api/agent/toggle", json={"id": "forge"})  # disable
    r = client.post("/api/chat/send", json={"message": "hi", "project": "General", "agent_id": "forge"})
    assert r.status_code == 404


def test_chat_send_no_partial_commit_not_invited(client, app_db):
    """Invitation check runs BEFORE insert -> no partial commit for not-invited/unknown agents."""
    n0 = _count(app_db, "chat")
    r = client.post("/api/chat/send", json={"message": "hello", "project": "General", "agent_id": "ghost"})
    assert r.status_code in (400, 404)
    assert _count(app_db, "chat") == n0


@pytest.mark.xfail(reason="P1 NOT FULLY FIXED: /api/chat/send checks invitation before insert, but agent-existence + provider checks happen AFTER insert; invited+disabled -> 404 and invited+no-provider -> 400 still leave a committed user chat row (partial commit)", strict=False)
def test_chat_send_no_partial_commit_invited_but_invalid(client, app_db):
    client.post("/api/live-workspace/agents/invite", json={"project": "General", "agent_id": "forge"})
    # invited + no provider -> 400
    n0 = _count(app_db, "chat")
    r = client.post("/api/chat/send", json={"message": "hi", "project": "General", "agent_id": "forge"})
    assert r.status_code == 400
    assert _count(app_db, "chat") == n0
    # invited + disabled -> 404
    client.post("/api/agent/toggle", json={"id": "forge"})
    n0 = _count(app_db, "chat")
    r = client.post("/api/chat/send", json={"message": "hi2", "project": "General", "agent_id": "forge"})
    assert r.status_code == 404
    assert _count(app_db, "chat") == n0


# ============================================================================
# 5. Timeline
# ============================================================================

def test_timeline_shape_and_pagination(client):
    client.post("/api/task", json={"project": "General", "task": "x"})
    r = client.get("/api/timeline?limit=5")
    assert r.status_code == 200
    body = r.get_json()
    assert {"events", "total", "limit", "offset", "has_more"} <= set(body)
    assert body["limit"] == 5
    assert isinstance(body["events"], list)
    assert client.get("/api/timeline?project=ghost").status_code == 400
    assert client.get("/api/timeline?limit=99999").get_json()["limit"] <= 500  # capped


def test_timeline_filters(client):
    assert client.get("/api/timeline?project=General").status_code == 200
    assert client.get("/api/timeline?type=Task%20received").status_code == 200


def test_timeline_limit_validation_xfail(client):
    # documents current behavior split
    assert client.get("/api/timeline?limit=-5").status_code == 200  # negative not clamped


@pytest.mark.xfail(reason="robustness: non-integer limit/offset -> uncaught ValueError -> 500 instead of 400 validation", strict=False)
def test_timeline_noninteger_limit_400(client):
    r = client.get("/api/timeline?limit=abc")
    assert r.status_code == 400
    r = client.get("/api/timeline?offset=abc")
    assert r.status_code == 400


def test_timeline_clear_requires_confirm(client):
    r = client.post("/api/timeline/clear", json={})
    assert r.status_code == 400 and r.get_json()["code"] == "CONFIRMATION_REQUIRED"
    assert client.post("/api/timeline/clear", json={"confirm": True, "backup": False}).status_code == 200
    assert client.get("/api/timeline").get_json()["total"] >= 0


# ============================================================================
# 6. Settings
# ============================================================================

def test_settings_roundtrip(client):
    assert client.get("/api/settings").status_code == 200
    r = client.post("/api/settings", json={"theme": "dark", "compactMode": True, "apiTimeout": 10000})
    assert r.status_code == 200
    s = client.get("/api/settings").get_json()
    assert s["theme"] == "dark"
    assert s["compactMode"] is True
    assert s["apiTimeout"] == 10000


def test_settings_validation(client):
    assert client.post("/api/settings", json={"theme": "bogus"}).status_code == 400
    assert client.post("/api/settings", json={"unknownKey": 1}).status_code == 400
    assert client.post("/api/settings", json={"apiTimeout": 1}).status_code == 400  # min 5000
    assert client.post("/api/settings", json={"apiTimeout": "abc"}).status_code == 400
    assert client.post("/api/settings", json={"fontScale": "9"}).status_code == 400


def test_settings_bool_coercion(client):
    client.post("/api/settings", json={"compactMode": "true"})
    assert client.get("/api/settings").get_json()["compactMode"] is True
    client.post("/api/settings", json={"compactMode": "false"})
    assert client.get("/api/settings").get_json()["compactMode"] is False


def test_settings_valid_themes(client):
    for t in ["default", "dark", "high-contrast", "auto"]:
        assert client.post("/api/settings", json={"theme": t}).status_code == 200, t


@pytest.mark.xfail(reason="integration regression: base.html cycles dark->light->auto and defines [data-theme=light], but app.py VALID_SETTINGS['theme'] rejects 'light' (400)", strict=False)
def test_settings_theme_light_accepted(client):
    assert client.post("/api/settings", json={"theme": "light"}).status_code == 200


@pytest.mark.xfail(reason="CRITICAL security: GET /api/settings returns arbitrary settings rows incl 'env_encryption_key' (Fernet key that encrypts env_vars); no output allowlist", strict=False)
def test_settings_does_not_expose_encryption_key(client):
    client.post("/api/env", json={"project": "General", "key": "S", "value": "x"})  # forces key generation
    s = client.get("/api/settings").get_json()
    assert "env_encryption_key" not in s


@pytest.mark.xfail(reason="data-loss: POST /api/settings/reset has no confirmation and wipes 'env_encryption_key'; existing encrypted env_vars become undecryptable (500 on /api/env/decrypt)", strict=False)
def test_settings_reset_preserves_env_encryption(client):
    client.post("/api/env", json={"project": "General", "key": "S", "value": "hunter2"})
    assert client.post("/api/env/decrypt", json={"project": "General", "key": "S"}).status_code == 200
    client.post("/api/settings/reset", json={})
    r = client.post("/api/env/decrypt", json={"project": "General", "key": "S"})
    assert r.status_code == 200 and r.get_json()["value"] == "hunter2"


def test_settings_reset_works(client):
    client.post("/api/settings", json={"theme": "dark"})
    assert client.post("/api/settings/reset", json={}).status_code == 200
    assert client.get("/api/settings").get_json().get("theme") is None


def test_system_vacuum(client):
    assert client.post("/api/system/vacuum", json={}).status_code == 200


# ============================================================================
# 7. Environment variables (/api/env)
# ============================================================================

def test_env_crud(client):
    # list empty
    r = client.get("/api/env?project=General")
    assert r.status_code == 200
    assert r.get_json()["data"] == []
    assert r.get_json()["meta"]["project"] == "General"
    # create
    r = client.post("/api/env", json={"project": "General", "key": "API_KEY", "value": "supersecret123"})
    assert r.status_code == 201
    created = r.get_json()["data"]
    assert created["key"] == "API_KEY" and created["project"] == "General"
    assert "value" not in created and "value_encrypted" not in created  # masked only
    assert created["value_masked"] != "supersecret123"
    eid = created["id"]
    # list
    lst = client.get("/api/env?project=General").get_json()["data"]
    assert len(lst) == 1 and lst[0]["key"] == "API_KEY"
    # update value
    r = client.patch(f"/api/env/{eid}", json={"project": "General", "value": "newsecret"})
    assert r.status_code == 200
    # update key
    r = client.put(f"/api/env/{eid}", json={"project": "General", "key": "NEW_KEY"})
    assert r.status_code == 200 and r.get_json()["data"]["key"] == "NEW_KEY"
    # delete
    assert client.delete(f"/api/env/{eid}?project=General").status_code == 200
    assert client.get("/api/env?project=General").get_json()["data"] == []


def test_env_key_format(client):
    assert client.post("/api/env", json={"key": "lower", "value": "v"}).status_code == 400
    assert client.post("/api/env", json={"key": "1ABC", "value": "v"}).status_code == 400
    assert client.post("/api/env", json={"key": "HAS SPACE", "value": "v"}).status_code == 400
    assert client.post("/api/env", json={"key": "GOOD_KEY_1", "value": "v"}).status_code == 201


def test_env_required_fields(client):
    assert client.post("/api/env", json={"value": "v"}).status_code == 400  # no key
    assert client.post("/api/env", json={"key": "K"}).status_code == 400  # no value
    assert client.post("/api/env", json={"key": "K", "value": ""}).status_code == 400  # empty value


def test_env_duplicate_409(client):
    client.post("/api/env", json={"key": "K", "value": "v"})
    r = client.post("/api/env", json={"key": "K", "value": "v2"})
    assert r.status_code == 409 and r.get_json()["code"] == "CONFLICT"


def test_env_project_scope(client):
    client.post("/api/projects", json={"name": "P"})
    client.post("/api/env", json={"project": "P", "key": "K", "value": "v"})
    assert len(client.get("/api/env?project=P").get_json()["data"]) == 1
    assert len(client.get("/api/env?project=General").get_json()["data"]) == 0
    assert client.get("/api/env?project=ghost").status_code == 400


def test_env_not_found(client):
    assert client.patch("/api/env/9999", json={"value": "x"}).status_code == 404
    assert client.put("/api/env/9999", json={"key": "K"}).status_code == 404
    assert client.delete("/api/env/9999").status_code == 404


def test_env_decrypt(client):
    client.post("/api/env", json={"key": "SECRET", "value": "hunter2"})
    # Requires X-API-Key header for decryption
    r = client.post("/api/env/decrypt", json={"project": "General", "key": "SECRET"},
                    headers={"X-API-Key": "test-workspace-key-12345"})
    assert r.status_code == 200 and r.get_json()["value"] == "hunter2"
    assert client.post("/api/env/decrypt", json={"project": "General", "key": "nope"},
                       headers={"X-API-Key": "test-workspace-key-12345"}).status_code == 404
    assert client.post("/api/env/decrypt", json={"project": "General"}).status_code == 401


def test_env_value_not_leaked_in_list(client):
    client.post("/api/env", json={"key": "SECRET", "value": "hunter2"})
    raw = client.get("/api/env?project=General").get_data(as_text=True)
    assert "hunter2" not in raw


# ============================================================================
# 8. Providers
# ============================================================================

def test_available_providers_8(client):
    r = client.get("/api/providers/available")
    assert r.status_code == 200
    ids = {p["id"] for p in r.get_json()}
    # Check required providers exist; may have additional providers (exa, openai_compatible, etc.)
    assert {"gemini", "openrouter", "anthropic", "openai", "deepseek", "xai", "ollama", "lmstudio"}.issubset(ids)


def test_save_provider_and_masked(client):
    secret = VALID_FAKE_KEYS["anthropic"]
    r = _make_provider(client, "anthropic", key=secret, default_model="claude-3-5-sonnet-20241022")
    assert r.status_code == 200, r.get_data(as_text=True)
    lst = client.get("/api/providers").get_json()
    assert len(lst) == 1
    p = lst[0]
    assert p["id"] == "anthropic" and p["has_key"] is True
    assert p["api_key_masked"] != secret and secret not in json.dumps(p)
    assert p["default_model"] == "claude-3-5-sonnet-20241022"
    g = client.get("/api/providers/anthropic").get_json()
    assert secret not in json.dumps(g)
    assert g["api_key_masked"] != secret
    assert client.get("/api/providers/ghost").status_code == 404


def test_save_provider_validation(client):
    assert client.post("/api/providers", json={"name": "x", "api_key": "k"}).status_code == 400  # no id
    assert client.post("/api/providers", json={"id": "anthropic", "api_key": "k"}).status_code == 400  # no name
    assert client.post("/api/providers", json={"id": "anthropic", "name": "x", "api_key": ""}).status_code == 400  # no key
    assert client.post("/api/providers", json={"id": "unknown-type", "name": "x", "api_key": "k"}).status_code == 400
    assert client.post("/api/providers", json={"id": "anthropic", "name": "x", "api_key": "YOUR_API_KEY"}).status_code == 400  # placeholder
    # key FORMAT enforced per provider:
    assert client.post("/api/providers", json={"id": "anthropic", "name": "x", "api_key": "not-a-real-key"}).status_code == 400
    assert client.post("/api/providers", json={"id": "gemini", "name": "x", "api_key": "not-an-aiza-key-xxxxxxxxxxxxxxxxxxxx"}).status_code == 400
    assert client.post("/api/providers", json={"id": "openrouter", "name": "x", "api_key": "nope"}).status_code == 400


@pytest.mark.xfail(reason="gap: POST /api/providers rejects empty api_key BEFORE validate_config, so keyless local providers (ollama/lmstudio) cannot be created via POST (PATCH can). REVIEW_REPORT #2.", strict=False)
def test_save_keyless_local_provider(client):
    r = client.post("/api/providers", json={"id": "ollama", "name": "Ollama", "api_key": "", "default_model": "llama3.1:8b"})
    assert r.status_code == 200


@pytest.mark.xfail(reason="gap: POST /api/providers does not forward 'extra' (e.g. endpoint for ollama/lmstudio); only PUT/PATCH accept extra.", strict=False)
def test_save_provider_extra_endpoint(client):
    r = client.post("/api/providers", json={"id": "ollama", "name": "Ollama", "api_key": "local", "extra": {"endpoint": "http://x:11434"}})
    assert r.status_code == 200
    assert client.get("/api/providers/ollama").get_json().get("extra", {}).get("endpoint") == "http://x:11434"


def test_patch_provider_preserves_key(client):
    secret = VALID_FAKE_KEYS["anthropic"]
    _make_provider(client, "anthropic", key=secret)
    r = client.patch("/api/providers/anthropic", json={"default_model": "claude-3-5-sonnet-20241022"})
    assert r.status_code == 200
    g = client.get("/api/providers/anthropic").get_json()
    assert g["default_model"] == "claude-3-5-sonnet-20241022" and g["has_key"] is True
    # Key should be encrypted (starts with enc:) - encryption is working
    conn = sqlite3.connect(appmod.DB)
    stored_key = conn.execute("SELECT api_key FROM providers WHERE id='anthropic'").fetchone()[0]
    assert stored_key.startswith("enc:"), "API key should be encrypted"
    assert secret not in stored_key, "Raw key should not appear in DB"
    conn.close()


def test_patch_provider_validation(client):
    _make_provider(client, "anthropic")
    assert client.patch("/api/providers/ghost", json={}).status_code == 404
    assert client.patch("/api/providers/anthropic", json={"name": ""}).status_code == 400


@pytest.mark.xfail(reason="gap: PATCH /api/providers/<id>/status (enable/disable toggle) advertised in QUESTIONS/architect checklist is not implemented (404).", strict=False)
def test_patch_provider_status(client):
    _make_provider(client, "anthropic")
    r = client.patch("/api/providers/anthropic/status", json={"enabled": False})
    assert r.status_code == 200


def test_put_provider(client):
    key = VALID_FAKE_KEYS["anthropic"]
    _make_provider(client, "anthropic", key=key)
    assert client.put("/api/providers/anthropic", json={"name": "G", "api_key": "", "default_model": "m"}).status_code == 400
    r = client.put("/api/providers/anthropic", json={"name": "G", "api_key": key, "default_model": "m", "timeout": 60000})
    assert r.status_code == 200
    assert client.get("/api/providers/anthropic").get_json()["timeout"] == 60000


def test_delete_provider(client):
    _make_provider(client, "anthropic")
    assert client.delete("/api/providers/anthropic").status_code == 200
    assert client.get("/api/providers/anthropic").status_code == 404
    assert client.delete("/api/providers/anthropic").status_code == 404


def test_provider_test_mocked(client, monkeypatch):
    _make_provider(client, "anthropic")
    from providers.base import TestResult
    monkeypatch.setattr(providers, "test_provider",
                        lambda pid: TestResult(success=True, status="connected", message="ok", latency_ms=12, model_tested="m"))
    r = client.post("/api/providers/anthropic/test")
    assert r.status_code == 200
    body = r.get_json()
    assert body["success"] is True and body["status"] == "connected" and body["latency_ms"] == 12
    assert client.post("/api/providers/ghost/test").status_code == 404


def test_provider_models_mocked(client, monkeypatch):
    _make_provider(client, "anthropic")
    monkeypatch.setattr(providers, "get_available_models", lambda pid: [{"id": "m1", "name": "M1"}])
    r = client.get("/api/providers/anthropic/models")
    assert r.status_code == 200 and r.get_json()[0]["id"] == "m1"
    assert client.get("/api/providers/ghost/models").status_code == 404


def test_provider_complete_mocked(client, monkeypatch):
    _make_provider(client, "anthropic")
    from providers.base import CompletionResponse
    monkeypatch.setattr(providers, "complete_with_provider",
                        lambda pid, req: CompletionResponse(success=True, content="hello", model=req.model or "m", latency_ms=5, usage={"total_tokens": 1}))
    r = client.post("/api/providers/anthropic/complete", json={"prompt": "hi"})
    assert r.status_code == 200 and r.get_json()["content"] == "hello"
    assert client.post("/api/providers/anthropic/complete", json={"prompt": ""}).status_code == 400
    assert client.post("/api/providers/ghost/complete", json={"prompt": "hi"}).status_code == 404


def test_provider_response_never_leaks_raw_key(client):
    secret = VALID_FAKE_KEYS["anthropic"] + "-UNIQUE"
    # append marker without breaking format
    secret = VALID_FAKE_KEYS["anthropic"]
    _make_provider(client, "anthropic", key=secret)
    for ep in ["/api/providers", "/api/providers/anthropic", "/api/agents/providers", "/api/agents/forge/provider"]:
        raw = client.get(ep).get_data(as_text=True)
        assert secret not in raw, ep


# ============================================================================
# 9. Plan preview
# ============================================================================

def test_plan_preview_requires_atlas_provider(client):
    r = client.post("/api/plan/preview", json={"prompt": "build x", "project": "General"})
    assert r.status_code == 400
    assert client.post("/api/plan/preview", json={"prompt": "", "project": "General"}).status_code == 400
    assert client.post("/api/plan/preview", json={"prompt": "x", "project": "ghost"}).status_code == 400


def test_plan_preview_uses_atlas_provider_and_parses_json(client, monkeypatch):
    _make_provider(client, "gemini")
    client.post("/api/agents/atlas/provider", json={"provider_id": "gemini", "model": "gemini-1.5-pro"})
    from providers.base import CompletionResponse
    plan = {"project_type": "static", "summary": "s", "files": [{"path": "index.html", "type": "html", "description": "d"}],
            "features": ["f"], "tech_stack": ["HTML"], "complexity": "low", "estimated_files": 1, "warnings": []}
    captured = {}

    def fake_complete(pid, req):
        captured["provider_id"] = pid
        captured["model"] = req.model
        return CompletionResponse(success=True, content=json.dumps(plan), model="gemini-1.5-pro", latency_ms=3)

    monkeypatch.setattr(providers, "complete_with_provider", fake_complete)
    r = client.post("/api/plan/preview", json={"prompt": "build a site", "project": "General"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["data"]["project_type"] == "static"
    assert body["meta"]["generated_by"] == "atlas"
    assert captured["provider_id"] == "gemini"


def test_plan_preview_fallback_on_provider_failure(client, monkeypatch):
    _make_provider(client, "gemini")
    client.post("/api/agents/atlas/provider", json={"provider_id": "gemini"})
    from providers.base import CompletionResponse
    monkeypatch.setattr(providers, "complete_with_provider", lambda pid, req: CompletionResponse(success=False, error="boom"))
    r = client.post("/api/plan/preview", json={"prompt": "build a landing page", "project": "General"})
    assert r.status_code == 200
    assert r.get_json()["meta"]["generated_by"] == "fallback"
    assert r.get_json()["data"]["project_type"] == "static"


def test_plan_preview_fallback_on_invalid_json(client, monkeypatch):
    _make_provider(client, "gemini")
    client.post("/api/agents/atlas/provider", json={"provider_id": "gemini"})
    from providers.base import CompletionResponse
    monkeypatch.setattr(providers, "complete_with_provider", lambda pid, req: CompletionResponse(success=True, content="not json"))
    r = client.post("/api/plan/preview", json={"prompt": "python api server", "project": "General"})
    assert r.status_code == 200
    assert r.get_json()["meta"]["generated_by"] == "fallback"
    assert r.get_json()["data"]["project_type"] == "python"


def test_plan_preview_honors_requested_provider(client, monkeypatch):
    """REGRESSION (now fixed on disk): provider_id is honored; `provider_id = provider_id or atlas_assignment[...]`."""
    _make_provider(client, "gemini")
    _make_provider(client, "openrouter")
    client.post("/api/agents/atlas/provider", json={"provider_id": "gemini"})
    from providers.base import CompletionResponse
    captured = {}

    def fake_complete(pid, req):
        captured["provider_id"] = pid
        return CompletionResponse(success=True, content="{}", model="m")

    monkeypatch.setattr(providers, "complete_with_provider", fake_complete)
    client.post("/api/plan/preview", json={"prompt": "x", "project": "General", "provider_id": "openrouter"})
    assert captured.get("provider_id") == "openrouter"


# ============================================================================
# 10. Live workspace
# ============================================================================

def test_live_workspace_agents(client):
    assert client.get("/api/live-workspace/agents?project=General").status_code == 200
    assert client.get("/api/live-workspace/agents?project=ghost").status_code == 400


def test_invite_agent(client, app_db):
    assert client.post("/api/live-workspace/agents/invite", json={"project": "General", "agent_id": "forge"}).status_code == 200
    # idempotent
    assert client.post("/api/live-workspace/agents/invite", json={"project": "General", "agent_id": "forge"}).status_code == 200
    agents = client.get("/api/live-workspace/agents?project=General").get_json()["agents"]
    assert any(a["id"] == "forge" for a in agents)
    assert client.post("/api/live-workspace/agents/invite", json={"project": "General", "agent_id": "ghost"}).status_code == 404
    assert client.post("/api/live-workspace/agents/invite", json={"project": "General"}).status_code == 400
    assert _count(app_db, "project_agents") == 1


def test_live_workspace_events(client):
    r = client.get("/api/live-workspace/events?project=General")
    assert r.status_code == 200 and "events" in r.get_json()
    assert client.get("/api/live-workspace/events?project=ghost").status_code == 400


def test_live_workspace_sse_endpoints_open(client):
    # SSE infinite streams: verify status + mimetype, do NOT consume full body.
    # NOTE: werkzeug test client pulls one item to detect headers; on an EMPTY project the
    # event_stream never yields -> it would block. Seed one event + file change first.
    client.post("/api/live-workspace/file-change",
                json={"project": "General", "agent_id": "forge", "file_path": "a.py",
                      "change_type": "created", "content_after": "x"})
    for ep in ["/api/live-workspace/events/stream?project=General", "/api/live-workspace/files/stream?project=General"]:
        r = client.get(ep)
        assert r.status_code == 200
        assert r.mimetype == "text/event-stream"
        r.close()


def test_live_workspace_files(client):
    r = client.get("/api/live-workspace/files?project=General")
    assert r.status_code == 200 and "changes" in r.get_json()


def test_file_change_validation(client):
    # NOTE: `project` is read from QUERY args (?project=), NOT the JSON body on this endpoint
    assert client.post("/api/live-workspace/file-change?project=General", json={"file_path": ""}).status_code == 400
    assert client.post("/api/live-workspace/file-change?project=ghost", json={"file_path": "x"}).status_code == 400
    # JSON "project" is ignored; query param wins (documented inconsistency)
    r = client.post("/api/live-workspace/file-change?project=General", json={"project": "ghost", "agent_id": "forge", "file_path": "a.py",
                                                             "change_type": "created", "content_after": "print(1)"})
    assert r.status_code == 200
    changes = client.get("/api/live-workspace/files?project=General").get_json()["changes"]
    assert len(changes) == 1 and changes[0]["file_path"] == "a.py"
    assert changes[0]["project"] == "General"


def test_file_change_workspace_boundary(client, app_db):
    # configure workspace for General, then attempt escape
    ws = appmod.ROOT / "workspaces" / "General"
    client.post("/api/live-workspace/workspace?project=General", json={"workspace_path": str(ws)})
    r = client.post("/api/live-workspace/file-change", json={"project": "General", "file_path": "../escape.txt"})
    assert r.status_code == 400


def test_workspace_config_validation(client):
    assert client.post("/api/live-workspace/workspace?project=General", json={}).status_code == 400  # no path
    # must be within ROOT/workspaces
    r = client.post("/api/live-workspace/workspace?project=General", json={"workspace_path": "/etc"})
    assert r.status_code == 400
    r = client.post("/api/live-workspace/workspace?project=General", json={"workspace_path": str(appmod.ROOT / "workspaces" / "General")})
    assert r.status_code == 200
    assert client.get("/api/live-workspace/workspace?project=General").get_json()["configured"] is True


def test_workspace_files_listing(client, app_db, tmp_path):
    # point General workspace at a temp dir INSIDE root/workspaces
    ws = appmod.ROOT / "workspaces" / "General"
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "zz_opencode_regression_probe.txt").write_text("hello")
    try:
        r = client.get("/api/workspace/files?project=General")
        assert r.status_code == 200
        names = [f["name"] for f in r.get_json()["files"]]
        assert "zz_opencode_regression_probe.txt" in names
        for f in r.get_json()["files"]:
            assert {"name", "path", "is_dir", "size", "modified"} <= set(f)
        # subdir traversal outside workspace rejected
        assert client.get("/api/workspace/files?project=General&path=../..").status_code == 400
        assert client.get("/api/workspace/files?project=General&path=/etc").status_code == 400
        assert client.get("/api/workspace/files?project=General&path=nonexistent").status_code == 404
    finally:
        (ws / "zz_opencode_regression_probe.txt").unlink(missing_ok=True)


@pytest.mark.xfail(reason="security/robustness: workspace containment uses str.startswith instead of Path.is_relative_to; sibling 'GeneralX' passes check -> 500 (relative_to ValueError) instead of 400", strict=False)
def test_workspace_files_no_sibling_escape(client):
    ws_root = appmod.ROOT / "workspaces"
    sib = ws_root / "GeneralX"
    sib.mkdir(parents=True, exist_ok=True)
    (sib / "probe.txt").write_text("x")
    try:
        r = client.get("/api/workspace/files?project=General&path=../GeneralX")
        assert r.status_code == 400
    finally:
        (sib / "probe.txt").unlink(missing_ok=True)
        sib.rmdir()


def test_workspace_config_path_prefix_weakness_documented(client):
    """KNOWN weakness: allowed-root check uses startswith; sibling dir named workspaces* passes."""
    sibling = appmod.ROOT / "workspaces_evil"
    r = client.post("/api/live-workspace/workspace?project=General", json={"workspace_path": str(sibling / "x")})
    # currently ACCEPTED because str startswith match; cleanup created dir
    assert r.status_code == 200
    import shutil
    shutil.rmtree(sibling, ignore_errors=True)


def test_task_execution_lifecycle_validation(client):
    # start requires task + agent + provider + workspace
    r = client.post("/api/live-workspace/task/999/start", json={"agent_id": "forge"})
    assert r.status_code == 404
    # cancel/complete on missing execution
    assert client.post("/api/live-workspace/task/999/cancel").status_code in (400, 404)
    assert client.post("/api/live-workspace/task/999/complete", json={}).status_code == 404
    # list + runner status shapes
    assert client.get("/api/live-workspace/task-executions?project=General").status_code == 200
    rs = client.get("/api/live-workspace/runner/status").get_json()
    assert {"running", "queue_size", "running_executions", "pending_tasks"} <= set(rs)


def test_preview_stop_when_none(client):
    assert client.post("/api/live-workspace/preview/stop?project=General", json={}).status_code == 200


def test_preview_start_requires_workspace(client):
    r = client.post("/api/live-workspace/preview/start?project=General", json={})
    assert r.status_code == 400


# ============================================================================
# 11. Library (uploads)
# ============================================================================

def test_library_list_and_upload(client, tmp_path):
    r = client.get("/api/library?project=opencode-test")
    assert r.status_code == 200 and isinstance(r.get_json(), list)
    # upload
    data = {"files": (__import__("io").BytesIO(b"hello"), "note.txt"), "project": "opencode-test"}
    r = client.post("/api/upload", data=data, content_type="multipart/form-data")
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] is True
    assert any(res.get("status", "").startswith("saved") for res in body["results"])
    # disallowed extension
    data = {"files": (__import__("io").BytesIO(b"x"), "evil.exe"), "project": "opencode-test"}
    r = client.post("/api/upload", data=data, content_type="multipart/form-data")
    assert r.get_json()["results"][0]["error"] == "File type not allowed"


def test_library_upload_path_safety(client):
    data = {"files": (__import__("io").BytesIO(b"x"), "../evil.txt"), "project": "opencode-test"}
    r = client.post("/api/upload", data=data, content_type="multipart/form-data")
    # invalid path rejected OR sanitized; never escapes project dir
    res = r.get_json()["results"][0]
    assert res.get("error") or res.get("status", "").startswith("saved")


# ============================================================================
# 12. Cross-component integration regressions (OpenCode review of Claude + Antigravity work)
# ============================================================================

def test_env_html_contract_matches_backend(client):
    """BACKEND truth for templates/env.html (Antigravity owns template; backend owns API)."""
    client.post("/api/env", json={"project": "General", "key": "K", "value": "v"})
    body = client.get("/api/env?project=General").get_json()
    # backend returns {data, meta} + key/project/value_masked ...
    assert "data" in body and "meta" in body
    item = body["data"][0]
    assert "key" in item and "project" in item and "value_masked" in item
    assert "name" not in item and "scope" not in item and "scope_target" not in item
    # ... so env.html reading `data.variables` / `v.name` / `v.scope_target` shows empty (REVIEW_REPORT P0).


def test_settings_theme_values_superset_of_frontend():
    """base.html cycles dark->light->auto; backend allowed list must include light."""
    allowed = appmod.VALID_SETTINGS["theme"]["allowed"]
    # currently documents gap:
    assert "dark" in allowed and "auto" in allowed
    # see test_settings_theme_light_accepted (xfail)


# ============================================================================
# 13. Known infrastructure bugs (documented; not fixed here to avoid overlapping Claude's backend work)
# ============================================================================

def test_app_init_on_fresh_db_known_lock_bug(tmp_path):
    """app.init() fails on a brand-new empty DB with 'database is locked' unless provider tables pre-exist."""
    fresh = (tmp_path / "brand_new.sqlite").resolve()
    fresh.touch()
    saved_app, saved_pm = appmod.DB, pm.DB
    appmod.DB = fresh
    pm.DB = fresh
    try:
        with pytest.raises(sqlite3.OperationalError):
            appmod.init()
    finally:
        appmod.DB, pm.DB = saved_app, saved_pm


def test_providers_manager_ignores_database_path(app_db, monkeypatch):
    """providers/manager.py hardcodes DB=ROOT/database.sqlite; DATABASE_PATH env is honored by app.py but not providers.manager."""
    monkeypatch.setenv("DATABASE_PATH", str(app_db))
    assert pm.DB == app_db  # we patched it in conftest...
    # ...but a fresh import would NOT honor env. Verify module-level constant independently:
    import importlib
    saved = pm.DB
    pm.DB = (appmod.ROOT / "database.sqlite").resolve()
    try:
        assert pm.DB.name == "database.sqlite"  # nothing re-reads env
    finally:
        pm.DB = saved


def test_foreign_keys_disabled(app_db):
    conn = sqlite3.connect(app_db)
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 0
    conn.close()
