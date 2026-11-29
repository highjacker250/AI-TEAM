"""
Real CLI Agent Execution Adapters & Project-Scoped Conversation Streaming.

Supports installed CLI agents safely inside workspaces/<project>:
- claude (Claude Code)
- agy (Antigravity CLI)
- opencode (OpenCode CLI)
- gemini (Gemini CLI via Termux node)
- qwen (Qwen Code CLI via Termux node)
- codex (Codex CLI via Termux node - probed honestly for platform readiness)

Never fakes availability, never exposes host API keys/env secrets to agents,
never leaks hidden reasoning/thinking blocks, and cleans/redacts outputs.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid

import hmac
from flask import Blueprint, Response, jsonify, request

cli_agents_bp = Blueprint("cli_agents", __name__)


# Expose module-level functions that tests may access directly via `import core.cli_agents as ca`
# These are the module's own functions, not Blueprint routes
__all__ = [
    # Core module functions accessible when importing core.cli_agents as ca
    'init_cli_agent_tables',
    'get_all_cli_agents_status',
    '_find_binary',
    '_build_cli_safe_env',
    '_AdapterStreamParser',
    '_run_cli_agent_worker',
    '_snapshot_workspace',
    '_build_project_prompt',
    '_build_cli_command',
    '_summarize_tool_action',
    '_run_probe',
    '_probe_claude',
    '_probe_agy',
    '_probe_opencode',
    '_probe_codex',
    '_probe_gemini',
    '_probe_qwen',
    '_clean_text',
    '_ensure_tables',
    'cli_agents_bp',  # Blueprint for route registration
]

_RUN_LOCK = threading.Lock()
_ACTIVE_PROCS: dict[int, subprocess.Popen] = {}
_STREAM_QUEUES: dict[int, list[queue.Queue]] = {}
_PROBE_CACHE: dict[str, object] = {"ts": 0.0, "agents": None}
_PROBE_TTL_SECONDS = 45.0

_TERMUX_BIN = "/data/data/com.termux/files/usr/bin"
_TERMUX_PREFIX = "/data/data/com.termux/files/usr"
_TERMUX_TMP = "/data/data/com.termux/files/usr/tmp"

_SKIP_SNAP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}


def _appmod():
    import app as appmod
    return appmod


def _run_probe(cmd: list[str], safe_env: dict[str, str], timeout: int = 12) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, env=safe_env, timeout=timeout)


def _pwmod():
    """Import project_workspace module directly to avoid Blueprint shadowing.

    When importing 'from core import project_workspace', we get the Blueprint object
    from core/__init__.py (line 15: from .project_workspace import project_workspace).
    We need the module, so we import it directly via importlib.
    """
    import sys
    import importlib
    # Import the module directly, bypassing the Blueprint from core/__init__.py
    if "core.project_workspace" not in sys.modules:
        importlib.import_module("core.project_workspace")
    # Get the module from sys.modules
    return sys.modules["core.project_workspace"]


# ============================================================
# Database Schema
# ============================================================

def init_cli_agent_tables(conn=None):
    """Initialize SQLite tables for project-scoped CLI conversations & runs."""
    appmod = _appmod()
    should_close = False
    if conn is None:
        conn = appmod.db()
        should_close = True
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS cli_conversations(
                id TEXT PRIMARY KEY,
                project TEXT NOT NULL,
                agent_key TEXT NOT NULL,
                title TEXT DEFAULT 'New Conversation',
                cli_session_id TEXT DEFAULT '',
                created TEXT,
                updated TEXT
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS cli_messages(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                project TEXT NOT NULL,
                agent_key TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                status TEXT DEFAULT 'completed',
                tool_summary TEXT DEFAULT '[]',
                exit_code INTEGER,
                error TEXT DEFAULT '',
                created TEXT
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS cli_runs(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                project TEXT NOT NULL,
                agent_key TEXT NOT NULL,
                assistant_msg_id INTEGER,
                status TEXT NOT NULL DEFAULT 'running',
                cli_session_id TEXT DEFAULT '',
                streamed_text TEXT DEFAULT '',
                tool_events TEXT DEFAULT '[]',
                error TEXT DEFAULT '',
                exit_code INTEGER,
                pid INTEGER,
                started TEXT,
                completed TEXT
            )"""
        )
    finally:
        if should_close:
            conn.close()


def _ensure_tables():
    init_cli_agent_tables()


# ============================================================
# Safe Environment & Binary Resolution (Never Leaks Host Secrets)
# ============================================================

def _find_binary(name: str) -> str | None:
    candidate = Path(_TERMUX_BIN) / name
    if candidate.exists() and os.access(candidate, os.X_OK):
        return str(candidate)
    found = shutil.which(name)
    return found


def _build_cli_safe_env() -> dict[str, str]:
    """Return a tightly curated non-secret environment for Termux CLI execution.

    Deliberately excludes SECRET_KEY, DATABASE_PATH, API_KEYs, TOKENs,
    PASSWORDs, and arbitrary host environment variables.
    """
    home = os.environ.get("HOME", "/data/data/com.termux/files/home")
    default_path = f"{home}/.gemini/antigravity-cli/bin:{_TERMUX_BIN}:{home}/.local/bin:/usr/bin:/bin"
    env: dict[str, str] = {
        "PATH": default_path,
        "HOME": home,
        "USER": os.environ.get("USER", "u0_a324"),
        "TERM": "xterm-256color",
        "LANG": "en_US.UTF-8",
        "TMPDIR": os.environ.get("TMPDIR") if Path(os.environ.get("TMPDIR", "")).exists() else _TERMUX_TMP,
        "PREFIX": _TERMUX_PREFIX,
        "TERMUX_VERSION": os.environ.get("TERMUX_VERSION", "0.118"),
        "ANDROID_DATA": os.environ.get("ANDROID_DATA", "/data"),
        "ANDROID_ROOT": os.environ.get("ANDROID_ROOT", "/system"),
    }
    for non_secret_opt in ("SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "TZ"):
        val = os.environ.get(non_secret_opt)
        if val:
            env[non_secret_opt] = val
    Path(env["TMPDIR"]).mkdir(parents=True, exist_ok=True)
    return env


def _clean_text(text: str) -> str:
    appmod = _appmod()
    # Strip ANSI escape sequences and redact any accidental secret patterns
    no_ansi = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text or "")
    return appmod.redact_secrets(no_ansi)


# ============================================================
# Verified CLI Adapter Specifications & Live Probes
# ============================================================

