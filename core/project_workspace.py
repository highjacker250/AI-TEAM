"""
Project-Centric Workspace Blueprint
Provides isolated per-project overview, file read/write/delete/mkdir,
sandboxed live terminal execution, context-aware project chat, project settings,
preview restart, and git status inside workspaces/<project>.
"""
from datetime import datetime
import json
import mimetypes
import os
from pathlib import Path
import pty
import re
import select
import signal
import subprocess
import threading
import time

import fcntl
import struct
import termios

from flask import Blueprint, jsonify, request, Response

project_workspace = Blueprint("project_workspace", __name__)

_PROC_LOCK = threading.Lock()
_RUNNING_PROCS: dict[int, subprocess.Popen] = {}

_BLOCKED_CMD_PATTERNS = [
    r"(^|[;&|\s])rm\s+-rf\s+/(\s|$)",
    r"(^|[;&|\s])mkfs(\.|\s)",
    r"(^|[;&|\s])dd\s+if=",
    r":\(\)\s*\{",
    r"(^|[;&|\s])(shutdown|reboot|halt|poweroff)(\s|$)",
    r"(^|[;&|\s])sudo(\s|$)",
    r"(^|[;&|\s])su(\s|$)",
]

# Running PTY master-slave pairs: cmd_id -> (master_fd, slave_fd, proc, thread)
_RUNNING_PTY: dict[int, tuple[int, int, subprocess.Popen, threading.Thread]] = {}
_PTY_LOCK = threading.Lock()


def _monitor_pty_process(
    master_fd: int,
    cmd_id: int,
    project: str,
    proc: subprocess.Popen,
) -> None:
    """Monitor PTY master_FD and write to database continuously."""
    appmod = _appmod()
    buffer = ""
    buffer_size = 0
    MAX_BUFFER = 1_000_000  # 1MB maximum buffer per command

    try:
        while True:
            # Use select to wait for readable data (non-blocking read)
            rlist, _, _ = select.select([master_fd], [], [], 0.05)
            if master_fd not in rlist:
                # Check if process has exited even with no output
                poll_result = proc.poll()
                if poll_result is not None:
                    # Process has exited - update status and break
                    exit_code = poll_result if poll_result is not None else 0
                    # Handle negative exit codes (process killed)
                    if exit_code < 0:
                        exit_code = abs(exit_code)
                    # Redact secrets before storing
                    redacted_buffer = appmod.redact_secrets(buffer)
                    # Check if already stopped (by stop endpoint)
                    with appmod.db() as c:
                        cur_row = c.execute("SELECT status FROM terminal_commands WHERE id=?", (cmd_id,)).fetchone()
                        if cur_row and cur_row["status"] == "stopped":
                            status = "stopped"
                        else:
                            status = "completed" if exit_code == 0 else "failed"
                        c.execute(
                            "UPDATE terminal_commands SET status=?, exit_code=?, output=?, completed=? WHERE id=? AND project=?",
                            (status, exit_code, redacted_buffer, appmod.now(), cmd_id, project),
                        )
                    break
                continue

            try:
                chunk = os.read(master_fd, 4096)
                if not chunk:
                    # PTY closed - process has exited, update status
                    exit_code = proc.poll() or 0
                    if exit_code < 0:
                        exit_code = abs(exit_code)
                    # Redact secrets before storing
                    redacted_buffer = appmod.redact_secrets(buffer)
                    # Check if already stopped (by stop endpoint)
                    with appmod.db() as c:
                        cur_row = c.execute("SELECT status FROM terminal_commands WHERE id=?", (cmd_id,)).fetchone()
                        if cur_row and cur_row["status"] == "stopped":
                            status = "stopped"
                        else:
                            status = "completed" if exit_code == 0 else "failed"
                        c.execute(
                            "UPDATE terminal_commands SET status=?, exit_code=?, output=?, completed=? WHERE id=? AND project=?",
                            (status, exit_code, redacted_buffer, appmod.now(), cmd_id, project),
                        )
                    break
            except OSError:
                # Process likely terminated, check and update status
                exit_code = proc.poll() or 0
                if exit_code < 0:
                    exit_code = abs(exit_code)
                # Redact secrets before storing
                redacted_buffer = appmod.redact_secrets(buffer)
                # Check if already stopped (by stop endpoint)
                with appmod.db() as c:
                    cur_row = c.execute("SELECT status FROM terminal_commands WHERE id=?", (cmd_id,)).fetchone()
                    if cur_row and cur_row["status"] == "stopped":
                        status = "stopped"
                    else:
                        status = "completed" if exit_code == 0 else "failed"
                    c.execute(
                        "UPDATE terminal_commands SET status=?, exit_code=?, output=?, completed=? WHERE id=? AND project=?",
                        (status, exit_code, redacted_buffer, appmod.now(), cmd_id, project),
                    )
                break

            # Parse raw output line by line
            chunk_str = chunk.decode("utf-8", errors="replace")
            for char in chunk_str:
                buffer += char
                buffer_size += 1
                # Write redacted output to database immediately
                with appmod.db() as c:
                    c.execute(
                        """UPDATE terminal_commands SET output=? WHERE id=? AND project=?""",
                        (appmod.redact_secrets(buffer), cmd_id, project),
                    )

                # Auto-flush if buffer gets large
                if buffer_size > 8192:
                    buffer = ""
                    buffer_size = 0
                if buffer_size >= MAX_BUFFER:
                    break

            if buffer_size >= MAX_BUFFER:
                buffer = ""
                buffer_size = 0

            # After processing output, check if process has exited
            poll_result = proc.poll()
            if poll_result is not None:
                exit_code = poll_result if poll_result is not None else 0
                if exit_code < 0:
                    exit_code = abs(exit_code)
                redacted_buffer = appmod.redact_secrets(buffer)
                with appmod.db() as c:
                    cur_row = c.execute("SELECT status FROM terminal_commands WHERE id=?", (cmd_id,)).fetchone()
                    if cur_row and cur_row["status"] == "stopped":
                        status = "stopped"
                    else:
                        status = "completed" if exit_code == 0 else "failed"
                    c.execute(
                        "UPDATE terminal_commands SET status=?, exit_code=?, output=?, completed=? WHERE id=? AND project=?",
                        (status, exit_code, redacted_buffer, appmod.now(), cmd_id, project),
                    )
                break
    except Exception as e:
        # Error reading from terminal
        with appmod.db() as c:
            c.execute(
                "UPDATE terminal_commands SET output=?, status=?, exit_code=?, completed=? WHERE id=? AND project=?",
                (appmod.redact_secrets(buffer + f"\n[Terminal error: {e}]"),
                 "failed",
                 -1,
                 appmod.now(),
                 cmd_id,
                 project),
            )
    finally:
        # Make sure we close resources
        try:
            os.close(master_fd)
        except:
            pass
        # Cleanup PTY entry
        with _PTY_LOCK:
            _RUNNING_PTY.pop(cmd_id, None)
            # Also cleanup process tracking
            with _PROC_LOCK:
                _RUNNING_PROCS.pop(cmd_id, None)


_SECRET_ENV_SUBSTRINGS = (
    "API_KEY",
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "PASSWD",
    "CREDENTIAL",
    "PRIVATE_KEY",
    "AUTH",
)

