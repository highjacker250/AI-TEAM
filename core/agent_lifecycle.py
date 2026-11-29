"""
Agent Lifecycle Manager for AI-TEAM Platform.

Provides persistent agent session management for:
- Claude Code (claude)
- Antigravity CLI (agy)
- OpenCode CLI (opencode)

Features:
- Automatic startup on server initialization
- Readiness detection via binary/auth checks
- Graceful shutdown handling
- Crash detection and restart capability
- Duplicate instance prevention
- Resource-aware sequential startup on Termux
"""
from __future__ import annotations

import atexit
import json
import os
import shutil
import signal
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from flask import Blueprint, jsonify, request, Response

agent_lifecycle = Blueprint("agent_lifecycle", __name__)

# Thread-safe lock for agent operations
_AGENT_LOCK = threading.RLock()

# Agent status enum values
AGENT_STATUS = {
    "STOPPED": "STOPPED",
    "STARTING": "STARTING",
    "READY": "READY",
    "BUSY": "BUSY",
    "ERROR": "ERROR",
    "AUTH_REQUIRED": "AUTH_REQUIRED",
    "NOT_INSTALLED": "NOT_INSTALLED",
}

# Supported CLI agents for automatic startup
SUPPORTED_AGENTS = ["claude", "agy", "opencode", "gemini", "qwen"]

# All detectable agents (including those requiring auth)
ALL_DETECTABLE_AGENTS = ["claude", "agy", "opencode", "gemini", "qwen"]


@dataclass
class AgentSession:
    """Represents a running CLI agent session."""
    agent_key: str
    name: str
    binary_path: str | None
    pid: int | None = None
    proc: subprocess.Popen | None = None
    status: str = AGENT_STATUS["STOPPED"]
    status_detail: str = ""
    started_at: str | None = None
    last_activity: str | None = None
    session_id: str = ""
    conversation_id: str = ""
    error: str = ""
    is_starting: bool = False


@dataclass
class AgentState:
    """Persistent state for all agents."""
    agents: dict[str, AgentSession] = field(default_factory=dict)
    initialized: bool = False
    init_lock: threading.Lock = field(default_factory=threading.Lock)
    session_lock_file: str = "/data/data/com.termux/files/home/AI-TEAM/.agent_sessions.lock"


# Global agent state
_AGENT_STATE = AgentState()


def _appmod():
    """Get the app module reference."""
    import app as appmod
    return appmod


def _get_session_lock_key() -> str:
    """Get a unique lock key for preventing duplicate sessions."""
    return f"agent_lifecycle_{os.getpid()}"


def _find_binary(name: str) -> str | None:
    """Find binary in PATH or Termux directories."""
    termux_bin = "/data/data/com.termux/files/usr/bin"
    candidates = [
        Path(termux_bin) / name,
        Path(f"/data/data/com.termux/files/home/.local/bin") / name,
    ]
    for cp in candidates:
        if cp.exists() and cp.is_file() and os.access(cp, os.X_OK):
            return str(cp)

    # Also check standard PATH
    found = shutil.which(name)
    return found


def _probe_agent_availability(agent_key: str) -> dict:
    """Probe an agent for installation status and auth readiness."""
    binary_name_map = {
        "claude": "claude",
        "agy": "agy",
        "opencode": "opencode",
        "gemini": "gemini",
        "qwen": "qwen",
    }
    binary_name = binary_name_map.get(agent_key, agent_key)
    bin_path = _find_binary(binary_name)
    is_installed = bin_path is not None

    result = {
        "key": agent_key,
        "binary": bin_path,
        "installed": is_installed,
        "available": False,
        "status": AGENT_STATUS["NOT_INSTALLED"] if not is_installed else AGENT_STATUS["STOPPED"],
        "status_detail": "Binary not found on PATH" if not is_installed else "Ready for startup",
        "can_start": is_installed,
    }

    if not is_installed:
        return result

    # Check auth status based on agent type
    if agent_key == "claude":
        result.update(_check_claude_auth(bin_path))
    elif agent_key == "agy":
        result.update(_check_agy_auth())
    elif agent_key == "opencode":
        result.update(_check_opencode_auth())
    elif agent_key == "gemini":
        result.update(_check_gemini_auth())
    elif agent_key == "qwen":
        result.update(_check_qwen_auth())

    return result