def _probe_claude(safe_env: dict[str, str]) -> dict:
    bin_path = _find_binary("claude")
    info = {
        "key": "claude",
        "name": "Claude Code",
        "short_name": "Claude",
        "binary": bin_path or "",
        "installed": bool(bin_path),
        "available": False,
        "status": "not_installed",
        "status_label": "Not Installed",
        "status_detail": "claude binary not found on PATH",
        "version": "",
        "supports_streaming": True,
        "supports_native_session": True,
        "session_mode": "Native session (--resume)",
    }
    if not bin_path:
        return info

    try:
        vr = subprocess.run(
            [bin_path, "--version"],
            capture_output=True,
            text=True,
            env=safe_env,
            timeout=5,
        )
        info["version"] = (vr.stdout or vr.stderr or "").strip().splitlines()[0][:64]
    except Exception as e:
        info["status"] = "error"
        info["status_label"] = "Error"
        info["status_detail"] = f"Version check failed: {e}"
        return info

    try:
        ar = subprocess.run(
            [bin_path, "auth", "status"],
            capture_output=True,
            text=True,
            env=safe_env,
            timeout=5,
        )
        raw = (ar.stdout or "").strip()
        auth_data = json.loads(raw) if raw.startswith("{") else {}
        if auth_data.get("loggedIn"):
            info["available"] = True
            info["status"] = "ready"
            info["status_label"] = "Ready"
            method = auth_data.get("authMethod", "oauth")
            info["status_detail"] = f"Authenticated ({method})"
        else:
            info["status"] = "needs_auth"
            info["status_label"] = "Needs Login"
            info["status_detail"] = "Claude Code is not logged in (run claude auth login)."
    except Exception as e:
        info["status"] = "needs_auth"
        info["status_label"] = "Auth Check Failed"
        info["status_detail"] = _clean_text(str(e))
    return info


def _probe_agy(safe_env: dict[str, str]) -> dict:
    bin_path = _find_binary("agy")
    info = {
        "key": "agy",
        "name": "Antigravity (agy)",
        "short_name": "Antigravity",
        "binary": bin_path or "",
        "installed": bool(bin_path),
        "available": False,
        "status": "not_installed",
        "status_label": "Not Installed",
        "status_detail": "agy binary not found on PATH",
        "version": "",
        "supports_streaming": True,
        "supports_native_session": True,
        "session_mode": "Native conversation (--conversation)",
    }
    if not bin_path:
        return info

    try:
        vr = subprocess.run(
            [bin_path, "--version"],
            capture_output=True,
            text=True,
            env=safe_env,
            timeout=5,
        )
        out = (vr.stdout or vr.stderr or "").strip()
        if vr.returncode != 0:
            info["status"] = "unavailable"
            info["status_label"] = "Unavailable"
            info["status_detail"] = _clean_text(out.splitlines()[0] if out else "agy failed version check")
            return info
        info["version"] = out.splitlines()[0][:64]
    except Exception as e:
        info["status"] = "unavailable"
        info["status_label"] = "Unavailable"
        info["status_detail"] = str(e)
        return info

    home = Path(safe_env["HOME"])
    token_file = home / ".gemini" / "antigravity-cli" / "antigravity-oauth-token"
    if token_file.exists() and token_file.stat().st_size > 0:
        info["available"] = True
        info["status"] = "ready"
        info["status_label"] = "Ready"
        info["status_detail"] = "Antigravity OAuth session configured"
    else:
        info["status"] = "needs_auth"
        info["status_label"] = "Needs Login"
        info["status_detail"] = "OAuth token not found in ~/.gemini/antigravity-cli"
    return info


def _probe_opencode(safe_env: dict[str, str]) -> dict:
    bin_path = _find_binary("opencode")
    info = {
        "key": "opencode",
        "name": "OpenCode",
        "short_name": "OpenCode",
        "binary": bin_path or "",
        "installed": bool(bin_path),
        "available": False,
        "status": "not_installed",
        "status_label": "Not Installed",
        "status_detail": "opencode binary not found on PATH",
        "version": "",
        "supports_streaming": True,
        "supports_native_session": True,
        "session_mode": "Native session (--session)",
    }
    if not bin_path:
        return info

    try:
        vr = _run_probe([bin_path, "--version"], safe_env, timeout=12)
        info["version"] = (vr.stdout or vr.stderr or "").strip().splitlines()[0][:64]
        ar = _run_probe([bin_path, "auth", "list"], safe_env, timeout=12)
        auth_out = (ar.stdout or "").strip()
        err_out = (ar.stderr or "").strip()
        opencode_db = Path(safe_env["HOME"]) / ".local" / "share" / "opencode" / "opencode.db"
        if ar.returncode == 0 and (auth_out or opencode_db.exists()):
            info["available"] = True
            info["status"] = "ready"
            info["status_label"] = "Ready"
            info["status_detail"] = "OpenCode configured (isolated runtime)"
        else:
            info["status"] = "needs_auth"
            info["status_label"] = "Needs Setup"
            info["status_detail"] = _clean_text(err_out or "No OpenCode provider auth configured")
    except Exception as e:
        info["status"] = "unavailable"
        info["status_label"] = "Unavailable"
        info["status_detail"] = _clean_text(str(e))
    return info


def _probe_codex(safe_env: dict[str, str]) -> dict:
    node_bin = _find_binary("node")
    script = _find_binary("codex")
    info = {
        "key": "codex",
        "name": "Codex CLI",
        "short_name": "Codex",
        "binary": script or "",
        "installed": bool(script),
        "available": False,
        "status": "not_installed",
        "status_label": "Not Installed",
        "status_detail": "codex binary not found on PATH",
        "version": "",
        "supports_streaming": False,
        "supports_native_session": False,
        "session_mode": "Unavailable on platform",
    }
    if not script or not node_bin:
        if script and not node_bin:
            info["status"] = "unavailable"
            info["status_label"] = "Unavailable"
            info["status_detail"] = "Node.js runtime not found"
        return info

    try:
        vr = subprocess.run(
            [node_bin, script, "--version"],
            capture_output=True,
            text=True,
            env=safe_env,
            timeout=5,
        )
        out = (vr.stdout or vr.stderr or "").strip()
        if vr.returncode == 0 and out:
            info["available"] = True
            info["status"] = "ready"
            info["status_label"] = "Ready"
            info["version"] = out.splitlines()[0][:64]
            info["status_detail"] = "Codex CLI available"
        else:
            info["status"] = "unavailable"
            info["status_label"] = "Unavailable"
            msg = "Missing optional dependency @openai/codex-linux-arm64 on Android arm64" if "codex-linux-arm64" in out else (out.splitlines()[0] if out else "Codex failed binary check")
            info["status_detail"] = _clean_text(msg)
    except Exception as e:
        info["status"] = "unavailable"
        info["status_label"] = "Unavailable"
        info["status_detail"] = _clean_text(str(e))
    return info