_MAX_OUTPUT_CHARS = 180_000
_MAX_READ_BYTES = 1_000_000


def _cleanup_pty_process(cmd_id: int) -> None:
    """Clean up PTY resources for a finished command."""
    with _PTY_LOCK:
        entry = _RUNNING_PTY.pop(cmd_id, None)
    if entry:
        proc, master_fd, slave_fd, _ = entry
        try:
            # Terminate process nicely
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            try:
                proc.kill()
            except:
                pass
        try:
            os.close(master_fd)
            os.close(slave_fd)
        except:
            pass


def _appmod():
    import app as appmod
    return appmod


def init_project_workspace_tables(conn=None):
    """Create project_settings and terminal_commands tables."""
    appmod = _appmod()
    should_close = False
    if conn is None:
        conn = appmod.db()
        should_close = True
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS project_settings(
                project TEXT PRIMARY KEY,
                install_command TEXT DEFAULT '',
                run_command TEXT DEFAULT '',
                build_command TEXT DEFAULT '',
                test_command TEXT DEFAULT '',
                preferred_port INTEGER,
                default_provider TEXT DEFAULT '',
                default_model TEXT DEFAULT '',
                updated TEXT DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS terminal_commands(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project TEXT NOT NULL,
                actor TEXT NOT NULL DEFAULT 'user',
                command TEXT NOT NULL,
                cwd TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'running',
                exit_code INTEGER,
                output TEXT DEFAULT '',
                pid INTEGER,
                started TEXT,
                completed TEXT
            )"""
        )
    finally:
        if should_close:
            conn.close()


def _ensure_tables():
    init_project_workspace_tables()


def _resolve_workspace_root(project: str) -> Path:
    appmod = _appmod()
    with appmod.db() as c:
        row = c.execute(
            "SELECT workspace_path FROM project_workspaces WHERE project=?",
            (project,),
        ).fetchone()
    if row and row["workspace_path"]:
        root = Path(row["workspace_path"]).resolve()
    else:
        root = (appmod.ROOT / "workspaces" / project).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


# ============================================================
# PTY-based Terminal Support
# ============================================================


def _spawn_pty_process(
    cmd: list[str],
    cwd: str,
    env: dict[str, str],
    cmd_id: int,
    project: str,
    actor: str,
) -> tuple[subprocess.Popen, int, int, threading.Thread]:
    """Spawn a PTY process with real TTY support for interactive terminal experience."""
    master_fd, slave_fd = pty.openpty()
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdin=slave_fd,
        stdout=slave_fd,
        stderr=slave_fd,
        text=True,
    )
    pty_thread = threading.Thread(
        target=_read_pty_output,
        args=(
            master_fd,
            proc,
            cmd_id,
            project,
            actor,
        ),
        daemon=True,
    )
    pty_thread.start()
    return proc, master_fd, slave_fd, pty_thread


def _read_pty_output(
    master_fd: int,
    proc: subprocess.Popen,
    cmd_id: int,
    project: str,
    actor: str,
) -> None:
    """Read output from PTY master FD and update database continuously."""
    appmod = _appmod()
    buffer = ""
    buffer_size = 0
    MAX_BUFFER = 1_000_000  # 1MB maximum buffer per command

    try:
        while True:
            # Use select to wait for readable data (non-blocking read)
            rlist, _, _ = select.select([master_fd], [], [], 0.05)
            if master_fd not in rlist:
                # Check if process has exited even with no output
                poll_result = proc.poll()
                if poll_result is not None:
                    # Process has exited - update status and break
                    exit_code = poll_result if poll_result is not None else 0
                    # Handle negative exit codes (process killed)
                    if exit_code < 0:
                        exit_code = abs(exit_code)
                    # Redact secrets before storing
                    redacted_buffer = appmod.redact_secrets(buffer)
                    # Check if already stopped (by stop endpoint)
                    with appmod.db() as c:
                        cur_row = c.execute("SELECT status FROM terminal_commands WHERE id=?", (cmd_id,)).fetchone()
                        if cur_row and cur_row["status"] == "stopped":
                            status = "stopped"
                        else:
                            status = "completed" if exit_code == 0 else "failed"
                        c.execute(
                            "UPDATE terminal_commands SET status=?, exit_code=?, output=?, completed=? WHERE id=? AND project=?",
                            (status, exit_code, redacted_buffer, appmod.now(), cmd_id, project),
                        )
                    break
                continue

            try:
                chunk = os.read(master_fd, 4096)
                if not chunk:
                    # PTY closed - process has exited, update status
                    exit_code = proc.poll() or 0
                    if exit_code < 0:
                        exit_code = abs(exit_code)
                    # Redact secrets before storing
                    redacted_buffer = appmod.redact_secrets(buffer)
                    with appmod.db() as c:
                        cur_row = c.execute("SELECT status FROM terminal_commands WHERE id=?", (cmd_id,)).fetchone()
                        if cur_row and cur_row["status"] == "stopped":
                            status = "stopped"
                        else:
                            status = "completed" if exit_code == 0 else "failed"
                        c.execute(
                            "UPDATE terminal_commands SET status=?, exit_code=?, output=?, completed=? WHERE id=? AND project=?",
                            (status, exit_code, redacted_buffer, appmod.now(), cmd_id, project),
                        )
                    break
            except OSError:
                # Process likely terminated, check and update status
                exit_code = proc.poll() or 0
                if exit_code < 0:
                    exit_code = abs(exit_code)
                # Redact secrets before storing
                redacted_buffer = appmod.redact_secrets(buffer)
                with appmod.db() as c:
                    cur_row = c.execute("SELECT status FROM terminal_commands WHERE id=?", (cmd_id,)).fetchone()
                    if cur_row and cur_row["status"] == "stopped":
                        status = "stopped"
                    else:
                        status = "completed" if exit_code == 0 else "failed"
                    c.execute(
                        "UPDATE terminal_commands SET status=?, exit_code=?, output=?, completed=? WHERE id=? AND project=?",
                        (status, exit_code, redacted_buffer, appmod.now(), cmd_id, project),
                    )
                break

            # Parse raw output line by line
            chunk_str = chunk.decode("utf-8", errors="replace")
            for char in chunk_str:
                buffer += char
                buffer_size += 1

                # Write redacted output to database immediately
                with appmod.db() as c:
                    c.execute(
                        "UPDATE terminal_commands SET output=? WHERE id=? AND project=?",
                        (appmod.redact_secrets(buffer), cmd_id, project),
                    )

                # Auto-flush if buffer gets large
                if buffer_size > 8192:
                    buffer = ""
                    buffer_size = 0
                if buffer_size >= MAX_BUFFER:
                    break

            if buffer_size >= MAX_BUFFER:
                buffer = ""
                buffer_size = 0

            # After processing output, check if process has exited
            poll_result = proc.poll()
            if poll_result is not None:
                exit_code = poll_result if poll_result is not None else 0
                if exit_code < 0:
                    exit_code = abs(exit_code)
                redacted_buffer = appmod.redact_secrets(buffer)
                with appmod.db() as c:
                    cur_row = c.execute("SELECT status FROM terminal_commands WHERE id=?", (cmd_id,)).fetchone()
                    if cur_row and cur_row["status"] == "stopped":
                        status = "stopped"
                    else:
                        status = "completed" if exit_code == 0 else "failed"
                    c.execute(
                        "UPDATE terminal_commands SET status=?, exit_code=?, output=?, completed=? WHERE id=? AND project=?",
                        (status, exit_code, redacted_buffer, appmod.now(), cmd_id, project),
                    )
                break
    except Exception as e:
        # Error reading from terminal
        with appmod.db() as c:
            c.execute(
                "UPDATE terminal_commands SET output=?, status=?, exit_code=?, completed=? WHERE id=? AND project=?",
                (appmod.redact_secrets(buffer + f"\n[Terminal error: {e}]"),
                 "failed",
                 -1,
                 appmod.now(),
                 cmd_id,
                 project),
            )
    finally:
        # Make sure we close resources
        try:
            os.close(master_fd)
        except:
            pass


def _cleanup_pty_process(cmd_id: int) -> None:
    """Clean up PTY resources for a finished command."""
    with _PTY_LOCK:
        entry = _RUNNING_PTY.pop(cmd_id, None)
    if entry:
        proc, master_fd, slave_fd, _ = entry
        try:
            # Terminate process nicely
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            try:
                proc.kill()
            except:
                pass
        try:
            os.close(master_fd)
            os.close(slave_fd)
        except:
            pass


def _safe_workspace_path(workspace_root: Path, rel_path: str) -> tuple[bool, Path | str]:
    rel = (rel_path or "").strip().lstrip("/")
    if not rel:
        return False, "File path required"
    try:
        root_resolved = workspace_root.resolve()
        target = (root_resolved / rel).resolve()
        target.relative_to(root_resolved)
        return True, target
    except Exception:
        return False, "Path outside workspace boundary"


def _is_protected_env_file(path_str: str) -> bool:
    name = Path(path_str).name.lower()
    if name in (".env.example", ".env.sample", ".env.template"):
        return False
    return name == ".env" or name.startswith(".env.") or name.endswith(".env")


def _is_pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(int(pid), 0)
        return True
    except (ProcessLookupError, PermissionError, OSError, ValueError):
        return False


def _list_workspace_files(workspace_root: Path, limit: int = 80) -> list[str]:
    skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
    items: list[str] = []
    if not workspace_root.exists():
        return items
    for root, dirs, files in os.walk(workspace_root):
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs)
        for fn in sorted(files):
            p = Path(root) / fn
            try:
                items.append(str(p.relative_to(workspace_root)))
            except ValueError:
                continue
            if len(items) >= limit:
                return items
    return items


def _build_safe_env() -> dict[str, str]:
    safe_env: dict[str, str] = {}
    for k, v in os.environ.items():
        ku = k.upper()
        if any(s in ku for s in _SECRET_ENV_SUBSTRINGS):
            continue
        safe_env[k] = v
    safe_env["PYTHONUNBUFFERED"] = "1"
    safe_env.setdefault("TERM", "xterm-256color")
    return safe_env


def _validate_terminal_command(cmd: str) -> tuple[bool, str]:
    cleaned = (cmd or "").strip()
    if not cleaned:
        return False, "Command required"
    if "\x00" in cleaned:
        return False, "Invalid control character in command"
    if len(cleaned) > 2000:
        return False, "Command too long (max 2000 chars)"
    for pat in _BLOCKED_CMD_PATTERNS:
        if re.search(pat, cleaned, flags=re.IGNORECASE):
            return False, "Blocked potentially destructive host command"
    return True, cleaned


def _emit_event_safe(project: str, agent_id: str, event_type: str, payload: dict):
    appmod = _appmod()
    try:
        with appmod.db() as c:
            c.execute(
                """INSERT INTO agent_events(project, agent_id, event_type, payload, created)
                   VALUES(?,?,?,?,?)""",
                (project, agent_id, event_type, json.dumps(payload), appmod.now()),
            )
    except Exception:
        pass


# ============================================================
# Overview Endpoint
# ============================================================

@project_workspace.get("/api/workspace/overview")
def api_workspace_overview():
    appmod = _appmod()
    _ensure_tables()
    project = request.args.get("project", "General").strip() or "General"
    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)
    files_list = _list_workspace_files(workspace_root, limit=120)

    with appmod.db() as c:
        proj_row = c.execute("SELECT * FROM projects WHERE name=?", (project,)).fetchone()
        ws_row = c.execute("SELECT * FROM project_workspaces WHERE project=?", (project,)).fetchone()
        settings_row = c.execute("SELECT * FROM project_settings WHERE project=?", (project,)).fetchone()
        tasks = [
            dict(r)
            for r in c.execute(
                "SELECT * FROM tasks WHERE project=? ORDER BY id DESC LIMIT 100",
                (project,),
            )
        ]
        invited_agents = [
            dict(r)
            for r in c.execute(
                """SELECT a.* FROM agents a
                   JOIN project_agents pa ON pa.agent_id = a.id
                   WHERE pa.project=? ORDER BY a.id""",
                (project,),
            )
        ]
        events = [
            dict(r)
            for r in c.execute(
                "SELECT * FROM agent_events WHERE project=? ORDER BY id DESC LIMIT 15",
                (project,),
            )
        ]
        timeline = [
            dict(r)
            for r in c.execute(
                "SELECT * FROM timeline WHERE project=? ORDER BY id DESC LIMIT 10",
                (project,),
            )
        ]
        last_cmd = c.execute(
            "SELECT id, actor, command, status, exit_code, started, completed FROM terminal_commands WHERE project=? ORDER BY id DESC LIMIT 1",
            (project,),
        ).fetchone()
        running_execs = [
            dict(r)
            for r in c.execute(
                "SELECT * FROM task_executions WHERE project=? AND status='running' ORDER BY id DESC",
                (project,),
            )
        ]

    for ev in events:
        try:
            ev["payload"] = json.loads(ev["payload"] or "{}")
        except Exception:
            ev["payload"] = {}

    ws_dict = (
        dict(ws_row)
        if ws_row
        else {
            "project": project,
            "workspace_path": str(workspace_root),
            "preview_port": None,
            "preview_pid": None,
            "preview_url": None,
            "project_type": None,
            "preview_command": None,
        }
    )
    preview_alive = _is_pid_alive(ws_dict.get("preview_pid"))
    if ws_dict.get("preview_pid") and not preview_alive:
        ws_dict["preview_url"] = None
        ws_dict["preview_port"] = None
        ws_dict["preview_pid"] = None
    ws_dict["preview_running"] = preview_alive
    ws_dict["configured"] = bool(ws_row)

    real_tasks = [t for t in tasks if not (t.get("task") or "").startswith("Project initialized:")]
    counts = {
        "total": len(real_tasks),
        "pending": sum(1 for t in real_tasks if t["status"] == "pending"),
        "running": sum(1 for t in real_tasks if t["status"] == "running"),
        "completed": sum(1 for t in real_tasks if t["status"] == "completed"),
        "failed": sum(1 for t in real_tasks if t["status"] == "failed"),
    }

    proj_info = dict(proj_row) if proj_row else {"name": project, "description": "", "archived": 0, "created": None}
    if proj_info.get("archived"):
        proj_info["status"] = "archived"
    elif counts["running"] > 0 or len(running_execs) > 0:
        proj_info["status"] = "running"
    elif counts["total"] > 0 and counts["completed"] == counts["total"]:
        proj_info["status"] = "completed"
    else:
        proj_info["status"] = "active"

    return jsonify(
        {
            "project": proj_info,
            "workspace": ws_dict,
            "settings": dict(settings_row) if settings_row else {},
            "tasks": {"counts": counts, "items": tasks[:20], "running_executions": running_execs},
            "agents": invited_agents,
            "recent_events": events,
            "recent_timeline": timeline,
            "last_terminal": dict(last_cmd) if last_cmd else None,
            "file_count": len(files_list),
            "files_sample": files_list[:25],
        }
    )


# ============================================================
# Real Workspace File Read / Write / Delete / Mkdir
# ============================================================

@project_workspace.get("/api/workspace/file")
def api_workspace_read_file():
    appmod = _appmod()
    project = request.args.get("project", "General").strip() or "General"
    rel_path = request.args.get("path", "").strip()

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)
    ok, target_or_err = _safe_workspace_path(workspace_root, rel_path)
    if not ok:
        return appmod.error_response(str(target_or_err), "VALIDATION_ERROR", status=400)

    target: Path = target_or_err  # type: ignore[assignment]
    if not target.exists() or not target.is_file():
        return appmod.error_response("File not found", "NOT_FOUND", status=404)

    rel_norm = str(target.relative_to(workspace_root))
    stat = target.stat()

    with appmod.db() as c:
        last_fc = c.execute(
            """SELECT agent_id, change_type, created FROM file_changes
               WHERE project=? AND file_path=? ORDER BY id DESC LIMIT 1""",
            (project, rel_norm),
        ).fetchone()

    last_changed_by = dict(last_fc) if last_fc else None

    if _is_protected_env_file(rel_norm):
        return jsonify(
            {
                "project": project,
                "path": rel_norm,
                "name": target.name,
                "size": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"),
                "is_protected_env": True,
                "is_binary": False,
                "content": "# Protected .env file: manage encrypted values in Project Settings -> Env Manager.\n",
                "language": "dotenv",
                "last_changed_by": last_changed_by,
            }
        )

    if stat.st_size > _MAX_READ_BYTES:
        return jsonify(
            {
                "project": project,
                "path": rel_norm,
                "name": target.name,
                "size": stat.st_size,
                "is_binary": True,
                "too_large": True,
                "content": "",
                "last_changed_by": last_changed_by,
            }
        )

    raw_bytes = target.read_bytes()
    if b"\x00" in raw_bytes[:4096]:
        return jsonify(
            {
                "project": project,
                "path": rel_norm,
                "name": target.name,
                "size": stat.st_size,
                "is_binary": True,
                "content": "",
                "last_changed_by": last_changed_by,
            }
        )

    content = raw_bytes.decode("utf-8", errors="replace")
    lang = mimetypes.guess_type(target.name)[0] or "text"
    if lang.startswith("text/"):
        lang = lang[5:]

    return jsonify(
        {
            "project": project,
            "path": rel_norm,
            "name": target.name,
            "size": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"),
            "is_binary": False,
            "is_protected_env": False,
            "content": content,
            "language": lang,
            "last_changed_by": last_changed_by,
        }
    )


@project_workspace.post("/api/workspace/file")
@project_workspace.put("/api/workspace/file")
def api_workspace_write_file():
    appmod = _appmod()
    data = request.json or {}
    project = (data.get("project") or request.args.get("project") or "General").strip() or "General"
    rel_path = (data.get("path") or "").strip()
    content = data.get("content")
    actor = (data.get("actor") or "user").strip() or "user"

    if content is None:
        return appmod.error_response("File content required", "VALIDATION_ERROR", status=400)

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)
    ok, target_or_err = _safe_workspace_path(workspace_root, rel_path)
    if not ok:
        return appmod.error_response(str(target_or_err), "VALIDATION_ERROR", status=400)

    target: Path = target_or_err  # type: ignore[assignment]
    rel_norm = str(target.relative_to(workspace_root))
    if _is_protected_env_file(rel_norm):
        return appmod.error_response(
            "Direct editing of .env files via file editor is blocked; use Project Settings -> Env Manager",
            "FORBIDDEN",
            status=403,
        )

    existed = target.exists()
    old_content = ""
    if existed and target.is_file():
        try:
            old_content = target.read_text(encoding="utf-8", errors="replace")
        except Exception:
            old_content = ""

    target.parent.mkdir(parents=True, exist_ok=True)
    text_content = str(content)
    target.write_text(text_content, encoding="utf-8")

    change_type = "modified" if existed else "created"
    lang = Path(rel_norm).suffix.lstrip(".") or "text"
    redacted_before = appmod.redact_secrets(old_content)
    redacted_after = appmod.redact_secrets(text_content)

    with appmod.db() as c:
        c.execute(
            """INSERT INTO file_changes
               (project, agent_id, file_path, change_type, content_before, content_after, diff, language, created)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (project, actor, rel_norm, change_type, redacted_before, redacted_after, "", lang, appmod.now()),
        )

    _emit_event_safe(
        project,
        actor,
        "file_modified" if existed else "file_created",
        {"file_path": rel_norm, "language": lang},
    )

    return jsonify(
        {
            "ok": True,
            "project": project,
            "path": rel_norm,
            "change_type": change_type,
            "size": target.stat().st_size,
        }
    )