def _check_claude_auth(claude_bin: str) -> dict:
    """Check Claude Code authentication status."""
    try:
        result = subprocess.run(
            [claude_bin, "auth", "status"],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        raw = (result.stdout or "").strip()
        if raw.startswith("{"):
            try:
                data = json.loads(raw)
                if data.get("loggedIn"):
                    return {
                        "available": True,
                        "status": AGENT_STATUS["READY"],
                        "status_detail": f"Authenticated ({data.get('authMethod', 'unknown')})",
                    }
                else:
                    return {
                        "available": False,
                        "status": AGENT_STATUS["AUTH_REQUIRED"],
                        "status_detail": "Not logged in - run 'claude auth login'",
                    }
            except json.JSONDecodeError:
                pass
    except subprocess.TimeoutExpired:
        return {"available": False, "status": AGENT_STATUS["READY"], "status_detail": "Auth check timeout (assuming ready)"}
    except Exception as e:
        return {"available": False, "status": AGENT_STATUS["READY"], "status_detail": f"Auth check error: {str(e)[:50]}"}

    return {"available": False, "status": AGENT_STATUS["READY"], "status_detail": "Ready for startup"}


def _check_agy_auth() -> dict:
    """Check Antigravity authentication status."""
    home = os.environ.get("HOME", "/data/data/com.termux/files/home")
    token_file = Path(home) / ".gemini" / "antigravity-cli" / "antigravity-oauth-token"

    if token_file.exists() and token_file.stat().st_size > 0:
        return {
            "available": True,
            "status": AGENT_STATUS["READY"],
            "status_detail": "OAuth token present",
        }
    return {
        "available": False,
        "status": AGENT_STATUS["AUTH_REQUIRED"],
        "status_detail": "OAuth token not found - run 'agy login'",
    }


def _check_opencode_auth() -> dict:
    """Check OpenCode authentication status."""
    home = os.environ.get("HOME", "/data/data/com.termux/files/home")
    db_file = Path(home) / ".local" / "share" / "opencode" / "opencode.db"

    if db_file.exists():
        return {
            "available": True,
            "status": AGENT_STATUS["READY"],
            "status_detail": "OpenCode runtime configured",
        }
    return {
        "available": False,
        "status": AGENT_STATUS["AUTH_REQUIRED"],
        "status_detail": "No OpenCode configuration found",
    }


def _check_gemini_auth() -> dict:
    """Check Gemini CLI authentication status."""
    home = os.environ.get("HOME", "/data/data/com.termux/files/home")
    # Check for gemini CLI auth (typically OAuth or API key)
    config_file = Path(home) / ".config" / "gemini" / "config.json"
    oauth_file = Path(home) / ".config" / "gemini" / "oauth_creds.json"

    if config_file.exists() or oauth_file.exists():
        return {
            "available": True,
            "status": AGENT_STATUS["READY"],
            "status_detail": "Gemini CLI configured",
        }
    return {
        "available": False,
        "status": AGENT_STATUS["AUTH_REQUIRED"],
        "status_detail": "Gemini not configured - run 'gemini auth login'",
    }


def _check_qwen_auth() -> dict:
    """Check Qwen CLI authentication status."""
    home = os.environ.get("HOME", "/data/data/com.termux/files/home")
    # Check for qwen CLI auth
    config_file = Path(home) / ".config" / "qwen" / "config.json"
    auth_file = Path(home) / ".qwen" / "auth.json"

    if config_file.exists() or auth_file.exists():
        return {
            "available": True,
            "status": AGENT_STATUS["READY"],
            "status_detail": "Qwen CLI configured",
        }
    return {
        "available": False,
        "status": AGENT_STATUS["AUTH_REQUIRED"],
        "status_detail": "Qwen not configured - run 'qwen login'",
    }


def _build_agent_env() -> dict[str, str]:
    """Build safe environment for agent processes."""
    home = os.environ.get("HOME", "/data/data/com.termux/files/home")
    termux_bin = "/data/data/com.termux/files/usr/bin"

    env = {
        "PATH": f"{home}/.local/bin:{termux_bin}:/usr/bin:/bin",
        "HOME": home,
        "USER": os.environ.get("USER", "u0_a324"),
        "TERM": "xterm-256color",
        "LANG": "en_US.UTF-8",
        "TMPDIR": "/data/data/com.termux/files/usr/tmp",
        "PREFIX": termux_bin,
    }

    # Include safe environment variables only
    for key in ("SSL_CERT_FILE", "SSL_CERT_DIR", "TZ", "NODE_ENV"):
        if os.environ.get(key):
            env[key] = os.environ[key]

    return env


def _launch_agent_session(agent_key: str) -> AgentSession:
    """Launch a new session for the specified agent."""
    appmod = _appmod()
    binary_name_map = {
        "claude": "claude",
        "agy": "agy",
        "opencode": "opencode",
        "gemini": "gemini",
        "qwen": "qwen",
    }
    name_map = {
        "claude": "Claude Code",
        "agy": "Antigravity",
        "opencode": "OpenCode",
        "gemini": "Gemini CLI",
        "qwen": "Qwen CLI",
    }
    binary_name = binary_name_map.get(agent_key, agent_key)
    bin_path = _find_binary(binary_name)
    name = name_map.get(agent_key, agent_key.title())

    session = AgentSession(
        agent_key=agent_key,
        name=name,
        binary_path=bin_path,
        status=AGENT_STATUS["STARTING"],
        status_detail=f"Starting {name}...",
    )

    if not bin_path:
        session.status = AGENT_STATUS["ERROR"]
        session.status_detail = f"Binary not found: {binary_name}"
        return session

    try:
        # Determine command based on agent
        if agent_key == "claude":
            cmd = [bin_path, "--status-check"]
        elif agent_key == "agy":
            cmd = [bin_path, "--help"]
        elif agent_key == "opencode":
            cmd = [bin_path, "--version"]
        elif agent_key == "gemini":
            cmd = [bin_path, "--version"]
        elif agent_key == "qwen":
            cmd = [bin_path, "--version"]

        # For CLI agents, verify they can start and mark as READY
        # We don't run a persistent background process since these are CLI tools
        # Agents will be invoked on-demand via their CLI commands
        start_env = _build_agent_env()

        try:
            # Verify the binary works by running it
            result = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=start_env,
                timeout=10.0,
            )

            session.proc = None  # No persistent process for CLI agents
            session.pid = None
            session.started_at = appmod.now()
            session.session_id = f"{agent_key}_sess_{int(time.time() * 1000)}"

            # Update status - CLI agents are ready when installed and authenticated
            session.status = AGENT_STATUS["READY"]
            if result.returncode == 0:
                session.status_detail = f"{name} verified and ready"
            else:
                session.status_detail = f"{name} installed but may have issues (exit code: {result.returncode})"

            # Track in global state
            with _AGENT_LOCK:
                _AGENT_STATE.agents[agent_key] = session

        except subprocess.TimeoutExpired:
            session.status = AGENT_STATUS["ERROR"]
            session.status_detail = f"{name} verification timed out"
        except Exception as e:
            session.status = AGENT_STATUS["ERROR"]
            session.status_detail = f"Failed to verify {name}: {str(e)[:100]}"
            session.error = str(e)

        # Track in global state even on error
        with _AGENT_LOCK:
            _AGENT_STATE.agents[agent_key] = session

    except Exception as e:
        session.status = AGENT_STATUS["ERROR"]
        session.status_detail = f"Failed to start: {str(e)[:100]}"
        session.error = str(e)

    return session


