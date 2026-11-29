"""Tests for the project-centric workspace API, isolation, and UI routes."""
from types import SimpleNamespace
import time


def _create_project(client, name: str, description: str = "Test project"):
    res = client.post("/api/projects", json={"name": name, "description": description})
    assert res.status_code in (200, 201), res.get_json()
    return res


def test_live_workspace_page_renders(client, tmp_path, monkeypatch):
    import app as appmod

    monkeypatch.setattr(appmod, "ROOT", tmp_path)
    _create_project(client, "AlphaApp", "Demo workspace app")

    res = client.get("/live-workspace/AlphaApp")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "AlphaApp" in html
    assert "AI Chat" in html
    assert "Terminal" in html
    assert "Files" in html


def test_workspace_overview_and_invalid_project(client, tmp_path, monkeypatch):
    import app as appmod

    monkeypatch.setattr(appmod, "ROOT", tmp_path)
    _create_project(client, "OverviewProj", "Unified overview")

    bad = client.get("/api/workspace/overview?project=../escape")
    assert bad.status_code == 400

    res = client.get("/api/workspace/overview?project=OverviewProj")
    assert res.status_code == 200
    data = res.get_json()
    assert data["project"]["name"] == "OverviewProj"
    assert data["project"]["status"] == "active"
    assert str(tmp_path / "workspaces" / "OverviewProj") in data["workspace"]["workspace_path"]
    assert data["tasks"]["counts"]["total"] == 0
    assert data["file_count"] == 0


def test_workspace_file_crud_attribution_and_security(client, tmp_path, monkeypatch):
    import app as appmod

    monkeypatch.setattr(appmod, "ROOT", tmp_path)
    _create_project(client, "FileProj")

    # Mkdir
    mk = client.post("/api/workspace/mkdir", json={"project": "FileProj", "path": "src/components"})
    assert mk.status_code == 200
    assert (tmp_path / "workspaces" / "FileProj" / "src" / "components").is_dir()

    # Write real workspace file as agent
    wr = client.post(
        "/api/workspace/file",
        json={
            "project": "FileProj",
            "path": "src/components/hello.py",
            "content": "print('hello workspace')\n",
            "actor": "nova",
        },
    )
    assert wr.status_code == 200
    assert wr.get_json()["change_type"] == "created"
    disk_file = tmp_path / "workspaces" / "FileProj" / "src" / "components" / "hello.py"
    assert disk_file.read_text(encoding="utf-8") == "print('hello workspace')\n"

    # Read back + attribution
    rd = client.get("/api/workspace/file?project=FileProj&path=src/components/hello.py")
    assert rd.status_code == 200
    rd_data = rd.get_json()
    assert rd_data["content"] == "print('hello workspace')\n"
    assert rd_data["last_changed_by"]["agent_id"] == "nova"

    # Path traversal rejected
    trav = client.get("/api/workspace/file?project=FileProj&path=../../etc/passwd")
    assert trav.status_code == 400
    trav_w = client.post(
        "/api/workspace/file",
        json={"project": "FileProj", "path": "../outside.txt", "content": "x"},
    )
    assert trav_w.status_code == 400

    # Protected .env write blocked; .env read masked
    env_write = client.post(
        "/api/workspace/file",
        json={"project": "FileProj", "path": ".env", "content": "API_KEY=secret123"},
    )
    assert env_write.status_code == 403

    env_path = tmp_path / "workspaces" / "FileProj" / ".env"
    env_path.write_text("OPENAI_API_KEY=sk-test-secret-1234567890abcd\n", encoding="utf-8")
    env_read = client.get("/api/workspace/file?project=FileProj&path=.env")
    assert env_read.status_code == 200
    env_json = env_read.get_json()
    assert env_json["is_protected_env"] is True
    assert "sk-test-secret" not in env_json["content"]

    # Delete real file
    dl = client.delete("/api/workspace/file?project=FileProj&path=src/components/hello.py")
    assert dl.status_code == 200
    assert not disk_file.exists()


def test_workspace_terminal_sandbox_isolation_and_stop(client, tmp_path, monkeypatch):
    import app as appmod

    monkeypatch.setattr(appmod, "ROOT", tmp_path)
    monkeypatch.setenv("TEST_SUPER_API_KEY", "should_never_leak_into_workspace_shell")
    _create_project(client, "TermProjA")
    _create_project(client, "TermProjB")

    # Blocked dangerous commands
    blocked = client.post(
        "/api/workspace/terminal/run",
        json={"project": "TermProjA", "command": "rm -rf /"},
    )
    assert blocked.status_code == 400

    blocked_sudo = client.post(
        "/api/workspace/terminal/run",
        json={"project": "TermProjA", "command": "sudo ls"},
    )
    assert blocked_sudo.status_code == 400

    # Safe command inside TermProjA checks cwd, env secret stripping, and token redaction
    fake_sk = "sk-" + ("a" * 48)
    run = client.post(
        "/api/workspace/terminal/run",
        json={
            "project": "TermProjA",
            "actor": "user",
            "command": f"pwd && echo ENV=$TEST_SUPER_API_KEY && echo tok={fake_sk}",
        },
    )
    assert run.status_code == 202
    cmd_id = run.get_json()["command"]["id"]

    cmd_state = None
    for _ in range(30):
        out = client.get(f"/api/workspace/terminal/output?project=TermProjA&id={cmd_id}")
        assert out.status_code == 200
        cmd_state = out.get_json()["command"]
        if cmd_state["status"] != "running":
            break
        time.sleep(0.1)

    assert cmd_state is not None
    assert cmd_state["status"] == "completed"
    assert cmd_state["exit_code"] == 0
    assert "workspaces/TermProjA" in cmd_state["output"]
    assert "should_never_leak_into_workspace_shell" not in cmd_state["output"]
    assert fake_sk not in cmd_state["output"]
    assert "sk-****" in cmd_state["output"]

    # Cross-project isolation
    hist_a = client.get("/api/workspace/terminal?project=TermProjA").get_json()["commands"]
    hist_b = client.get("/api/workspace/terminal?project=TermProjB").get_json()["commands"]
    assert len(hist_a) == 1
    assert len(hist_b) == 0

    # Stop long-running command cleanly
    long_run = client.post(
        "/api/workspace/terminal/run",
        json={"project": "TermProjA", "command": "sleep 15", "timeout_sec": 30},
    )
    assert long_run.status_code == 202
    long_id = long_run.get_json()["command"]["id"]

    stop_res = client.post(f"/api/workspace/terminal/{long_id}/stop?project=TermProjA")
    assert stop_res.status_code == 200
    assert stop_res.get_json()["status"] == "stopped"