def _probe_gemini(safe_env: dict[str, str]) -> dict:
    node_bin = _find_binary("node")
    script = _find_binary("gemini")
    info = {
        "key": "gemini",
        "name": "Gemini CLI",
        "short_name": "Gemini",
        "binary": script or "",
        "installed": bool(script),
        "available": False,
        "status": "not_installed",
        "status_label": "Not Installed",
        "status_detail": "gemini binary not found on PATH",
        "version": "",
        "supports_streaming": True,
        "supports_native_session": True,
        "session_mode": "Native session (--resume)",
    }
    if not script or not node_bin:
        return info

    try:
        vr = _run_probe([node_bin, script, "--version"], safe_env, timeout=14)
        info["version"] = (vr.stdout or vr.stderr or "").strip().splitlines()[-1][:64]
    except Exception as e:
        info["status"] = "unavailable"
        info["status_label"] = "Unavailable"
        info["status_detail"] = _clean_text(str(e))
        return info

    home = Path(safe_env["HOME"])
    settings_path = home / ".gemini" / "settings.json"
    oauth_path = home / ".gemini" / "oauth_creds.json"
    gem_env = home / ".gemini" / ".env"
    auth_type = ""
    if settings_path.exists():
        try:
            auth_type = ((json.loads(settings_path.read_text()).get("security") or {}).get("auth") or {}).get("selectedType", "")
        except Exception:
            auth_type = ""

    if oauth_path.exists() or gem_env.exists() or auth_type == "oauth-personal":
        info["available"] = True
        info["status"] = "ready"
        info["status_label"] = "Ready"
        info["status_detail"] = f"Authenticated ({auth_type or 'oauth'})"
    else:
        info["available"] = False
        info["status"] = "needs_auth"
        info["status_label"] = "Needs Auth"
        info["status_detail"] = (
            f"Auth mode '{auth_type or 'unconfigured'}' requires credentials inside ~/.gemini "
            "(host env secrets are isolated from agents)."
        )
    return info


def _probe_qwen(safe_env: dict[str, str]) -> dict:
    node_bin = _find_binary("node")
    script = _find_binary("qwen")
    info = {
        "key": "qwen",
        "name": "Qwen Code",
        "short_name": "Qwen",
        "binary": script or "",
        "installed": bool(script),
        "available": False,
        "status": "not_installed",
        "status_label": "Not Installed",
        "status_detail": "qwen binary not found on PATH",
        "version": "",
        "supports_streaming": True,
        "supports_native_session": True,
        "session_mode": "Native session (--resume)",
    }
    if not script or not node_bin:
        return info

    try:
        vr = _run_probe([node_bin, script, "--version"], safe_env, timeout=14)
        info["version"] = (vr.stdout or vr.stderr or "").strip().splitlines()[-1][:64]
    except Exception as e:
        info["status"] = "unavailable"
        info["status_label"] = "Unavailable"
        info["status_detail"] = _clean_text(str(e))
        return info

    home = Path(safe_env["HOME"])
    settings_path = home / ".qwen" / "settings.json"
    selected_type = ""
    has_embedded_key = False
    if settings_path.exists():
        try:
            sec_auth = (json.loads(settings_path.read_text()).get("security") or {}).get("auth") or {}
            selected_type = sec_auth.get("selectedType", "")
            has_embedded_key = bool(sec_auth.get("apiKey"))
        except Exception:
            pass

    if selected_type in ("qwen-oauth", "qwen-subscription") or has_embedded_key:
        info["available"] = True
        info["status"] = "ready"
        info["status_label"] = "Ready"
        info["status_detail"] = f"Authenticated ({selected_type})"
    else:
        info["available"] = False
        info["status"] = "needs_auth"
        info["status_label"] = "Needs Auth"
        info["status_detail"] = "Missing API key for OpenAI-compatible auth in ~/.qwen/settings.json (host env keys are isolated)."
    return info


def get_all_cli_agents_status(force_refresh: bool = False) -> list[dict]:
    now_ts = time.time()
    cached = _PROBE_CACHE.get("agents")
    if not force_refresh and cached is not None and (now_ts - float(_PROBE_CACHE.get("ts") or 0)) < _PROBE_TTL_SECONDS:
        return cached  # type: ignore[return-value]

    safe_env = _build_cli_safe_env()
    probe_fns = [_probe_claude, _probe_agy, _probe_opencode, _probe_codex, _probe_gemini, _probe_qwen]
    with ThreadPoolExecutor(max_workers=len(probe_fns)) as pool:
        agents = list(pool.map(lambda fn: fn(safe_env), probe_fns))
    _PROBE_CACHE["ts"] = now_ts
    _PROBE_CACHE["agents"] = agents
    return agents


# ============================================================
# Workspace Snapshots & Context Builder
# ============================================================

def _snapshot_workspace(workspace_root: Path) -> dict[str, tuple[int, int]]:
    snap: dict[str, tuple[int, int]] = {}
    if not workspace_root.exists():
        return snap
    for root, dirs, files in os.walk(workspace_root):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_SNAP_DIRS)
        for fn in sorted(files):
            if fn == ".env" or fn.startswith(".env."):
                continue
            p = Path(root) / fn
            try:
                st = p.stat()
                rel = str(p.relative_to(workspace_root))
                snap[rel] = (st.st_mtime_ns, st.st_size)
            except Exception:
                continue
    return snap