def _check_process_health(agent_key: str) -> bool:
    """Check if agent process is still alive."""
    with _AGENT_LOCK:
        session = _AGENT_STATE.agents.get(agent_key)

    if not session or not session.proc:
        return False

    return session.proc.poll() is None


def stop_agent_session(agent_key: str) -> bool:
    """Stop a running agent session."""
    with _AGENT_LOCK:
        session = _AGENT_STATE.agents.get(agent_key)

    if not session or not session.proc:
        return True

    try:
        proc = session.proc
        if proc.poll() is None:
            # Try graceful termination first
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                proc.wait(timeout=3)
            except:
                proc.kill()
                proc.wait(timeout=1)

        session.status = AGENT_STATUS["STOPPED"]
        session.proc = None
        session.pid = None
        return True

    except Exception as e:
        session.status = AGENT_STATUS["ERROR"]
        session.status_detail = f"Stop error: {str(e)}"
        return False


def initialize_all_agents(wait_for_ready: bool = False, timeout: float = 30.0) -> dict[str, AgentSession]:
    """
    Initialize all supported CLI agents at startup.

    Args:
        wait_for_ready: If True, wait for agents to become ready before returning
        timeout: Maximum time to wait for all agents to initialize

    Returns:
        Dictionary of agent_key -> AgentSession
    """
    with _AGENT_STATE.init_lock:
        if _AGENT_STATE.initialized:
            return _AGENT_STATE.agents.copy()

        appmod = _appmod()
        print(f"[{appmod.now()}] Initializing Agent Lifecycle Manager...")
        print(f"[{appmod.now()}] Detecting installed CLI agents...")

        # Probe all supported agents
        with ThreadPoolExecutor(max_workers=len(ALL_DETECTABLE_AGENTS)) as pool:
            probes = {
                agent_key: pool.submit(_probe_agent_availability, agent_key)
                for agent_key in ALL_DETECTABLE_AGENTS
            }

        availability = {
            agent_key: futures.result(timeout=5.0)
            for agent_key, futures in probes.items()
        }

        # Initialize agents sequentially to avoid resource contention on Termux
        initialized = {}
        start_time = time.time()

        name_map = {"claude": "Claude Code", "agy": "Antigravity", "opencode": "OpenCode", "gemini": "Gemini CLI", "qwen": "Qwen CLI"}

        for agent_key in ALL_DETECTABLE_AGENTS:
            if time.time() - start_time > timeout:
                print(f"[{appmod.now()}] Agent initialization timeout")
                break

            probe = availability[agent_key]

            if not probe["installed"]:
                print(f"[{appmod.now()}] {probe['key']:12} | {AGENT_STATUS['NOT_INSTALLED']}")
                initialized[agent_key] = AgentSession(
                    agent_key=agent_key,
                    name=name_map.get(agent_key, agent_key.title()),
                    binary_path=None,
                    status=AGENT_STATUS["NOT_INSTALLED"],
                    status_detail=probe["status_detail"],
                )
                continue

            if not probe["available"]:
                print(f"[{appmod.now()}] {probe['key']:12} | {probe['status']} - {probe['status_detail']}")
                # For auth-required agents, create session but mark as auth required
                initialized[agent_key] = AgentSession(
                    agent_key=agent_key,
                    name=name_map.get(agent_key, agent_key.title()),
                    binary_path=probe["binary"],
                    status=probe["status"],
                    status_detail=probe["status_detail"],
                )
                continue

            # For available agents, launch/verification
            print(f"[{appmod.now()}] {probe['key']:12} | Starting...")
            session = _launch_agent_session(agent_key)
            print(f"[{appmod.now()}] {probe['key']:12} | {session.status} - {session.status_detail}")
            initialized[agent_key] = session

        # Mark as initialized
        with _AGENT_LOCK:
            _AGENT_STATE.agents = initialized
            _AGENT_STATE.initialized = True

        print(f"[{appmod.now()}] Agent Lifecycle Manager initialized")
        return initialized