@project_workspace.delete("/api/workspace/file")
def api_workspace_delete_file():
    appmod = _appmod()
    project = request.args.get("project", "General").strip() or "General"
    rel_path = request.args.get("path", "").strip()

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)
    ok, target_or_err = _safe_workspace_path(workspace_root, rel_path)
    if not ok:
        return appmod.error_response(str(target_or_err), "VALIDATION_ERROR", status=400)

    target: Path = target_or_err  # type: ignore[assignment]
    if not target.exists():
        return appmod.error_response("File not found", "NOT_FOUND", status=404)
    if target.is_dir():
        return appmod.error_response("Cannot delete directory via file endpoint", "VALIDATION_ERROR", status=400)

    rel_norm = str(target.relative_to(workspace_root))
    old_content = ""
    try:
        old_content = appmod.redact_secrets(target.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        pass
    target.unlink()

    with appmod.db() as c:
        c.execute(
            """INSERT INTO file_changes
               (project, agent_id, file_path, change_type, content_before, content_after, diff, language, created)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (project, "user", rel_norm, "deleted", old_content, "", "", "text", appmod.now()),
        )
    _emit_event_safe(project, "user", "file_deleted", {"file_path": rel_norm})
    return jsonify({"ok": True, "project": project, "path": rel_norm})


@project_workspace.post("/api/workspace/mkdir")
def api_workspace_mkdir():
    appmod = _appmod()
    data = request.json or {}
    project = (data.get("project") or "General").strip() or "General"
    rel_path = (data.get("path") or "").strip()

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)
    ok, target_or_err = _safe_workspace_path(workspace_root, rel_path)
    if not ok:
        return appmod.error_response(str(target_or_err), "VALIDATION_ERROR", status=400)

    target: Path = target_or_err  # type: ignore[assignment]
    target.mkdir(parents=True, exist_ok=True)
    return jsonify({"ok": True, "project": project, "path": str(target.relative_to(workspace_root))})


# ============================================================
# Project-Scoped Live Terminal (Sandboxed to workspaces/<project>)
# ============================================================

def _monitor_terminal_process(cmd_id: int, project: str, actor: str, command: str, proc: subprocess.Popen, timeout_sec: int):
    appmod = _appmod()
    chunks: list[str] = []
    total_len = 0

    def _reader():
        nonlocal total_len
        assert proc.stdout is not None
        for line in iter(proc.stdout.readline, ""):
            redacted = appmod.redact_secrets(line)
            if total_len < _MAX_OUTPUT_CHARS:
                chunks.append(redacted)
                total_len += len(redacted)
                try:
                    with appmod.db() as c:
                        c.execute(
                            "UPDATE terminal_commands SET output=? WHERE id=? AND project=?",
                            ("".join(chunks), cmd_id, project),
                        )
                except Exception:
                    pass

    reader_thread = threading.Thread(target=_reader, daemon=True)
    reader_thread.start()

    timed_out = False
    try:
        exit_code = proc.wait(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            proc.kill()
        exit_code = -1

    reader_thread.join(timeout=2)
    final_output = "".join(chunks)
    if timed_out:
        final_output += f"\n[Timed out after {timeout_sec}s]"

    with _PROC_LOCK:
        _RUNNING_PROCS.pop(cmd_id, None)

    with appmod.db() as c:
        cur_row = c.execute("SELECT status FROM terminal_commands WHERE id=?", (cmd_id,)).fetchone()
        if cur_row and cur_row["status"] == "stopped":
            status = "stopped"
        elif timed_out:
            status = "timeout"
        elif exit_code == 0:
            status = "completed"
        else:
            status = "failed"

        c.execute(
            """UPDATE terminal_commands
               SET status=?, exit_code=?, output=?, completed=?
               WHERE id=? AND project=?""",
            (status, exit_code, final_output, appmod.now(), cmd_id, project),
        )

    _emit_event_safe(
        project,
        actor,
        "command_completed",
        {"command_id": cmd_id, "command": command[:120], "status": status, "exit_code": exit_code},
    )


@project_workspace.get("/api/workspace/terminal")
def api_workspace_terminal_list():
    appmod = _appmod()
    _ensure_tables()
    project = request.args.get("project", "General").strip() or "General"
    limit = min(max(int(request.args.get("limit", 40)), 1), 100)

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)
    with appmod.db() as c:
        rows = [
            dict(r)
            for r in c.execute(
                """SELECT * FROM terminal_commands
                   WHERE project=? ORDER BY id DESC LIMIT ?""",
                (project, limit),
            )
        ]

    # Mark stale running rows if process is no longer alive in this server process
    with _PROC_LOCK:
        alive_ids = {cid for cid, p in _RUNNING_PROCS.items() if p.poll() is None}
    for r in rows:
        if r["status"] == "running" and r["id"] not in alive_ids:
            r["status"] = "stopped"

    return jsonify(
        {
            "project": project,
            "workspace_path": str(workspace_root),
            "commands": list(reversed(rows)),
        }
    )


@project_workspace.post("/api/workspace/terminal/run")
def api_workspace_terminal_run():
    appmod = _appmod()
    _ensure_tables()
    data = request.json or {}
    project = (data.get("project") or request.args.get("project") or "General").strip() or "General"
    raw_cmd = data.get("command", "")
    actor = (data.get("actor") or "user").strip() or "user"
    timeout_sec = min(max(int(data.get("timeout_sec", 60)), 5), 180)

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    ok_cmd, cmd_or_err = _validate_terminal_command(raw_cmd)
    if not ok_cmd:
        return appmod.error_response(cmd_or_err, "VALIDATION_ERROR", status=400)

    workspace_root = _resolve_workspace_root(project)
    started_at = appmod.now()

    with appmod.db() as c:
        cur = c.execute(
            """INSERT INTO terminal_commands(project, actor, command, cwd, status, output, started)
               VALUES(?,?,?,?,?,?,?)""",
            (project, actor, cmd_or_err, str(workspace_root), "running", "", started_at),
        )
        cmd_id = cur.lastrowid

    try:
        # Spawn PTY process for true interactive terminal support
        master_fd, slave_fd = pty.openpty()
        proc = subprocess.Popen(
            ["bash", "-lc", cmd_or_err],
            cwd=str(workspace_root),
            env=_build_safe_env(),
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            text=True,
            start_new_session=True,
        )
    except Exception as e:
        with appmod.db() as c:
            c.execute(
                "UPDATE terminal_commands SET status='failed', exit_code=-1, output=?, completed=? WHERE id=?",
                (str(e), appmod.now(), cmd_id),
            )
        return appmod.error_response(f"Failed to start command: {str(e)}", "INTERNAL_ERROR", status=500)

    with appmod.db() as c:
        c.execute("UPDATE terminal_commands SET pid=? WHERE id=?", (proc.pid, cmd_id))

    with _PROC_LOCK:
        _RUNNING_PROCS[cmd_id] = proc

    _emit_event_safe(
        project,
        actor,
        "command_started",
        {"command_id": cmd_id, "command": cmd_or_err[:120]},
    )

    # Start PTY monitoring thread for continuous output
    pty_thread = threading.Thread(
        target=_monitor_pty_process,
        args=(master_fd, cmd_id, project, proc),
        daemon=True,
    )
    pty_thread.start()

    # Store PTY info with process
    with _PTY_LOCK:
        _RUNNING_PTY[cmd_id] = (master_fd, slave_fd, proc, pty_thread)

    return (
        jsonify(
            {
                "ok": True,
                "command": {
                    "id": cmd_id,
                    "project": project,
                    "actor": actor,
                    "command": cmd_or_err,
                    "cwd": str(workspace_root),
                    "status": "running",
                    "pid": proc.pid,
                    "started": started_at,
                },
            }
        ),
        202,
    )


# ============================================================
# Native PTY Endpoint API (For chat-based CLI agent terminal)
# ============================================================

# Session ID counter for PTY sessions
_PTY_SESSION_COUNTER = 10000

# PTY Sessions: session_id -> {master_fd, slave_fd, proc, thread, project, start_time, cols, rows}
_PTY_SESSIONS: dict[int, dict] = {}


def _generate_pty_session_id() -> int:
    """Generate unique PTY session ID."""
    global _PTY_SESSION_COUNTER
    _PTY_SESSION_COUNTER += 1
    return _PTY_SESSION_COUNTER


@project_workspace.get("/api/workspace/pty/sessions")
def api_workspace_pty_sessions():
    """List or create PTY sessions for the current project."""
    appmod = _appmod()
    _ensure_tables()
    project = request.args.get("project", "General").strip() or "General"

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)

    # Return existing live sessions
    live_sessions = []
    for sid, sess in _PTY_SESSIONS.items():
        if sess.get("project") == project and sess["proc"].poll() is None:
            live_sessions.append({
                "session_id": sid,
                "project": sess["project"],
                "start_time": sess["start_time"],
                "cols": sess.get("cols", 80),
                "rows": sess.get("rows", 24),
                "alive": True,
            })

    return jsonify({
        "project": project,
        "workspace_path": str(workspace_root),
        "sessions": live_sessions,
    })


@project_workspace.post("/api/workspace/pty/sessions")
def api_workspace_pty_create_session():
    """Create a new PTY session."""
    appmod = _appmod()
    _ensure_tables()
    data = request.json or {}
    project = (data.get("project") or "General").strip() or "General"

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    cols = min(max(int(data.get("cols", 80)), 20), 300)
    rows = min(max(int(data.get("rows", 24)), 10), 100)
    timeout_sec = min(max(int(data.get("timeout_sec", 0)), 0), 3600)

    workspace_root = _resolve_workspace_root(project)
    start_time = appmod.now()

    try:
        master_fd, slave_fd = pty.openpty()

        # Build environment for PTY process
        safe_env = _build_safe_env()
        safe_env["TERM"] = "xterm-256color"
        safe_env["COLUMNS"] = str(cols)
        safe_env["LINES"] = str(rows)

        # Start bash as the shell
        proc = subprocess.Popen(
            ["bash"],
            cwd=str(workspace_root),
            env=safe_env,
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
        )

        session_id = _generate_pty_session_id()

        # Start PTY output monitor
        pty_thread = threading.Thread(
            target=_monitor_pty_output_stream,
            args=(master_fd, session_id, project, proc),
            daemon=True,
        )
        pty_thread.start()

        _PTY_SESSIONS[session_id] = {
            "master_fd": master_fd,
            "slave_fd": slave_fd,
            "proc": proc,
            "thread": pty_thread,
            "project": project,
            "start_time": start_time,
            "cols": cols,
            "rows": rows,
            "timeout_sec": timeout_sec,
            "start_time_raw": start_time,
        }

        return jsonify({
            "ok": True,
            "session": {
                "session_id": session_id,
                "project": project,
                "workspace_path": str(workspace_root),
                "cols": cols,
                "rows": rows,
                "start_time": start_time,
                "alive": True,
            },
        }), 201

    except Exception as e:
        return appmod.error_response(f"Failed to create PTY session: {str(e)}", "INTERNAL_ERROR", status=500)


def _monitor_pty_output_stream(master_fd: int, session_id: int, project: str, proc: subprocess.Popen):
    """Monitor PTY output and write to database for streaming."""
    appmod = _appmod()
    buffer = ""
    buffer_size = 0
    MAX_BUFFER = 5_000_000

    try:
        while True:
            rlist, _, _ = select.select([master_fd], [], [], 0.1)
            if master_fd not in rlist:
                continue

            try:
                chunk = os.read(master_fd, 4096)
                if not chunk:
                    break
            except OSError:
                break

            chunk_str = chunk.decode("utf-8", errors="replace")
            for char in chunk_str:
                buffer += char
                buffer_size += 1

            if buffer and session_id in _PTY_SESSIONS:
                with appmod.db() as c:
                    c.execute(
                        "UPDATE terminal_commands SET output=? WHERE id=? AND project=?",
                        (buffer, session_id, project)
                    )

            if buffer_size > 10000:
                buffer = ""
                buffer_size = 0
            if buffer_size >= MAX_BUFFER:
                buffer = ""
                buffer_size = 0

    except Exception:
        pass
    finally:
        try:
            os.close(master_fd)
        except:
            pass


@project_workspace.get("/api/workspace/pty/<int:session_id>/stream")
def api_workspace_pty_stream(session_id: int):
    """Stream PTY output via SSE."""
    appmod = _appmod()
    _ensure_tables()
    project = request.args.get("project", "General").strip() or "General"

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    with _PTY_LOCK:
        sess = _PTY_SESSIONS.get(session_id)

    if not sess or sess.get("project") != project:
        return appmod.error_response("Session not found", "NOT_FOUND", status=404)

    if sess["proc"].poll() is not None:
        return appmod.error_response("Session has exited", "GONE", status=410)

    def generate():
        # Send SSE comment to keep connection alive and notify client
        yield ": connected\n\n"
        last_output = ""
        while True:
            with _PTY_LOCK:
                if session_id not in _PTY_SESSIONS:
                    break
                current_sess = _PTY_SESSIONS[session_id]
                if current_sess["proc"].poll() is not None:
                    exit_code = current_sess["proc"].returncode
                    yield f"event: exit\n"
                    yield f"data: {json.dumps({'exit_code': exit_code})}\n\n"
                    break

            with appmod.db() as c:
                row = c.execute(
                    "SELECT output FROM terminal_commands WHERE id=? AND project=?",
                    (session_id, project)
                ).fetchone()
                if row and row["output"] != last_output:
                    new_output = row["output"][len(last_output):]
                    last_output = row["output"]
                    yield f"event: output\n"
                    yield f"data: {json.dumps({'data': new_output})}\n\n"

            time.sleep(0.1)

    return Response(generate(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@project_workspace.post("/api/workspace/pty/<int:session_id>/input")
def api_workspace_pty_input(session_id: int):
    """Send input to a PTY session."""
    appmod = _appmod()
    _ensure_tables()
    data = request.json or {}
    project = (data.get("project") or "General").strip() or "General"
    input_data = data.get("data", "") or data.get("input", "")

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    with _PTY_LOCK:
        sess = _PTY_SESSIONS.get(session_id)

    if not sess or sess.get("project") != project:
        return appmod.error_response("Session not found", "NOT_FOUND", status=404)

    try:
        os.write(sess["master_fd"], input_data.encode())
        return jsonify({"ok": True})
    except Exception as e:
        return appmod.error_response(f"Failed to write input: {str(e)}", "INTERNAL_ERROR", status=500)


@project_workspace.post("/api/workspace/pty/<int:session_id>/resize")
def api_workspace_pty_resize(session_id: int):
    """Resize a PTY session."""
    appmod = _appmod()
    _ensure_tables()
    data = request.json or {}
    project = (data.get("project") or "General").strip() or "General"
    cols = min(max(int(data.get("cols", 80)), 20), 300)
    rows = min(max(int(data.get("rows", 24)), 10), 100)

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    with _PTY_LOCK:
        sess = _PTY_SESSIONS.get(session_id)

    if not sess or sess.get("project") != project:
        return appmod.error_response("Session not found", "NOT_FOUND", status=404)

    try:
        winsize = struct.pack("HHHH", rows, cols, 0, 0)
        fcntl.ioctl(sess["master_fd"], termios.TIOCSWINSZ, winsize)
        sess["cols"] = cols
        sess["rows"] = rows
        return jsonify({"ok": True})
    except Exception as e:
        return appmod.error_response(f"Failed to resize: {str(e)}", "INTERNAL_ERROR", status=500)


@project_workspace.delete("/api/workspace/pty/<int:session_id>")
def api_workspace_pty_kill(session_id: int):
    """Kill a PTY session."""
    appmod = _appmod()
    _ensure_tables()
    project = request.args.get("project", "General").strip() or "General"

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    with _PTY_LOCK:
        sess = _PTY_SESSIONS.pop(session_id, None)

    if not sess:
        return appmod.error_response("Session not found", "NOT_FOUND", status=404)

    try:
        proc = sess["proc"]
        if proc.poll() is None:
            try:
                pgid = os.getpgid(proc.pid)
                os.killpg(pgid, signal.SIGKILL)
            except:
                proc.kill()
        os.close(sess["master_fd"])
        os.close(sess["slave_fd"])
    except:
        pass

    return jsonify({"ok": True, "id": session_id, "status": "terminated"})


@project_workspace.get("/api/workspace/terminal/output")
def api_workspace_terminal_output():
    appmod = _appmod()
    _ensure_tables()
    project = request.args.get("project", "General").strip() or "General"
    cmd_id = request.args.get("id", type=int)

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)
    if not cmd_id:
        return appmod.error_response("Command id required", "VALIDATION_ERROR", status=400)

    with appmod.db() as c:
        row = c.execute(
            "SELECT * FROM terminal_commands WHERE id=? AND project=?",
            (cmd_id, project),
        ).fetchone()
    if not row:
        return appmod.error_response("Command record not found", "NOT_FOUND", status=404)
    return jsonify({"command": dict(row)})


@project_workspace.post("/api/workspace/terminal/<int:cmd_id>/input")
def api_workspace_terminal_input(cmd_id: int):
    appmod = _appmod()
    _ensure_tables()
    data = request.json or {}
    project = (request.args.get("project") or data.get("project") or "General").strip() or "General"
    input_str = data.get("input", "")

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    with _PTY_LOCK:
        entry = _RUNNING_PTY.get(cmd_id)

    if not entry:
        return appmod.error_response("Active terminal session not found", "NOT_FOUND", status=404)

    _, master_fd, _, _ = entry
    try:
        os.write(master_fd, input_str.encode())
        return jsonify({"ok": True})
    except Exception as e:
        return appmod.error_response(f"Failed to write to terminal: {str(e)}", "INTERNAL_ERROR", status=500)


@project_workspace.post("/api/workspace/terminal/<int:cmd_id>/stop")
def api_workspace_terminal_stop(cmd_id: int):
    appmod = _appmod()
    _ensure_tables()
    project = (request.args.get("project") or (request.json or {}).get("project") or "General").strip() or "General"

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    # First clean up PTY if it exists
    _cleanup_pty_process(cmd_id)

    with appmod.db() as c:
        row = c.execute(
            "SELECT * FROM terminal_commands WHERE id=? AND project=?",
            (cmd_id, project),
        ).fetchone()
        if not row:
            return appmod.error_response("Command record not found", "NOT_FOUND", status=404)
        c.execute(
            "UPDATE terminal_commands SET status='stopped', completed=? WHERE id=? AND project=?",
            (appmod.now(), cmd_id, project),
        )

    with _PROC_LOCK:
        proc = _RUNNING_PROCS.get(cmd_id)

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

    _emit_event_safe(project, "user", "command_stopped", {"command_id": cmd_id})
    return jsonify({"ok": True, "id": cmd_id, "status": "stopped"})


# ============================================================
# Project-Scoped Context-Aware AI Team Chat
# ============================================================

@project_workspace.post("/api/workspace/chat")
def api_workspace_chat():
    appmod = _appmod()
    data = request.json or {}
    project = (data.get("project") or "General").strip() or "General"
    message = (data.get("message") or "").strip()
    agent_id = (data.get("agent_id") or "").strip()
    sender = (data.get("sender") or "Owner").strip() or "Owner"
    create_task = bool(data.get("create_task", False))
    dispatch_task = bool(data.get("dispatch_task", False))

    if not message:
        return appmod.error_response("Empty message", "VALIDATION_ERROR", status=400)

    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)

    target_agent = None
    if agent_id:
        with appmod.db() as c:
            target_agent = c.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not target_agent:
            return appmod.error_response("Agent not found", "NOT_FOUND", status=404)
        if not target_agent["enabled"]:
            return appmod.error_response("Agent is disabled", "VALIDATION_ERROR", status=400)

    with appmod.db() as c:
        c.execute(
            "INSERT INTO chat(project, sender, message, created) VALUES(?,?,?,?)",
            (project, sender, message, appmod.now()),
        )
        proj_row = c.execute("SELECT * FROM projects WHERE name=?", (project,)).fetchone()
        recent_tasks = [
            dict(r)
            for r in c.execute(
                "SELECT id, task, status FROM tasks WHERE project=? ORDER BY id DESC LIMIT 8",
                (project,),
            )
        ]
        recent_chat = [
            dict(r)
            for r in c.execute(
                "SELECT sender, message FROM chat WHERE project=? ORDER BY id DESC LIMIT 10",
                (project,),
            )
        ]

    task_id = None
    dispatched = False
    if create_task or dispatch_task:
        with appmod.db() as c:
            cur = c.execute(
                "INSERT INTO tasks(project, task, status, created) VALUES(?,?,?,?)",
                (project, message, "pending", appmod.now()),
            )
            task_id = cur.lastrowid
        appmod.log_event(project, "Task created from workspace chat", message[:140])

        if dispatch_task and target_agent:
            from task_runner import get_runner
            runner = get_runner()
            dispatched = runner.submit_task(task_id, project, target_agent["id"])

    agent_reply = None
    warning = None

    if target_agent:
        from providers import CompletionRequest, complete_with_provider, get_agent_provider

        assignment = get_agent_provider(target_agent["id"])
        if not assignment:
            warning = f"{target_agent['name']} has no provider assigned. Configure in Project Settings or Agent Config."
            with appmod.db() as c:
                c.execute(
                    "INSERT INTO chat(project, sender, message, created) VALUES(?,?,?,?)",
                    (project, target_agent["name"], f"[No provider assigned] {warning}", appmod.now()),
                )
        else:
            files_list = _list_workspace_files(workspace_root, limit=60)
            history_text = "\n".join(
                f"{m['sender']}: {appmod.redact_secrets(m['message'])}"
                for m in reversed(recent_chat)
            )
            tasks_text = "\n".join(
                f"- #{t['id']} [{t['status']}]: {t['task'][:120]}"
                for t in recent_tasks
            ) or "(none)"

            sys_prompt = (
                f"You are {target_agent['name']} ({target_agent['role']}) working inside the AI-TEAM project workspace.\n"
                f"Project: {project}\n"
                f"Description: {(proj_row['description'] if proj_row else '')}\n"
                f"Workspace Path: {workspace_root}\n"
                f"Respond concisely with actionable technical guidance grounded in THIS project's files and tasks. "
                f"Never request or output secret API keys or passwords."
            )
            user_prompt = (
                f"Workspace Files ({len(files_list)}):\n"
                + ("\n".join(f"- {p}" for p in files_list) if files_list else "(empty workspace)")
                + f"\n\nProject Tasks:\n{tasks_text}"
                + f"\n\nRecent Project Chat:\n{history_text}"
                + f"\n\nNew Message from {sender}:\n{message}"
            )

            req_obj = CompletionRequest(
                prompt=user_prompt,
                model=assignment.get("model") or target_agent["model"] or "",
                temperature=float(target_agent["temperature"] or 0.7),
                max_tokens=min(int(target_agent["max_tokens"] or 2048), 4096),
                system_prompt=sys_prompt,
            )
            result = complete_with_provider(assignment["provider_id"], req_obj)
            if result.success and result.content:
                agent_reply = appmod.redact_secrets(result.content.strip())
                with appmod.db() as c:
                    c.execute(
                        "INSERT INTO chat(project, sender, message, created) VALUES(?,?,?,?)",
                        (project, target_agent["name"], agent_reply, appmod.now()),
                    )
            else:
                warning = f"Provider call failed: {result.error or 'unknown error'}"
                with appmod.db() as c:
                    c.execute(
                        "INSERT INTO chat(project, sender, message, created) VALUES(?,?,?,?)",
                        (
                            project,
                            target_agent["name"],
                            f"[Provider unavailable] {result.error or 'Unable to generate reply'}"
                            + (f" — Task #{task_id} queued." if task_id else ""),
                            appmod.now(),
                        ),
                    )

    return jsonify(
        {
            "ok": True,
            "project": project,
            "task_id": task_id,
            "dispatched": dispatched,
            "agent_reply": agent_reply,
            "warning": warning,
        }
    )


# ============================================================
# Project Settings, Commands, Preview Restart, and Git Info
# ============================================================

@project_workspace.get("/api/workspace/settings")
def api_workspace_settings_get():
    appmod = _appmod()
    _ensure_tables()
    project = request.args.get("project", "General").strip() or "General"
    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)
    with appmod.db() as c:
        proj_row = c.execute("SELECT * FROM projects WHERE name=?", (project,)).fetchone()
        ws_row = c.execute("SELECT * FROM project_workspaces WHERE project=?", (project,)).fetchone()
        set_row = c.execute("SELECT * FROM project_settings WHERE project=?", (project,)).fetchone()

    ws = dict(ws_row) if ws_row else {
        "project": project,
        "workspace_path": str(workspace_root),
        "project_type": "static",
        "preview_command": "",
        "preview_port": None,
        "preview_pid": None,
        "preview_url": None,
    }
    if ws.get("preview_pid") and not _is_pid_alive(ws.get("preview_pid")):
        ws["preview_url"] = None
        ws["preview_pid"] = None

    settings = dict(set_row) if set_row else {
        "project": project,
        "install_command": "",
        "run_command": "",
        "build_command": "",
        "test_command": "",
        "preferred_port": None,
        "default_provider": "",
        "default_model": "",
        "updated": None,
    }

    return jsonify(
        {
            "project": dict(proj_row) if proj_row else {"name": project, "description": ""},
            "workspace": ws,
            "settings": settings,
        }
    )


@project_workspace.post("/api/workspace/settings")
def api_workspace_settings_save():
    appmod = _appmod()
    _ensure_tables()
    data = request.json or {}
    project = (data.get("project") or request.args.get("project") or "General").strip() or "General"
    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)
    description = data.get("description")
    project_type = (data.get("project_type") or "").strip() or None
    preview_command = (data.get("preview_command") or "").strip()
    install_command = (data.get("install_command") or "").strip()
    run_command = (data.get("run_command") or "").strip()
    build_command = (data.get("build_command") or "").strip()
    test_command = (data.get("test_command") or "").strip()
    default_provider = (data.get("default_provider") or "").strip()
    default_model = (data.get("default_model") or "").strip()
    preferred_port = data.get("preferred_port")

    if preferred_port not in (None, "", 0):
        try:
            preferred_port = int(preferred_port)
            if not 1024 <= preferred_port <= 65535:
                return appmod.error_response("Preferred port must be between 1024 and 65535", "VALIDATION_ERROR", status=400)
        except (ValueError, TypeError):
            return appmod.error_response("Invalid preferred_port", "VALIDATION_ERROR", status=400)
    else:
        preferred_port = None

    with appmod.db() as c:
        if description is not None:
            c.execute("UPDATE projects SET description=? WHERE name=?", (str(description).strip(), project))

        existing_ws = c.execute("SELECT * FROM project_workspaces WHERE project=?", (project,)).fetchone()
        if existing_ws:
            c.execute(
                """UPDATE project_workspaces
                   SET project_type=?, preview_command=?, preview_port=COALESCE(?, preview_port), updated=?
                   WHERE project=?""",
                (project_type or existing_ws["project_type"], preview_command, preferred_port, appmod.now(), project),
            )
        else:
            c.execute(
                """INSERT INTO project_workspaces(project, workspace_path, preview_command, project_type, preview_port, updated)
                   VALUES(?,?,?,?,?,?)""",
                (project, str(workspace_root), preview_command, project_type or "static", preferred_port, appmod.now()),
            )

        c.execute(
            """INSERT OR REPLACE INTO project_settings
               (project, install_command, run_command, build_command, test_command, preferred_port, default_provider, default_model, updated)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                project,
                install_command,
                run_command,
                build_command,
                test_command,
                preferred_port,
                default_provider,
                default_model,
                appmod.now(),
            ),
        )

    appmod.log_event(project, "Project settings updated", "Saved workspace commands, preview, and defaults")
    return jsonify({"ok": True, "project": project})


