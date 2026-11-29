"""Isolated tests for CLI agent adapters, safety boundaries, and conversational project chat."""
import json
import subprocess
import sys
import time


def _create_project(client, name: str, description: str = "CLI test project"):
    res = client.post("/api/projects", json={"name": name, "description": description})
    assert res.status_code in (200, 201), res.get_json()


def test_cli_safe_env_strips_host_secrets(monkeypatch):
    import core.cli_agents as ca

    monkeypatch.setenv("SECRET_KEY", "host_super_secret")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-value-123")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSecretHostKey")
    monkeypatch.setenv("DATABASE_PATH", "/tmp/prod.sqlite")
    monkeypatch.setenv("MY_CUSTOM_TOKEN", "tok_secret")

    safe = ca._build_cli_safe_env()
    for forbidden in ("SECRET_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "DATABASE_PATH", "MY_CUSTOM_TOKEN"):
        assert forbidden not in safe
    assert "HOME" in safe
    assert "PATH" in safe
    assert "TMPDIR" in safe


def test_cli_command_syntax_verified_per_adapter(monkeypatch):
    import core.cli_agents as ca

    monkeypatch.setattr(ca, "_find_binary", lambda n: f"/bin/{n}")

    claude_cmd = ca._build_cli_command("claude", "Create calc", cli_session_id="ses_c1")
    assert claude_cmd[:3] == ["/bin/claude", "-p", "--output-format"]
    assert "stream-json" in claude_cmd
    assert "--verbose" in claude_cmd
    assert "--resume" in claude_cmd and "ses_c1" in claude_cmd
    assert claude_cmd[-1] == "Create calc"

    agy_cmd = ca._build_cli_command("agy", "Hi", cli_session_id="conv_a1")
    assert agy_cmd[0] == "/bin/agy"
    assert "--output-format=stream-json" in agy_cmd
    assert "--conversation=conv_a1" in agy_cmd
    assert "--print=Hi" in agy_cmd

    oc_cmd = ca._build_cli_command("opencode", "Hello", cli_session_id="ses_o1")
    assert oc_cmd[:4] == ["/bin/opencode", "run", "--standalone", "--format"]
    assert "--session" in oc_cmd and "ses_o1" in oc_cmd

    gem_cmd = ca._build_cli_command("gemini", "Build")
    assert gem_cmd[:2] == ["/bin/node", "/bin/gemini"]
    assert "--skip-trust" in gem_cmd

    qw_cmd = ca._build_cli_command("qwen", "Test")
    assert qw_cmd[:2] == ["/bin/node", "/bin/qwen"]
    assert "-o" in qw_cmd and "stream-json" in qw_cmd


def test_stream_parsers_hide_thinking_and_redact_secrets():
    import core.cli_agents as ca

    fake_sk = "sk-" + ("z" * 48)

    # Claude parser: skips thinking, extracts text & concise tool summary, redacts secrets
    cp = ca._AdapterStreamParser("claude")
    cp.feed_line(json.dumps({"type": "system", "subtype": "init", "session_id": "ses-claude-99"}))
    cp.feed_line(
        json.dumps(
            {
                "type": "assistant",
                "message": {
                    "id": "m1",
                    "content": [
                        {"type": "thinking", "thinking": "SECRET_INTERNAL_REASONING_NEVER_SHOW"},
                        {"type": "tool_use", "id": "t1", "name": "Write", "input": {"file_path": "calculator.html"}},
                        {"type": "text", "text": f"Created calculator.html without {fake_sk}"},
                    ],
                },
            }
        )
    )
    cp.feed_line(json.dumps({"type": "result", "subtype": "success", "result": f"Created calculator.html cleanly ({fake_sk})"}))
    assert cp.session_id == "ses-claude-99"
    assert "SECRET_INTERNAL_REASONING_NEVER_SHOW" not in cp.current_text()
    assert fake_sk not in cp.current_text()
    assert "Created calculator.html cleanly" in cp.current_text()
    assert len(cp.tool_events) == 1
    assert "Write: calculator.html" in cp.tool_events[0]["summary"]

    # Antigravity parser
    ap = ca._AdapterStreamParser("agy")
    ap.feed_line(json.dumps({"event": "init", "conversation_id": "conv-agy-77"}))
    ap.feed_line(json.dumps({"event": "step_update", "step_update": {"step_index": 1, "step_type": "agent_response", "text_delta": "Hello "}}))
    ap.feed_line(json.dumps({"event": "result", "result": {"conversation_id": "conv-agy-77", "status": "SUCCESS", "response": "Hello from Agy!"}}))
    assert ap.session_id == "conv-agy-77"
    assert ap.current_text() == "Hello from Agy!"

    # OpenCode parser
    op = ca._AdapterStreamParser("opencode")
    op.feed_line(json.dumps({"type": "text", "sessionID": "ses_oc_55", "part": {"id": "p1", "text": "OpenCode reply"}}))
    assert op.session_id == "ses_oc_55"
    assert op.current_text() == "OpenCode reply"


def test_cli_agents_status_unavailable_reject_and_ui_render(client, tmp_path, monkeypatch):
    import app as appmod
    import core.cli_agents as ca

    monkeypatch.setattr(appmod, "ROOT", tmp_path)
    _create_project(client, "MobWorkspace")

    fake_statuses = [
        {"key": "claude", "name": "Claude Code", "short_name": "Claude", "available": True, "status": "ready", "status_label": "Ready", "status_detail": "OAuth ok", "version": "2.1.332", "supports_streaming": True, "supports_native_session": True, "session_mode": "Native session (--resume)"},
        {"key": "codex", "name": "Codex CLI", "short_name": "Codex", "available": False, "status": "unavailable", "status_label": "Unavailable", "status_detail": "Missing optional dependency @openai/codex-linux-arm64", "version": "", "supports_streaming": False, "supports_native_session": False, "session_mode": "Unavailable on platform"},
    ]
    monkeypatch.setattr(ca, "get_all_cli_agents_status", lambda force_refresh=False: fake_statuses)

    st_res = client.get("/api/cli-agents/status")
    assert st_res.status_code == 200
    assert len(st_res.get_json()["agents"]) == 2

    # Attempting to chat with unavailable Codex returns honest 400 error
    bad_send = client.post(
        "/api/workspace/cli-chat/send",
        json={"project": "MobWorkspace", "agent": "codex", "message": "Hello"},
    )
    assert bad_send.status_code == 400
    assert bad_send.get_json()["code"] == "AGENT_UNAVAILABLE"

    # Page renders mobile bottom nav + ChatGPT-style composer + separated terminal
    page = client.get("/live-workspace/MobWorkspace")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "wsMobileBottomNav" in html
    assert "cliAgentSelect" in html
    assert "cliChatInput" in html
    assert "clearTerminalOutput" in html


def test_cli_chat_e2e_stream_file_diff_session_and_isolation(client, tmp_path, monkeypatch):
    import app as appmod
    import core.cli_agents as ca

    monkeypatch.setattr(appmod, "ROOT", tmp_path)
    _create_project(client, "CalcProj")
    _create_project(client, "OtherProj")

    fake_statuses = [
        {"key": "claude", "name": "Claude Code", "short_name": "Claude", "available": True, "status": "ready", "status_label": "Ready", "status_detail": "OAuth ok", "version": "2.1.332", "supports_streaming": True, "supports_native_session": True, "session_mode": "Native session (--resume)"},
    ]
    monkeypatch.setattr(ca, "get_all_cli_agents_status", lambda force_refresh=False: fake_statuses)

    observed_cmds = []

    def fake_build_cmd(agent_key, prompt, cli_session_id=""):
        observed_cmds.append((agent_key, prompt, cli_session_id))
        script = (
            "import json, pathlib, time;"
            "print(json.dumps({'type':'system','subtype':'init','session_id':'ses-real-calc-1'}), flush=True);"
            "print(json.dumps({'type':'assistant','message':{'id':'m1','content':[{'type':'thinking','thinking':'hidden thought'},{'type':'tool_use','id':'tu1','name':'Write','input':{'file_path':'calculator.html'}},{'type':'text','text':'Building calculator.html...'}]}}), flush=True);"
            "pathlib.Path('calculator.html').write_text('<h1>Calculator</h1>', encoding='utf-8');"
            "time.sleep(0.05);"
            "print(json.dumps({'type':'result','subtype':'success','result':'Created calculator.html in workspace.'}), flush=True)"
        )
        return [sys.executable, "-c", script]

    monkeypatch.setattr(ca, "_build_cli_command", fake_build_cmd)

    # Turn 1: send message
    send_res = client.post(
        "/api/workspace/cli-chat/send",
        json={"project": "CalcProj", "agent": "claude", "message": "Create a calculator in this project."},
    )
    assert send_res.status_code == 202
    payload = send_res.get_json()
    conv_id = payload["conversation_id"]
    run_id = payload["run_id"]

    # Wait for run completion
    run_data = None
    for _ in range(40):
        rr = client.get(f"/api/workspace/cli-chat/run/{run_id}?project=CalcProj")
        assert rr.status_code == 200
        run_data = rr.get_json()["run"]
        if run_data["status"] != "running":
            break
        time.sleep(0.05)

    assert run_data is not None
    assert run_data["status"] == "completed"
    assert run_data["cli_session_id"] == "ses-real-calc-1"
    assert "Created calculator.html in workspace." in run_data["streamed_text"]
    assert "hidden thought" not in run_data["streamed_text"]

    # Verify disk file & file_changes attribution recorded
    assert (tmp_path / "workspaces" / "CalcProj" / "calculator.html").exists()
    fc_res = client.get("/api/live-workspace/files?project=CalcProj").get_json()
    assert any(fc["file_path"] == "calculator.html" and fc["agent_id"] == "claude" for fc in fc_res["changes"])

    # Verify SSE endpoint streams completed result cleanly
    sse_res = client.get(f"/api/workspace/cli-chat/stream?project=CalcProj&run_id={run_id}")
    assert sse_res.status_code == 200
    sse_body = sse_res.get_data(as_text=True)
    assert ": connected" in sse_body
    assert "Created calculator.html in workspace." in sse_body

    # Turn 2: follow-up resumes saved cli_session_id
    send2 = client.post(
        "/api/workspace/cli-chat/send",
        json={"project": "CalcProj", "agent": "claude", "conversation_id": conv_id, "message": "Add scientific mode"},
    )
    assert send2.status_code == 202
    run2_id = send2.get_json()["run_id"]
    for _ in range(30):
        rr2 = client.get(f"/api/workspace/cli-chat/run/{run2_id}?project=CalcProj").get_json()["run"]
        if rr2["status"] != "running":
            break
        time.sleep(0.05)
    assert observed_cmds[1][2] == "ses-real-calc-1"

    # Cross-project isolation
    other_chat = client.get("/api/workspace/cli-chat?project=OtherProj&agent=claude").get_json()
    assert other_chat["conversations"] == []
    assert other_chat["messages"] == []

    # Clear conversation requires confirm=true
    no_conf = client.delete(f"/api/workspace/cli-chat/conversations/{conv_id}?project=CalcProj")
    assert no_conf.status_code == 400
    assert no_conf.get_json()["code"] == "CONFIRMATION_REQUIRED"

    with_conf = client.delete(f"/api/workspace/cli-chat/conversations/{conv_id}?project=CalcProj&confirm=true")
    assert with_conf.status_code == 200
    after_clear = client.get("/api/workspace/cli-chat?project=CalcProj&agent=claude").get_json()
    assert after_clear["conversations"] == []


def test_cli_chat_stop_running_process(client, tmp_path, monkeypatch):
    import app as appmod
    import core.cli_agents as ca

    monkeypatch.setattr(appmod, "ROOT", tmp_path)
    _create_project(client, "StopProj")
    monkeypatch.setattr(
        ca,
        "get_all_cli_agents_status",
        lambda force_refresh=False: [{"key": "claude", "name": "Claude Code", "short_name": "Claude", "available": True, "status": "ready", "status_label": "Ready", "status_detail": "OAuth ok", "version": "2.1.332", "supports_streaming": True, "supports_native_session": True, "session_mode": "Native session (--resume)"}],
    )
    monkeypatch.setattr(ca, "_build_cli_command", lambda *a, **kw: [sys.executable, "-c", "import time; time.sleep(20)"])

    res = client.post(
        "/api/workspace/cli-chat/send",
        json={"project": "StopProj", "agent": "claude", "message": "Long task"},
    )
    assert res.status_code == 202
    run_id = res.get_json()["run_id"]
    time.sleep(0.15)

    stop_res = client.post(f"/api/workspace/cli-chat/run/{run_id}/stop?project=StopProj")
    assert stop_res.status_code == 200
    assert stop_res.get_json()["status"] == "stopped"