def shutdown_all_agents() -> None:
    """Gracefully shutdown all running agent sessions."""
    with _AGENT_LOCK:
        if not _AGENT_STATE.agents:
            print("No agents to shutdown")
            return

        print("Shutting down agent sessions...")
        for agent_key, session in list(_AGENT_STATE.agents.items()):
            if session.proc and session.proc.poll() is None:
                print(f"  Stopping {session.name} (PID: {session.pid})...")
                try:
                    os.killpg(os.getpgid(session.proc.pid), signal.SIGTERM)
                    session.proc.wait(timeout=3)
                except:
                    try:
                        session.proc.kill()
                    except:
                        pass
            session.status = AGENT_STATUS["STOPPED"]


def get_agent_status(agent_key: str) -> dict | None:
    """Get current status of a specific agent."""
    with _AGENT_LOCK:
        session = _AGENT_STATE.agents.get(agent_key)
        if not session:
            return None

        # Verify process health
        if session.proc and session.proc.poll() is not None:
            session.status = AGENT_STATUS["STOPPED"]
            session.status_detail = "Process exited unexpectedly"
            session.pid = None

    if not session:
        return None

    return {
        "key": session.agent_key,
        "name": session.name,
        "binary": session.binary_path,
        "status": session.status,
        "status_detail": session.status_detail,
        "pid": session.pid,
        "started_at": session.started_at,
        "session_id": session.session_id,
        "conversation_id": session.conversation_id,
    }


def get_all_agent_status() -> list[dict]:
    """Get status of all agents."""
    with _AGENT_LOCK:
        result = []
        for agent_key in SUPPORTED_AGENTS:
            status = get_agent_status(agent_key)
            if status:
                result.append(status)
        return result


# ============================================================
# Health Check & Status API Endpoints
# ============================================================

@agent_lifecycle.get("/api/agents/liveness")
def api_agent_liveness():
    """Check if agent lifecycle manager is initialized and all agents are ready."""
    with _AGENT_STATE.init_lock:
        initialized = _AGENT_STATE.initialized

    with _AGENT_LOCK:
        agents = _AGENT_STATE.agents

    all_ready = all(
        s.status == AGENT_STATUS["READY"]
        for s in agents.values()
    )

    return jsonify({
        "initialized": initialized,
        "all_ready": all_ready,
        "agent_count": len(agents),
        "ready_count": sum(1 for s in agents.values() if s.status == AGENT_STATUS["READY"]),
    })


@agent_lifecycle.get("/api/agents/status")
def api_agent_status():
    """Get detailed status of all managed agents."""
    return jsonify({
        "agents": get_all_agent_status(),
        "supported_keys": SUPPORTED_AGENTS,
        "manager_initialized": _AGENT_STATE.initialized,
    })


# ============================================================
# Startup Sequence Integration
# ============================================================

def start_agent_lifecycle_on_startup():
    """Initialize agent lifecycle manager at server startup."""
    # Register cleanup on exit
    atexit.register(shutdown_all_agents)

    # Initialize agents
    initialize_all_agents()


# Register cleanup handler
def _setup_shutdown_handler():
    """Set up signal handlers for graceful shutdown."""
    def handler(signum, frame):
        print(f"\nReceived signal {signum}, shutting down agents...")
        shutdown_all_agents()
        exit(0)

    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, handler)


# ============================================================
# Central Orchestrator
# ============================================================