@project_workspace.post("/api/live-workspace/preview/restart")
def api_workspace_preview_restart():
    appmod = _appmod()
    project = request.args.get("project", "General").strip() or "General"
    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    # Call stop then start using appmod handlers
    appmod.api_live_workspace_preview_stop()
    return appmod.api_live_workspace_preview_start()


@project_workspace.get("/api/workspace/git")
def api_workspace_git():
    appmod = _appmod()
    project = request.args.get("project", "General").strip() or "General"
    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)
    git_dir = workspace_root / ".git"
    if not git_dir.exists():
        return jsonify(
            {
                "project": project,
                "initialized": False,
                "workspace_path": str(workspace_root),
                "message": "No git repository initialized inside this project workspace.",
            }
        )

    def _run_git(args):
        return subprocess.run(
            ["git", "-C", str(workspace_root), *args],
            capture_output=True,
            text=True,
            timeout=5,
        )

    branch_res = _run_git(["rev-parse", "--abbrev-ref", "HEAD"])
    status_res = _run_git(["status", "--short"])
    log_res = _run_git(["log", "-n", "5", "--oneline"])

    return jsonify(
        {
            "project": project,
            "initialized": True,
            "workspace_path": str(workspace_root),
            "branch": branch_res.stdout.strip() if branch_res.returncode == 0 else "unknown",
            "status_lines": [l for l in status_res.stdout.splitlines() if l.strip()],
            "recent_commits": [l for l in log_res.stdout.splitlines() if l.strip()],
        }
    )


@project_workspace.post("/api/workspace/git/init")
def api_workspace_git_init():
    appmod = _appmod()
    data = request.json or {}
    project = (data.get("project") or request.args.get("project") or "General").strip() or "General"
    valid, msg = appmod.validate_project_access(project)
    if not valid:
        return appmod.error_response(msg, "INVALID_PROJECT", status=400)

    workspace_root = _resolve_workspace_root(project)
    if (workspace_root / ".git").exists():
        return jsonify({"ok": True, "already_initialized": True, "project": project})

    res = subprocess.run(["git", "init", str(workspace_root)], capture_output=True, text=True, timeout=5)
    if res.returncode != 0:
        return appmod.error_response(res.stderr.strip() or "git init failed", "INTERNAL_ERROR", status=500)

    appmod.log_event(project, "Git initialized", f"Initialized git repository in {workspace_root}")
    return jsonify({"ok": True, "project": project, "message": "Git repository initialized"})