def test_workspace_chat_project_context_isolation_and_chat_send_task(client, tmp_path, monkeypatch):
    import app as appmod
    import providers

    monkeypatch.setattr(appmod, "ROOT", tmp_path)
    _create_project(client, "ChatProj1", "First workspace")
    _create_project(client, "ChatProj2", "Second workspace")

    # Seed distinct workspace file & task in ChatProj1
    client.post(
        "/api/workspace/file",
        json={"project": "ChatProj1", "path": "server.py", "content": "PORT = 5000\n"},
    )

    captured_prompts = []

    def fake_get_agent_provider(agent_id):
        return {"provider_id": "mock-prov", "model": "mock-model"}

    def fake_complete(provider_id, req):
        captured_prompts.append((req.system_prompt, req.prompt))
        return SimpleNamespace(
            success=True,
            content="Reviewed server.py in ChatProj1.",
            error=None,
        )

    monkeypatch.setattr(providers, "get_agent_provider", fake_get_agent_provider)
    monkeypatch.setattr(providers, "complete_with_provider", fake_complete)

    # First ensure an enabled agent exists
    agents = client.get("/api/agents").get_json()
    target_agent = next(a for a in agents if a["enabled"])

    res = client.post(
        "/api/workspace/chat",
        json={
            "project": "ChatProj1",
            "message": "Inspect server.py and create a health check",
            "agent_id": target_agent["id"],
            "create_task": True,
        },
    )
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["ok"] is True
    assert payload["project"] == "ChatProj1"
    assert payload["task_id"] is not None
    assert payload["agent_reply"] == "Reviewed server.py in ChatProj1."

    # Verify prompt had ChatProj1 file context
    assert len(captured_prompts) == 1
    sys_prompt, user_prompt = captured_prompts[0]
    assert "ChatProj1" in sys_prompt
    assert "server.py" in user_prompt

    # Verify ChatProj2 does not see ChatProj1 chat messages
    chat2 = client.get("/api/chat?project=ChatProj2").get_json()
    assert all("ChatProj1" not in m["message"] for m in chat2)

    # Regression check for /api/chat/send with agent_id invited + mocked provider assignment (tests cur.lastrowid)
    inv_res = client.post(
        "/api/live-workspace/agents/invite",
        json={"project": "ChatProj2", "agent_id": target_agent["id"]},
    )
    assert inv_res.status_code == 200

    send_res = client.post(
        "/api/chat/send",
        json={
            "project": "ChatProj2",
            "sender": "Owner",
            "agent_id": target_agent["id"],
            "message": "Build ChatProj2 API",
        },
    )
    assert send_res.status_code == 200
    assert send_res.get_json()["task_id"] is not None


def test_workspace_settings_and_git_lifecycle(client, tmp_path, monkeypatch):
    import app as appmod

    monkeypatch.setattr(appmod, "ROOT", tmp_path)
    _create_project(client, "SettingsProj")

    bad_port = client.post(
        "/api/workspace/settings",
        json={"project": "SettingsProj", "preferred_port": 80},
    )
    assert bad_port.status_code == 400

    save_res = client.post(
        "/api/workspace/settings",
        json={
            "project": "SettingsProj",
            "description": "Updated proj desc",
            "project_type": "python",
            "install_command": "pip install -r requirements.txt",
            "run_command": "python3 app.py",
            "build_command": "echo built",
            "test_command": "pytest -q",
            "preview_command": "python3 -m http.server 8123",
            "preferred_port": 8123,
            "default_provider": "openai",
            "default_model": "gpt-4o-mini",
        },
    )
    assert save_res.status_code == 200

    get_res = client.get("/api/workspace/settings?project=SettingsProj")
    assert get_res.status_code == 200
    body = get_res.get_json()
    assert body["project"]["description"] == "Updated proj desc"
    assert body["workspace"]["project_type"] == "python"
    assert body["settings"]["install_command"] == "pip install -r requirements.txt"
    assert body["settings"]["test_command"] == "pytest -q"
    assert body["settings"]["preferred_port"] == 8123

    # Git uninitialized -> init -> initialized
    git_before = client.get("/api/workspace/git?project=SettingsProj").get_json()
    assert git_before["initialized"] is False

    git_init = client.post("/api/workspace/git/init", json={"project": "SettingsProj"})
    assert git_init.status_code == 200

    git_after = client.get("/api/workspace/git?project=SettingsProj").get_json()
    assert git_after["initialized"] is True