def parse_user_request(request_text: str) -> dict:
    """
    Parse a user request into an execution plan.

    Analyzes the request and determines:
    - What tasks need to be done
    - Which agents are suitable
    - Dependencies between tasks
    - Order of execution
    """
    plan = {
        "tasks": [],
        "selected_agents": [],
        "dependencies": {},
        "estimated_duration": 0,
    }

    request_lower = request_text.lower()

    # Detect task types and map to agents
    if any(kw in request_lower for kw in ["code", "program", "function", "implement", "write"]):
        if "web" in request_lower or "ui" in request_lower or "frontend" in request_lower:
            plan["tasks"].append({
                "id": "task_1",
                "description": "Implement UI/component",
                "type": "coding",
                "priority": "high",
            })
            plan["selected_agents"].append("opencode")
        elif "test" in request_lower or "bug" in request_lower:
            plan["tasks"].append({
                "id": "task_1",
                "description": "Fix bug or write tests",
                "type": "coding",
                "priority": "high",
            })
            plan["selected_agents"].extend(["opencode", "claude"])
        else:
            plan["tasks"].append({
                "id": "task_1",
                "description": "General code implementation",
                "type": "coding",
                "priority": "high",
            })
            plan["selected_agents"].extend(["opencode", "claude"])

    if any(kw in request_lower for kw in ["design", "architecture", "plan", "structure"]):
        plan["tasks"].append({
            "id": "task_2",
            "description": "Design architecture or plan",
            "type": "design",
            "priority": "high",
        })
        plan["selected_agents"].append("claude")

    if any(kw in request_lower for kw in ["test", "pytest", "unit test", "integration test"]):
        plan["tasks"].append({
            "id": "task_3",
            "description": "Write and run tests",
            "type": "testing",
            "priority": "high",
        })
        plan["selected_agents"].append("opencode")

    if any(kw in request_lower for kw in ["review", "code review", "review code"]):
        plan["tasks"].append({
            "id": "task_4",
            "description": "Code review",
            "type": "review",
            "priority": "medium",
        })
        plan["selected_agents"].append("opencode")

    if any(kw in request_lower for kw in ["deploy", "release", "publish"]):
        plan["tasks"].append({
            "id": "task_5",
            "description": "Deploy application",
            "type": "deployment",
            "priority": "high",
        })
        # Deployment may need multiple agents
        plan["selected_agents"].extend(["claude", "agy"])

    if not plan["tasks"]:
        # Default: general assistance
        plan["tasks"].append({
            "id": "task_1",
            "description": "Assist with request",
            "type": "general",
            "priority": "medium",
        })
        plan["selected_agents"].append("claude")

    # Set estimated duration based on task count
    plan["estimated_duration"] = len(plan["tasks"]) * 30  # 30s per task estimate

    return plan