def _build_project_prompt(
    project: str,
    workspace_root: Path,
    user_message: str,
    history: list[dict],
    has_native_session: bool,
) -> str:
    appmod = _appmod()
    pw = _pwmod()

    # If the CLI is natively resuming an existing session, pass only the new message cleanly
    if has_native_session:
        return user_message

    files = pw._list_workspace_files(workspace_root, limit=50)
    with appmod.db() as c:
        proj_row = c.execute("SELECT description FROM projects WHERE name=?", (project,)).fetchone()
        tasks = [
            dict(r)
            for r in c.execute(
                "SELECT id, task, status FROM tasks WHERE project=? AND task NOT LIKE 'Project initialized:%' ORDER BY id DESC LIMIT 6",
                (project,),
            )
        ]

    desc = (proj_row["description"] if proj_row else "") or "(no description)"
    file_lines = "\n".join(f"- {f}" for f in files) if files else "(empty project workspace)"
    task_lines = "\n".join(f"- #{t['id']} [{t['status']}] {t['task'][:100]}" for t in tasks) if tasks else "(none)"

    recap_lines = []
    for m in history[-6:]:
        role = "User" if m["role"] == "user" else "Assistant"
        recap_lines.append(f"{role}: {_clean_text(m['content'])[:600]}")
    recap_block = f"\n\nPrior project conversation context:\n" + "\n".join(recap_lines) if recap_lines else ""

    return (
        f"[AI-TEAM Project Context]\n"
        f"Project: {project}\n"
        f"Description: {desc}\n"
        f"Workspace Root (cwd): {workspace_root}\n"
        f"Rules: Work strictly inside this project workspace ({workspace_root}). "
        f"Do not access other projects or print secret env/token values. "
        f"Provide a clear, helpful response summarizing any files created or edited.\n\n"
        f"Current workspace files ({len(files)}):\n{file_lines}\n\n"
        f"Recent tasks:\n{task_lines}"
        f"{recap_block}\n\n"
        f"User request:\n{user_message}"
    )


def _build_cli_command(agent_key: str, prompt: str, cli_session_id: str = "") -> list[str]:
    node_bin = _find_binary("node") or "node"
    if agent_key == "claude":
        bin_path = _find_binary("claude") or "claude"
        cmd = [
            bin_path,
            "-p",
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-partial-messages",
            "--permission-mode",
            "acceptEdits",
        ]
        if cli_session_id:
            cmd.extend(["--resume", cli_session_id])
        cmd.append(prompt)
        return cmd

    if agent_key == "agy":
        bin_path = _find_binary("agy") or "agy"
        cmd = [
            bin_path,
            "--output-format=stream-json",
            "--mode=auto",
        ]
        if cli_session_id:
            cmd.append(f"--conversation={cli_session_id}")
        cmd.append(f"--print={prompt}")
        return cmd

    if agent_key == "opencode":
        bin_path = _find_binary("opencode") or "opencode"
        cmd = [bin_path, "run", "--standalone", "--format", "json", "--auto"]
        if cli_session_id:
            cmd.extend(["--session", cli_session_id])
        cmd.append(prompt)
        return cmd

    if agent_key == "gemini":
        script = _find_binary("gemini") or "gemini"
        cmd = [node_bin, script, "--skip-trust", "--approval-mode", "auto_edit", "-o", "stream-json"]
        if cli_session_id:
            cmd.extend(["--resume", cli_session_id])
        cmd.extend(["-p", prompt])
        return cmd

    if agent_key == "qwen":
        script = _find_binary("qwen") or "qwen"
        cmd = [
            node_bin,
            script,
            "--approval-mode",
            "auto-edit",
            "-o",
            "stream-json",
            "--include-partial-messages",
        ]
        if cli_session_id:
            cmd.extend(["--resume", cli_session_id])
        cmd.extend(["-p", prompt])
        return cmd

    raise ValueError(f"Unsupported CLI agent: {agent_key}")


# ============================================================
# NDJSON Event Parsers (Extract Text & Brief Safe Action Summaries Only)
# ============================================================

def _summarize_tool_action(name: str, tool_input: dict | str | None) -> str:
    label = (name or "tool").strip()
    detail = ""
    if isinstance(tool_input, dict):
        for k in ("file_path", "path", "TargetFile", "command", "CommandLine", "pattern", "query"):
            if tool_input.get(k):
                detail = str(tool_input[k]).strip().splitlines()[0][:70]
                break
    elif isinstance(tool_input, str) and tool_input.strip():
        detail = tool_input.strip().splitlines()[0][:70]
    summary = f"{label}: {detail}" if detail else label
    return _clean_text(summary)