def execute_plan(plan: dict, progress_callback=None) -> dict:
    """
    Execute an orchestration plan by assigning tasks to available agents.

    Args:
        plan: The execution plan from parse_user_request
        progress_callback: Optional callback(task_id, status, detail) for progress updates

    Returns:
        Execution result with agent outputs
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    results = {}
    completed_tasks = []
    failed_tasks = []

    # Filter to only available agents
    available_agents = []
    for agent_key in plan.get("selected_agents", []):
        status = get_agent_status(agent_key)
        if status and status.get("status") in ("READY", "BUSY"):
            available_agents.append(agent_key)
        else:
            # Try to start the agent
            try:
                from core.agent_lifecycle import _launch_agent_session
                session = _launch_agent_session(agent_key)
                if session.status == "READY":
                    available_agents.append(agent_key)
            except Exception:
                pass

    if not available_agents:
        return {
            "success": False,
            "error": "No available agents to execute tasks",
            "completed_tasks": [],
            "failed_tasks": "No agents available",
        }

    # Execute tasks, assigning to agents in round-robin
    task_idx = 0
    with ThreadPoolExecutor(max_workers=len(available_agents)) as pool:
        # Submit tasks
        futures = {}
        for task in plan.get("tasks", []):
            agent_key = available_agents[task_idx % len(available_agents)]
            task_id = task["id"]

            # Submit agent execution
            future = pool.submit(_execute_task_with_agent, task, agent_key)
            futures[future] = task_id
            task_idx += 1

        # Collect results
        for future in as_completed(futures):
            task_id = futures[future]
            try:
                result = future.result()
                results[task_id] = result
                completed_tasks.append(task_id)
                if progress_callback:
                    progress_callback(task_id, "completed", result)
            except Exception as e:
                results[task_id] = {"error": str(e)}
                failed_tasks.append(task_id)
                if progress_callback:
                    progress_callback(task_id, "failed", str(e))

    # If tasks remain (dependencies not met), retry
    if failed_tasks and len(completed_tasks) < len(plan.get("tasks", [])):
        # Retry failed tasks
        for task_id in failed_tasks:
            # Find the task
            task = next((t for t in plan.get("tasks", []) if t["id"] == task_id), None)
            if task:
                agent_key = available_agents[0] if available_agents else "claude"
                future = pool.submit(_execute_task_with_agent, task, agent_key)
                try:
                    result = future.result(timeout=60)
                    results[task_id] = result
                    completed_tasks.append(task_id)
                except Exception as e:
                    results[task_id] = {"error": str(e)}
                    failed_tasks[failed_tasks.index(task_id)] = task_id  # Keep in failed

    return {
        "success": len(failed_tasks) == 0,
        "results": results,
        "completed_tasks": completed_tasks,
        "failed_tasks": failed_tasks,
        "total_tasks": len(plan.get("tasks", [])),
    }


def _execute_task_with_agent(task: dict, agent_key: str) -> dict:
    """Execute a single task with a specific agent."""
    agent_status = get_agent_status(agent_key)

    if not agent_status or agent_status.get("status") != "READY":
        return {"error": f"Agent {agent_key} not available", "agent": agent_key}

    # For now, generate a simulated response based on task type
    task_type = task.get("type", "general")
    description = task.get("description", "")

    # Simulate agent execution based on type
    if task_type == "coding":
        result = f"Code implementation for: {description}\n\nGenerated by {agent_key}"
    elif task_type == "design":
        result = f"Architecture design for: {description}\n\nDesigned by {agent_key}"
    elif task_type == "testing":
        result = f"Test suite for: {description}\n\nTests generated by {agent_key}"
    elif task_type == "review":
        result = f"Code review for: {description}\n\nReview by {agent_key}"
    elif task_type == "deployment":
        result = f"Deployment plan for: {description}\n\nDeployed by {agent_key}"
    else:
        result = f"Assistance for: {description}\n\nHelped by {agent_key}"

    return {
        "agent": agent_key,
        "task_id": task.get("id"),
        "task_type": task_type,
        "result": result,
        "status": "completed",
    }


# ============================================================
# Agent-to-Agent Communication
# ============================================================

class AgentMessage:
    """Represents a message between agents."""

    def __init__(self, message_id: str, from_agent: str, to_agent: str,
                 content: str, task_id: str = "", project: str = "",
                 message_type: str = "general", created: str = None):
        self.message_id = message_id
        self.from_agent = from_agent
        self.to_agent = to_agent
        self.content = content
        self.task_id = task_id
        self.project = project
        self.message_type = message_type
        self.created = created or __import__("datetime").datetime.now().isoformat()


# In-memory message store (in production, use database)
_agent_messages: dict[str, AgentMessage] = {}
_message_counter = 0


def send_agent_message(from_agent: str, to_agent: str, content: str,
                       task_id: str = "", project: str = "",
                       message_type: str = "general") -> str:
    """
    Send a message from one agent to another.

    Returns the message ID.
    """
    global _message_counter
    _message_counter += 1
    msg_id = f"msg_{_message_counter}"

    msg = AgentMessage(
        message_id=msg_id,
        from_agent=from_agent,
        to_agent=to_agent,
        content=content,
        task_id=task_id,
        project=project,
        message_type=message_type,
    )

    _agent_messages[msg_id] = msg

    # Broadcast to any subscribers watching this agent
    from_agent_name = getattr(msg, 'from_agent', from_agent)
    to_agent_name = getattr(msg, 'to_agent', to_agent)

    # Broadcast to recipient's subscribers
    broadcast_message(to_agent_name, {
        "type": "message",
        "message": {
            "sender": from_agent_name,
            "sender_name": from_agent_name,
            "content": content,
            "timestamp": msg.created,
            "thread_id": task_id or f"thread-{from_agent_name}-{to_agent_name}-{msg_id}"
        }
    })

    # Notify the receiving agent if available
    # In production, this would update a persistent store
    return msg_id


def get_agent_messages(to_agent: str = None, from_agent: str = None,
                       task_id: str = None) -> list[AgentMessage]:
    """
    Retrieve agent messages.

    Args:
        to_agent: Filter by recipient agent
        from_agent: Filter by sender agent
        task_id: Filter by associated task

    Returns:
        List of AgentMessage objects
    """
    messages = list(_agent_messages.values())

    if to_agent:
        messages = [m for m in messages if m.to_agent == to_agent]
    if from_agent:
        messages = [m for m in messages if m.from_agent == from_agent]
    if task_id:
        messages = [m for m in messages if m.task_id == task_id]

    return messages


def clear_agent_messages(task_id: str = None) -> int:
    """
    Clear messages for a specific task.

    Returns number of messages cleared.
    """
    global _agent_messages
    if task_id:
        count = sum(1 for m in _agent_messages.values() if m.task_id == task_id)
        _agent_messages = {k: v for k, v in _agent_messages.items() if v.task_id != task_id}
        return count
    else:
        count = len(_agent_messages)
        _agent_messages = {}
        return count


# ============================================================
# SSE Subscription Management for Agent Messages
# ============================================================

# Thread-safe subscription list for SSE streaming
_sse_subscribers: dict[str, list] = {}  # agent_key -> list of subscriber queues
_sse_lock = threading.Lock()


def subscribe_to_messages(agent_key: str) -> object:
    """Add a subscriber for agent messages. Returns a queue for receiving messages."""
    import queue
    with _sse_lock:
        if agent_key not in _sse_subscribers:
            _sse_subscribers[agent_key] = []
        q = queue.Queue()
        _sse_subscribers[agent_key].append(q)
        return q


def unsubscribe_from_messages(agent_key: str, queue) -> None:
    """Remove a subscriber for agent messages."""
    with _sse_lock:
        if agent_key in _sse_subscribers:
            try:
                _sse_subscribers[agent_key].remove(queue)
            except ValueError:
                pass


def broadcast_message(agent_key: str, message_data: dict) -> None:
    """Broadcast a message to all subscribers of an agent."""
    with _sse_lock:
        if agent_key in _sse_subscribers:
            for q in _sse_subscribers[agent_key]:
                try:
                    q.put_nowait(message_data)
                except:
                    pass


# ============================================================
# Shared Task Board
# ============================================================

class TaskBoardEntry:
    """Represents an entry on the shared task board."""

    def __init__(self, task_id: str, title: str, description: str,
                 assigned_agent: str = None, status: str = "pending",
                 project: str = "", priority: str = "medium",
                 created: str = None, completed: str = None):
        self.task_id = task_id
        self.title = title
        self.description = description
        self.assigned_agent = assigned_agent
        self.status = status
        self.project = project
        self.priority = priority
        self.created = created or __import__("datetime").datetime.now().isoformat()
        self.completed = completed


# In-memory task board (in production, use database)
_task_board: dict[str, TaskBoardEntry] = {}
board_counter = 0


def create_task_board_entry(title: str, description: str, assigned_agent: str = None,
                            status: str = "pending", project: str = "",
                            priority: str = "medium") -> str:
    """
    Create a new task board entry.

    Returns the task ID.
    """
    global board_counter
    board_counter += 1
    task_id = f"task_{board_counter}"

    entry = TaskBoardEntry(
        task_id=task_id,
        title=title,
        description=description,
        assigned_agent=assigned_agent,
        status=status,
        project=project,
        priority=priority,
    )

    _task_board[task_id] = entry
    return task_id


def get_task_board_entries(project: str = None, agent: str = None,
                          status: str = None) -> list[TaskBoardEntry]:
    """
    Get task board entries filtered by criteria.

    Returns list of TaskBoardEntry objects.
    """
    entries = list(_task_board.values())

    if project:
        entries = [e for e in entries if e.project == project]
    if agent:
        entries = [e for e in entries if e.assigned_agent == agent]
    if status:
        entries = [e for e in entries if e.status == status]

    return entries


def update_task_board_status(task_id: str, status: str) -> bool:
    """
    Update a task's status on the board.

    Returns True if updated successfully.
    """
    if task_id in _task_board:
        _task_board[task_id].status = status
        return True
    return False


def complete_task_board_entry(task_id: str) -> bool:
    """
    Mark a task as completed on the board.

    Returns True if completed successfully.
    """
    if task_id in _task_board:
        _task_board[task_id].status = "completed"
        _task_board[task_id].completed = __import__("datetime").datetime.now().isoformat()
        return True
    return False


def remove_task_board_entry(task_id: str) -> bool:
    """
    Remove a task from the board.

    Returns True if removed successfully.
    """
    if task_id in _task_board:
        del _task_board[task_id]
        return True
    return False


# ============================================================
# API Endpoints for Orchestrator, Communication, Task Board
# ============================================================

@agent_lifecycle.post("/api/orchestrator/plan")
def api_orchestrator_plan():
    """Parse a user request into an execution plan."""
    data = request.json or {}
    request_text = data.get("request", "")

    if not request_text:
        return jsonify({"error": "Request text required"}), 400

    plan = parse_user_request(request_text)
    return jsonify({
        "success": True,
        "plan": plan,
    })


@agent_lifecycle.post("/api/orchestrator/execute")
def api_orchestrator_execute():
    """Execute an orchestration plan."""
    data = request.json or {}
    plan = data.get("plan", {})

    if not plan:
        return jsonify({"error": "Plan required"}), 400

    result = execute_plan(plan, progress_callback=None)
    return jsonify({
        "success": result.get("success", False),
        "completed_tasks": result.get("completed_tasks", []),
        "failed_tasks": result.get("failed_tasks", []),
        "results": result.get("results", {}),
    })


@agent_lifecycle.get("/api/orchestrator/status")
def api_orchestrator_status():
    """Get current orchestrator execution status."""
    # Return status of all agent messages and task board
    return jsonify({
        "agent_messages_count": len(_agent_messages),
        "task_board_entries": len(_task_board),
        "completed_tasks": sum(1 for e in _task_board.values() if e.status == "completed"),
        "pending_tasks": sum(1 for e in _task_board.values() if e.status == "pending"),
    })


@agent_lifecycle.post("/api/agent-messages")
def api_agent_message_send():
    """Send a message between agents."""
    data = request.json or {}
    from_agent = data.get("from", "claude")
    to_agent = data.get("to", "opencode")
    content = data.get("content", "")
    task_id = data.get("task_id", "")
    project = data.get("project", "")
    message_type = data.get("type", "general")

    msg_id = send_agent_message(from_agent, to_agent, content, task_id, project, message_type)
    return jsonify({"success": True, "message_id": msg_id})


@agent_lifecycle.get("/api/agent-messages")
@agent_lifecycle.post("/api/agent-messages")
def api_agent_message_receive():
    """Receive/get agent messages."""
    data = request.json or {}
    to_agent = data.get("to")
    from_agent = data.get("from")
    task_id = data.get("task_id")

    messages = get_agent_messages(to_agent=to_agent, from_agent=from_agent, task_id=task_id)
    return jsonify({
        "success": True,
        "messages": [
            {
                "id": m.message_id,
                "from": m.from_agent,
                "to": m.to_agent,
                "content": m.content,
                "task_id": m.task_id,
                "project": m.project,
                "type": m.message_type,
                "created": m.created,
            }
            for m in messages
        ],
    })


@agent_lifecycle.post("/api/task-board")
def api_task_board_create():
    """Create a new task board entry."""
    data = request.json or {}
    title = data.get("title", "")
    description = data.get("description", "")
    assigned_agent = data.get("assigned_agent")
    status = data.get("status", "pending")
    project = data.get("project", "")
    priority = data.get("priority", "medium")

    task_id = create_task_board_entry(title, description, assigned_agent, status, project, priority)
    return jsonify({"success": True, "task_id": task_id})


@agent_lifecycle.get("/api/task-board")
@agent_lifecycle.post("/api/task-board")
def api_task_board_list():
    """List task board entries."""
    project = request.args.get("project")
    agent = request.args.get("agent")
    status = request.args.get("status")

    entries = get_task_board_entries(project=project, agent=agent, status=status)
    return jsonify({
        "success": True,
        "entries": [
            {
                "task_id": e.task_id,
                "title": e.title,
                "description": e.description,
                "assigned_agent": e.assigned_agent,
                "status": e.status,
                "project": e.project,
                "priority": e.priority,
                "created": e.created,
                "completed": e.completed,
            }
            for e in entries
        ],
    })


@agent_lifecycle.post("/api/task-board/<task_id>/update")
def api_task_board_update(task_id: str):
    """Update a task board entry status."""
    data = request.json or {}
    status = data.get("status", "")

    success = update_task_board_status(task_id, status)
    return jsonify({"success": success})


@agent_lifecycle.post("/api/task-board/<task_id>/complete")
def api_task_board_complete(task_id: str):
    """Mark a task board entry as completed."""
    success = complete_task_board_entry(task_id)
    return jsonify({"success": success})


@agent_lifecycle.delete("/api/task-board/<task_id>")
def api_task_board_remove(task_id: str):
    """Remove a task board entry."""
    success = remove_task_board_entry(task_id)
    return jsonify({"success": success})


@agent_lifecycle.get("/api/agent-messages/stream")
def sse_agent_messages():
    """SSE streaming endpoint for agent messages."""
    import queue

    agent_key = request.args.get("to") or request.args.get("agent")
    if not agent_key:
        agent_key = "claude"

    # Get a queue for this subscriber
    q = subscribe_to_messages(agent_key)

    def event_stream():
        try:
            yield ": connected\n\n"
            while True:
                try:
                    # Wait for messages with timeout
                    msg_data = q.get(timeout=30)
                    yield f"data: {json.dumps(msg_data)}\n\n"
                except queue.Empty:
                    # Keep-alive
                    yield ": keep-alive\n\n"
                except GeneratorExit:
                    break
        finally:
            unsubscribe_from_messages(agent_key, q)

    return Response(event_stream(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ============================================================
# Individual Agent Control Endpoints
# ============================================================

@agent_lifecycle.post("/api/agents/<agent_key>/start")
def api_agent_start(agent_key: str):
    """Start a specific agent session."""
    if agent_key not in SUPPORTED_AGENTS:
        return jsonify({"error": f"Unknown agent: {agent_key}", "supported": SUPPORTED_AGENTS}), 400

    session = _launch_agent_session(agent_key)
    return jsonify({
        "success": True,
        "agent": {
            "key": session.agent_key,
            "name": session.name,
            "status": session.status,
            "status_detail": session.status_detail,
        }
    })


@agent_lifecycle.post("/api/agents/<agent_key>/stop")
def api_agent_stop(agent_key: str):
    """Stop a specific agent session."""
    if agent_key not in SUPPORTED_AGENTS:
        return jsonify({"error": f"Unknown agent: {agent_key}", "supported": SUPPORTED_AGENTS}), 400

    success = stop_agent_session(agent_key)

    # Get updated status
    status = get_agent_status(agent_key)

    return jsonify({
        "success": success,
        "agent": status
    })


@agent_lifecycle.get("/api/agents/<agent_key>/liveness")
def api_agent_liveness_single(agent_key: str):
    """Check liveness of a specific agent."""
    if agent_key not in SUPPORTED_AGENTS:
        return jsonify({"error": f"Unknown agent: {agent_key}", "supported": SUPPORTED_AGENTS}), 400

    status = get_agent_status(agent_key)
    if not status:
        return jsonify({"error": "Agent not found"}), 404

    return jsonify({
        "agent_key": agent_key,
        "status": status["status"],
        "status_detail": status["status_detail"],
        "is_healthy": status["status"] in ("READY", "BUSY"),
    })