class _AdapterStreamParser:
    def __init__(self, agent_key: str):
        self.agent_key = agent_key
        self.session_id: str = ""
        self.final_text: str = ""
        self._msg_buffers: dict[str, str] = {}
        self._msg_order: list[str] = []
        self._seen_tools: set[str] = set()
        self.tool_events: list[dict] = []
        self.raw_errors: list[str] = []

    def current_text(self) -> str:
        if self.final_text:
            return _clean_text(self.final_text)
        joined = "".join(self._msg_buffers[k] for k in self._msg_order if self._msg_buffers.get(k))
        return _clean_text(joined)

    def _add_tool(self, tool_id: str, summary: str) -> dict | None:
        key = tool_id or summary
        if not summary or key in self._seen_tools:
            return None
        self._seen_tools.add(key)
        ev = {"summary": summary, "time": datetime.now().strftime("%H:%M:%S")}
        self.tool_events.append(ev)
        return ev

    def feed_line(self, raw_line: str) -> tuple[str | None, dict | None]:
        """Parse one stdout line. Returns (text_delta_or_snapshot_changed, new_tool_event)."""
        line = (raw_line or "").strip()
        if not line:
            return None, None

        if not line.startswith("{"):
            # Skip known harmless Termux wrapper noise or collect readable stderr/text
            if "innerError Error: Cannot find module" in line or line.startswith("Require stack:") or line.startswith("  at ") or line.startswith("- /data/"):
                return None, None
            return None, None

        try:
            obj = json.loads(line)
        except Exception:
            return None, None

        if not isinstance(obj, dict):
            return None, None

        prev_len = len(self.current_text())
        new_tool = None

        if self.agent_key in ("claude", "qwen", "gemini"):
            sid = obj.get("session_id") or obj.get("sessionID")
            if sid:
                self.session_id = str(sid)

            ev_type = obj.get("type", "")
            if ev_type == "assistant":
                msg = obj.get("message") or {}
                mid = str(msg.get("id") or "default")
                blocks = msg.get("content")
                if isinstance(blocks, list):
                    text_parts = []
                    for blk in blocks:
                        if not isinstance(blk, dict):
                            continue
                        btype = blk.get("type")
                        # Strictly ignore private thinking blocks!
                        if btype == "text" and blk.get("text"):
                            text_parts.append(str(blk["text"]))
                        elif btype == "tool_use":
                            tid = str(blk.get("id") or "")
                            summary = _summarize_tool_action(blk.get("name", "tool"), blk.get("input"))
                            t_ev = self._add_tool(tid, summary)
                            if t_ev:
                                new_tool = t_ev
                    if text_parts:
                        if mid not in self._msg_buffers:
                            self._msg_order.append(mid)
                        self._msg_buffers[mid] = "".join(text_parts)
                elif isinstance(obj.get("content"), str) and obj.get("role") == "assistant":
                    mid = str(obj.get("id") or "msg")
                    if mid not in self._msg_buffers:
                        self._msg_order.append(mid)
                    self._msg_buffers[mid] = str(obj["content"])

            elif ev_type == "message" and obj.get("role") == "assistant" and obj.get("content"):
                mid = str(obj.get("id") or "gemini-msg")
                if mid not in self._msg_buffers:
                    self._msg_order.append(mid)
                if obj.get("delta"):
                    self._msg_buffers[mid] = self._msg_buffers.get(mid, "") + str(obj["content"])
                else:
                    self._msg_buffers[mid] = str(obj["content"])

            elif ev_type == "stream_event":
                inner = obj.get("event") or {}
                if inner.get("type") == "content_block_delta":
                    delta = inner.get("delta") or {}
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        mid = "stream-delta"
                        if mid not in self._msg_buffers:
                            self._msg_order.append(mid)
                            self._msg_buffers[mid] = ""
                        self._msg_buffers[mid] += str(delta["text"])

            elif ev_type == "result":
                if obj.get("is_error"):
                    err = obj.get("error")
                    if isinstance(err, dict):
                        self.raw_errors.append(str(err.get("message") or json.dumps(err)))
                    elif err:
                        self.raw_errors.append(str(err))
                    elif obj.get("result"):
                        self.raw_errors.append(str(obj["result"]))
                elif isinstance(obj.get("result"), str) and obj["result"].strip():
                    self.final_text = obj["result"].strip()
                elif isinstance(obj.get("response"), str) and obj["response"].strip():
                    self.final_text = obj["response"].strip()

        elif self.agent_key == "agy":
            ev_name = obj.get("event")
            if obj.get("conversation_id"):
                self.session_id = str(obj["conversation_id"])
            if ev_name == "step_update":
                su = obj.get("step_update") or {}
                if su.get("conversation_id"):
                    self.session_id = str(su["conversation_id"])
                stype = su.get("step_type", "")
                if stype == "agent_response" and su.get("text_delta"):
                    mid = f"step-{su.get('step_index', 1)}"
                    if mid not in self._msg_buffers:
                        self._msg_order.append(mid)
                        self._msg_buffers[mid] = ""
                    self._msg_buffers[mid] += str(su["text_delta"])
                elif stype and stype not in ("user_input", "agent_response", "thinking"):
                    tid = f"step-{su.get('step_index', '')}-{stype}"
                    summary = _clean_text(f"Action: {stype} ({su.get('state', '')})")
                    t_ev = self._add_tool(tid, summary)
                    if t_ev:
                        new_tool = t_ev
            elif ev_name == "result":
                res_obj = obj.get("result") or {}
                if res_obj.get("conversation_id"):
                    self.session_id = str(res_obj["conversation_id"])
                resp = res_obj.get("response")
                if isinstance(resp, str) and resp.strip():
                    self.final_text = resp.strip()
                if res_obj.get("status") not in (None, "SUCCESS"):
                    self.raw_errors.append(str(res_obj.get("error") or res_obj.get("status")))

        elif self.agent_key == "opencode":
            if obj.get("sessionID"):
                self.session_id = str(obj["sessionID"])
            ev_type = obj.get("type", "")
            part = obj.get("part") or {}
            if ev_type == "text" and part.get("text"):
                mid = str(part.get("id") or "opencode-text")
                if mid not in self._msg_buffers:
                    self._msg_order.append(mid)
                self._msg_buffers[mid] = str(part["text"])
            elif ev_type in ("tool_use", "tool"):
                t_name = str(part.get("tool") or part.get("name") or "tool")
                state = part.get("state") or {}
                title = state.get("title") or state.get("status") or ""
                tid = str(part.get("id") or "")
                summary = _clean_text(f"{t_name}: {title}" if title else t_name)
                t_ev = self._add_tool(tid, summary)
                if t_ev:
                    new_tool = t_ev
            elif ev_type == "error":
                err = obj.get("error") or part.get("error") or "OpenCode execution error"
                self.raw_errors.append(str(err))

        curr = self.current_text()
        changed_text = curr if len(curr) != prev_len or self.final_text else None
        return changed_text, new_tool


# ============================================================
# SSE Subscriber Notification Helpers
# ============================================================

def _push_run_event(run_id: int, event_name: str, payload: dict):
    with _RUN_LOCK:
        qs = list(_STREAM_QUEUES.get(run_id, []))
    for q in qs:
        try:
            q.put_nowait((event_name, payload))
        except Exception:
            pass


def _run_cli_agent_worker(
    run_id: int,
    conv_id: str,
    assistant_msg_id: int,
    project: str,
    agent_key: str,
    cmd: list[str],
    workspace_root: Path,
    before_snap: dict[str, tuple[int, int]],
):
    appmod = _appmod()
    pw = _pwmod()
    safe_env = _build_cli_safe_env()
    parser = _AdapterStreamParser(agent_key)
    stderr_lines: list[str] = []

    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(workspace_root),
            env=safe_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            start_new_session=True,
        )
    except Exception as e:
        err_msg = _clean_text(f"Failed to launch {agent_key}: {e}")
        with appmod.db() as c:
            c.execute(
                "UPDATE cli_runs SET status='failed', exit_code=-1, error=?, completed=? WHERE id=?",
                (err_msg, appmod.now(), run_id),
            )
            c.execute(
                "UPDATE cli_messages SET content=?, status='failed', error=? WHERE id=?",
                (f"Error: {err_msg}", err_msg, assistant_msg_id),
            )
        _push_run_event(run_id, "error", {"run_id": run_id, "error": err_msg})
        pw._emit_event_safe(project, agent_key, "agent_failed", {"summary": err_msg[:140]})
        return

    with _RUN_LOCK:
        _ACTIVE_PROCS[run_id] = proc
    with appmod.db() as c:
        c.execute("UPDATE cli_runs SET pid=? WHERE id=?", (proc.pid, run_id))

    def _read_stderr():
        if not proc.stderr:
            return
        for line in iter(proc.stderr.readline, ""):
            s = line.strip()
            if not s:
                continue
            if "Cannot find module '../build/Debug/pty.node'" in s or s.startswith("Require stack:") or s.startswith("- /data/data/"):
                continue
            stderr_lines.append(_clean_text(s))

    stderr_t = threading.Thread(target=_read_stderr, daemon=True)
    stderr_t.start()

    last_db_flush = time.time()
    try:
        assert proc.stdout is not None
        for line in iter(proc.stdout.readline, ""):
            text_snapshot, new_tool = parser.feed_line(line)
            if new_tool:
                _push_run_event(run_id, "tool", {"run_id": run_id, "tool": new_tool})
                pw._emit_event_safe(project, agent_key, "agent_tool", {"summary": new_tool["summary"]})
            if text_snapshot is not None:
                _push_run_event(run_id, "chunk", {"run_id": run_id, "content": text_snapshot})
            if (text_snapshot is not None or new_tool is not None) and (time.time() - last_db_flush > 0.35):
                with appmod.db() as c:
                    c.execute(
                        "UPDATE cli_runs SET streamed_text=?, tool_events=?, cli_session_id=? WHERE id=?",
                        (parser.current_text(), json.dumps(parser.tool_events), parser.session_id, run_id),
                    )
                last_db_flush = time.time()
    except Exception as e:
        parser.raw_errors.append(str(e))

    try:
        exit_code = proc.wait(timeout=180)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            proc.kill()
        exit_code = -1
        parser.raw_errors.append("Agent timed out after 180 seconds")

    stderr_t.join(timeout=1.5)

    with _RUN_LOCK:
        _ACTIVE_PROCS.pop(run_id, None)

    # Check if user stopped run
    with appmod.db() as c:
        run_row = c.execute("SELECT status FROM cli_runs WHERE id=?", (run_id,)).fetchone()
        was_stopped = bool(run_row and run_row["status"] == "stopped")

    # Detect workspace file changes produced during this CLI turn
    after_snap = _snapshot_workspace(workspace_root)
    changed_files: list[tuple[str, str]] = []
    for rel, meta in after_snap.items():
        if rel not in before_snap:
            changed_files.append((rel, "created"))
        elif before_snap[rel] != meta:
            changed_files.append((rel, "modified"))

    for rel, chg_type in changed_files[:40]:
        lang = Path(rel).suffix.lstrip(".") or "text"
        content_after = ""
        try:
            fp = workspace_root / rel
            if fp.stat().st_size <= 250_000:
                content_after = appmod.redact_secrets(fp.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            content_after = ""
        with appmod.db() as c:
            c.execute(
                """INSERT INTO file_changes
                   (project, agent_id, file_path, change_type, content_before, content_after, diff, language, created)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (project, agent_key, rel, chg_type, "", content_after, "", lang, appmod.now()),
            )
        pw._emit_event_safe(
            project,
            agent_key,
            "file_created" if chg_type == "created" else "file_modified",
            {"file_path": rel, "language": lang},
        )

    final_text = parser.current_text().strip()
    err_detail = _clean_text("\n".join(parser.raw_errors or ([] if exit_code == 0 else stderr_lines[-6:]))).strip()

    if was_stopped:
        status = "stopped"
        stored_text = final_text or "[Stopped by user]"
    elif exit_code == 0 and not parser.raw_errors:
        status = "completed"
        stored_text = final_text or "(Agent completed with no text output.)"
    else:
        status = "failed"
        stored_text = final_text or f"Agent failed (exit {exit_code}): {err_detail or 'Unknown CLI error'}"

    tools_json = json.dumps(parser.tool_events)
    now_str = appmod.now()

    with appmod.db() as c:
        c.execute(
            """UPDATE cli_runs
               SET status=?, cli_session_id=?, streamed_text=?, tool_events=?, error=?, exit_code=?, completed=?
               WHERE id=?""",
            (status, parser.session_id, stored_text, tools_json, err_detail, exit_code, now_str, run_id),
        )
        c.execute(
            """UPDATE cli_messages
               SET content=?, status=?, tool_summary=?, exit_code=?, error=?
               WHERE id=?""",
            (stored_text, status, tools_json, exit_code, err_detail, assistant_msg_id),
        )
        if parser.session_id:
            c.execute(
                "UPDATE cli_conversations SET cli_session_id=?, updated=? WHERE id=?",
                (parser.session_id, now_str, conv_id),
            )
        else:
            c.execute("UPDATE cli_conversations SET updated=? WHERE id=?", (now_str, conv_id))

    if status == "completed":
        summary = f"Completed turn ({len(changed_files)} file(s) changed)" if changed_files else "Completed conversation turn"
        pw._emit_event_safe(project, agent_key, "agent_completed", {"summary": summary, "exit_code": exit_code})
        _push_run_event(
            run_id,
            "done",
            {
                "run_id": run_id,
                "status": status,
                "content": stored_text,
                "tool_events": parser.tool_events,
                "files_changed": [r for r, _ in changed_files],
                "cli_session_id": parser.session_id,
                "exit_code": exit_code,
            },
        )
    else:
        pw._emit_event_safe(project, agent_key, "agent_failed" if status == "failed" else "agent_stopped", {"summary": err_detail[:120] or status, "exit_code": exit_code})
        _push_run_event(
            run_id,
            "error" if status == "failed" else "done",
            {
                "run_id": run_id,
                "status": status,
                "content": stored_text,
                "error": err_detail or status,
                "tool_events": parser.tool_events,
                "exit_code": exit_code,
            },
        )


# ============================================================
# HTTP & SSE Endpoints
# ============================================================

@cli_agents_bp.get("/api/cli-agents/status")
def api_cli_agents_status():
    _ensure_tables()
    force = request.args.get("refresh", "0").lower() in ("1", "true", "yes")
    agents = get_all_cli_agents_status(force_refresh=force)
    return jsonify({"agents": agents})


@cli_agents_bp.get("/api/workspace/cli-chat")
def api_workspace_cli_chat_get():
    appmod = _appmod()
    _ensure_tables()
    project = request.args.get("project", "General").strip() or "General"
    agent_key = (request.args.get("agent") or "claude").strip().lower()
    conv_id = (request.args.get("conversation_id") or "").strip()

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    with appmod.db() as c:
        convs = [
            dict(r)
            for r in c.execute(
                """SELECT * FROM cli_conversations
                   WHERE project=? AND agent_key=? ORDER BY updated DESC, created DESC LIMIT 25""",
                (project, agent_key),
            )
        ]

        active_conv = None
        if conv_id:
            active_conv = next((cv for cv in convs if cv["id"] == conv_id), None)
        if not active_conv and convs:
            active_conv = convs[0]

        messages = []
        active_run = None
        if active_conv:
            rows = c.execute(
                """SELECT * FROM cli_messages
                   WHERE conversation_id=? AND project=? ORDER BY id ASC LIMIT 200""",
                (active_conv["id"], project),
            ).fetchall()
            for r in rows:
                d = dict(r)
                try:
                    d["tool_summary"] = json.loads(d.get("tool_summary") or "[]")
                except Exception:
                    d["tool_summary"] = []
                messages.append(d)

            rr = c.execute(
                """SELECT * FROM cli_runs
                   WHERE conversation_id=? AND project=? ORDER BY id DESC LIMIT 1""",
                (active_conv["id"], project),
            ).fetchone()
            if rr:
                active_run = dict(rr)
                try:
                    active_run["tool_events"] = json.loads(active_run.get("tool_events") or "[]")
                except Exception:
                    active_run["tool_events"] = []
                # Clear zombie running state if server restarted
                if active_run["status"] == "running" and active_run["id"] not in _ACTIVE_PROCS:
                    active_run["status"] = "stopped"

    return jsonify(
        {
            "project": project,
            "agent": agent_key,
            "conversations": convs,
            "active_conversation": active_conv,
            "messages": messages,
            "active_run": active_run,
        }
    )


@cli_agents_bp.post("/api/workspace/cli-chat/conversations")
def api_workspace_cli_chat_new_conversation():
    appmod = _appmod()
    _ensure_tables()
    data = request.json or {}
    project = (data.get("project") or "General").strip() or "General"
    agent_key = (data.get("agent") or "claude").strip().lower()
    title = (data.get("title") or "New Conversation").strip()[:80] or "New Conversation"

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    cid = f"conv_{uuid.uuid4().hex[:12]}"
    ts = appmod.now()
    with appmod.db() as c:
        c.execute(
            """INSERT INTO cli_conversations(id, project, agent_key, title, cli_session_id, created, updated)
               VALUES(?,?,?,?,?,?,?)""",
            (cid, project, agent_key, title, "", ts, ts),
        )
        conv = dict(c.execute("SELECT * FROM cli_conversations WHERE id=?", (cid,)).fetchone())
    return jsonify({"ok": True, "conversation": conv}), 201


@cli_agents_bp.delete("/api/workspace/cli-chat/conversations/<conv_id>")
def api_workspace_cli_chat_clear_conversation(conv_id: str):
    appmod = _appmod()
    _ensure_tables()
    body = request.get_json(silent=True) or {}
    project = (request.args.get("project") or body.get("project") or "General").strip() or "General"
    confirm = (request.args.get("confirm") or str(body.get("confirm") or "")).lower() == "true"

    if not confirm:
        return appmod.error_response("Confirmation required to clear conversation", "CONFIRMATION_REQUIRED", status=400)

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    with appmod.db() as c:
        row = c.execute(
            "SELECT * FROM cli_conversations WHERE id=? AND project=?",
            (conv_id, project),
        ).fetchone()
        if not row:
            return appmod.error_response("Conversation not found", "NOT_FOUND", status=404)
        c.execute("DELETE FROM cli_messages WHERE conversation_id=? AND project=?", (conv_id, project))
        c.execute("DELETE FROM cli_runs WHERE conversation_id=? AND project=?", (conv_id, project))
        c.execute("DELETE FROM cli_conversations WHERE id=? AND project=?", (conv_id, project))

    return jsonify({"ok": True, "deleted": conv_id})


@cli_agents_bp.post("/api/workspace/cli-chat/send")
def api_workspace_cli_chat_send():
    appmod = _appmod()
    pw = _pwmod()
    _ensure_tables()

    data = request.json or {}
    project = (data.get("project") or "General").strip() or "General"
    agent_key = (data.get("agent") or "").strip().lower()
    message = (data.get("message") or "").strip()
    conv_id = (data.get("conversation_id") or "").strip()

    if not message:
        return appmod.error_response("Message cannot be empty", "VALIDATION_ERROR", status=400)

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    agents = get_all_cli_agents_status(force_refresh=False)
    agent_info = next((a for a in agents if a["key"] == agent_key), None)
    if not agent_info:
        return appmod.error_response(f"Unsupported CLI agent: {agent_key}", "VALIDATION_ERROR", status=400)
    if not agent_info["available"]:
        return appmod.error_response(
            f"{agent_info['name']} is currently unavailable: {agent_info['status_detail']}",
            "AGENT_UNAVAILABLE",
            status=400,
        )

    workspace_root = pw._resolve_workspace_root(project)
    now_str = appmod.now()
    redacted_msg = appmod.redact_secrets(message)

    with appmod.db() as c:
        conv = None
        if conv_id:
            conv = c.execute(
                "SELECT * FROM cli_conversations WHERE id=? AND project=? AND agent_key=?",
                (conv_id, project, agent_key),
            ).fetchone()
        if not conv:
            conv_id = f"conv_{uuid.uuid4().hex[:12]}"
            title = redacted_msg.splitlines()[0][:55] or "Conversation"
            c.execute(
                """INSERT INTO cli_conversations(id, project, agent_key, title, cli_session_id, created, updated)
                   VALUES(?,?,?,?,?,?,?)""",
                (conv_id, project, agent_key, title, "", now_str, now_str),
            )
            conv = c.execute("SELECT * FROM cli_conversations WHERE id=?", (conv_id,)).fetchone()
        elif conv["title"] == "New Conversation":
            c.execute(
                "UPDATE cli_conversations SET title=?, updated=? WHERE id=?",
                (redacted_msg.splitlines()[0][:55], now_str, conv_id),
            )

        history = [
            dict(r)
            for r in c.execute(
                "SELECT role, content FROM cli_messages WHERE conversation_id=? AND project=? ORDER BY id ASC LIMIT 20",
                (conv_id, project),
            )
        ]

        user_cur = c.execute(
            """INSERT INTO cli_messages(conversation_id, project, agent_key, role, content, status, created)
               VALUES(?,?,?,?,?,?,?)""",
            (conv_id, project, agent_key, "user", redacted_msg, "completed", now_str),
        )
        user_msg_id = user_cur.lastrowid

        asst_cur = c.execute(
            """INSERT INTO cli_messages(conversation_id, project, agent_key, role, content, status, created)
               VALUES(?,?,?,?,?,?,?)""",
            (conv_id, project, agent_key, "assistant", "", "running", now_str),
        )
        asst_msg_id = asst_cur.lastrowid

        cli_session_id = (conv["cli_session_id"] or "").strip() if conv else ""
        run_cur = c.execute(
            """INSERT INTO cli_runs(conversation_id, project, agent_key, assistant_msg_id, status, cli_session_id, started)
               VALUES(?,?,?,?,?,?,?)""",
            (conv_id, project, agent_key, asst_msg_id, "running", cli_session_id, now_str),
        )
        run_id = run_cur.lastrowid

    full_prompt = _build_project_prompt(
        project=project,
        workspace_root=workspace_root,
        user_message=redacted_msg,
        history=history,
        has_native_session=bool(cli_session_id),
    )
    cmd = _build_cli_command(agent_key, full_prompt, cli_session_id=cli_session_id)
    before_snap = _snapshot_workspace(workspace_root)

    pw._emit_event_safe(
        project,
        agent_key,
        "agent_started",
        {"summary": f"{agent_info['name']} started conversation turn", "conversation_id": conv_id},
    )

    t = threading.Thread(
        target=_run_cli_agent_worker,
        args=(run_id, conv_id, asst_msg_id, project, agent_key, cmd, workspace_root, before_snap),
        daemon=True,
    )
    t.start()

    return (
        jsonify(
            {
                "ok": True,
                "project": project,
                "agent": agent_key,
                "conversation_id": conv_id,
                "run_id": run_id,
                "user_message_id": user_msg_id,
                "assistant_message_id": asst_msg_id,
                "cli_session_id": cli_session_id,
            }
        ),
        202,
    )


@cli_agents_bp.get("/api/workspace/cli-chat/run/<int:run_id>")
def api_workspace_cli_chat_run_status(run_id: int):
    appmod = _appmod()
    _ensure_tables()
    project = request.args.get("project", "General").strip() or "General"
    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    with appmod.db() as c:
        row = c.execute("SELECT * FROM cli_runs WHERE id=? AND project=?", (run_id, project)).fetchone()
    if not row:
        return appmod.error_response("Run not found", "NOT_FOUND", status=404)
    d = dict(row)
    try:
        d["tool_events"] = json.loads(d.get("tool_events") or "[]")
    except Exception:
        d["tool_events"] = []
    return jsonify({"run": d})


@cli_agents_bp.get("/api/workspace/cli-chat/stream")
def api_workspace_cli_chat_stream():
    appmod = _appmod()
    _ensure_tables()
    project = request.args.get("project", "General").strip() or "General"
    run_id = request.args.get("run_id", type=int)

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)
    if not run_id:
        return appmod.error_response("run_id required", "VALIDATION_ERROR", status=400)

    with appmod.db() as c:
        row = c.execute("SELECT * FROM cli_runs WHERE id=? AND project=?", (run_id, project)).fetchone()
    if not row:
        return appmod.error_response("Run not found", "NOT_FOUND", status=404)

    q: queue.Queue = queue.Queue(maxsize=256)
    with _RUN_LOCK:
        _STREAM_QUEUES.setdefault(run_id, []).append(q)

    def _generate():
        try:
            yield ": connected\n\n"
            # Send current snapshot immediately if already partially populated or finished
            with appmod.db() as c:
                cur = c.execute("SELECT * FROM cli_runs WHERE id=? AND project=?", (run_id, project)).fetchone()
            if cur:
                snap = dict(cur)
                try:
                    tools = json.loads(snap.get("tool_events") or "[]")
                except Exception:
                    tools = []
                if snap["status"] in ("completed", "failed", "stopped"):
                    ev_name = "error" if snap["status"] == "failed" else "done"
                    payload = {
                        "run_id": run_id,
                        "status": snap["status"],
                        "content": snap["streamed_text"] or "",
                        "error": snap.get("error") or "",
                        "tool_events": tools,
                        "exit_code": snap.get("exit_code"),
                    }
                    yield f"event: {ev_name}\ndata: {json.dumps(payload)}\n\n"
                    return
                elif snap.get("streamed_text"):
                    yield f"event: chunk\ndata: {json.dumps({'run_id': run_id, 'content': snap['streamed_text']})}\n\n"

            while True:
                try:
                    ev_name, payload = q.get(timeout=15)
                    yield f"event: {ev_name}\ndata: {json.dumps(payload)}\n\n"
                    if ev_name in ("done", "error"):
                        return
                except queue.Empty:
                    with appmod.db() as c:
                        cur = c.execute("SELECT status, streamed_text, error, tool_events, exit_code FROM cli_runs WHERE id=?", (run_id,)).fetchone()
                    if not cur or cur["status"] != "running":
                        if cur:
                            try:
                                tools = json.loads(cur["tool_events"] or "[]")
                            except Exception:
                                tools = []
                            ev_name = "error" if cur["status"] == "failed" else "done"
                            payload = {
                                "run_id": run_id,
                                "status": cur["status"],
                                "content": cur["streamed_text"] or "",
                                "error": cur["error"] or "",
                                "tool_events": tools,
                                "exit_code": cur["exit_code"],
                            }
                            yield f"event: {ev_name}\ndata: {json.dumps(payload)}\n\n"
                        return
                    yield ": keepalive\n\n"
        finally:
            with _RUN_LOCK:
                lst = _STREAM_QUEUES.get(run_id, [])
                if q in lst:
                    lst.remove(q)
                if not lst:
                    _STREAM_QUEUES.pop(run_id, None)

    return Response(_generate(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@cli_agents_bp.post("/api/workspace/cli-chat/run/<int:run_id>/stop")
def api_workspace_cli_chat_stop(run_id: int):
    appmod = _appmod()
    _ensure_tables()
    body = request.get_json(silent=True) or {}
    project = (request.args.get("project") or body.get("project") or "General").strip() or "General"
    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    with appmod.db() as c:
        row = c.execute("SELECT * FROM cli_runs WHERE id=? AND project=?", (run_id, project)).fetchone()
        if not row:
            return appmod.error_response("Run not found", "NOT_FOUND", status=404)
        c.execute(
            "UPDATE cli_runs SET status='stopped', completed=? WHERE id=? AND project=?",
            (appmod.now(), run_id, project),
        )

    with _RUN_LOCK:
        proc = _ACTIVE_PROCS.get(run_id)
    if proc and proc.poll() is None:
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGTERM)
            time.sleep(0.2)
            if proc.poll() is None:
                os.killpg(pgid, signal.SIGKILL)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    return jsonify({"ok": True, "run_id": run_id, "status": "stopped"})
