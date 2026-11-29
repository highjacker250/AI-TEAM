from flask import Flask, jsonify, request, render_template, Response
import sqlite3
from datetime import datetime
from pathlib import Path
import socket
import atexit
import os
import base64
import hashlib
import re
import json
import hmac
from dataclasses import dataclass, field
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # python-dotenv not installed, skip

ROOT = Path(__file__).parent
DB = ROOT / "database.sqlite"
PID_FILE = ROOT / ".app.pid"
LOCK_FILE = ROOT / ".app.lock"

# Task runner
try:
    from task_runner import start_runner, stop_runner
except ImportError:
    start_runner = stop_runner = None

# Allow database path override via environment variable
if os.environ.get("DATABASE_PATH"):
    DB = Path(os.environ["DATABASE_PATH"])

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024

# API version
API_VERSION = "1"

from core.library import library
app.register_blueprint(library)

from core.project_workspace import project_workspace, init_project_workspace_tables
app.register_blueprint(project_workspace)

from core.cli_agents import cli_agents_bp, init_cli_agent_tables
app.register_blueprint(cli_agents_bp)

from core.agent_lifecycle import agent_lifecycle, initialize_all_agents, shutdown_all_agents
app.register_blueprint(agent_lifecycle)

from core.tool_api import tool_api
app.register_blueprint(tool_api)

# Import provider manager and API
from providers import init_provider_tables
from providers.provider_api import provider_api, init_provider_usage_tables

# Register provider API blueprint
app.register_blueprint(provider_api)

# Initialize database tables on startup
init_provider_tables()
init_provider_usage_tables()

# Initialize Knowledge Base tables
from core.knowledge_base import KnowledgeBase
KnowledgeBase.init_db()

# Import repository catalog and project recommender functions
from core.repository_catalog import get_catalog, get_categories, get_repo, search, stats
from core.project_recommender import recommend, Recommendation


# --- Secure Workspace API Key Management ---
# The workspace API key is stored securely and NOT in the editable settings database.
# It can be set via:
# 1. AI_TEAM_WORKSPACE_API_KEY environment variable (preferred)
# 2. AI_TEAM_API_KEY_FILE environment variable pointing to a file path
# If neither is set, decrypt requests will be refused (key not configured)
_WORKSPACE_API_KEY: str | None = None

def _load_workspace_api_key() -> str | None:
    """Load workspace API key from secure source (env var or file), not database.

    Returns the key if configured, or None if not configured.
    """
    # First choice: environment variable
    key = os.environ.get("AI_TEAM_WORKSPACE_API_KEY")
    if key:
        return key.strip()

    # Second choice: file-based key (outside web root)
    key_file = os.environ.get("AI_TEAM_API_KEY_FILE")
    if key_file:
        try:
            key_path = Path(key_file)
            if key_path.exists():
                return key_path.read_text().strip()
        except Exception as e:
            print(f"Warning: Could not read API key file: {e}")

    # No key configured - decrypt requests will be refused
    return None

# Load the secure workspace API key at startup
_WORKSPACE_API_KEY = _load_workspace_api_key()


def _verify_workspace_api_key(supplied_key: str) -> bool:
    """Verify API key using constant-time comparison to prevent timing attacks.

    Returns False if no key is configured or if the supplied key doesn't match.
    """
    # If no key is configured, refuse all decrypt requests
    if not _WORKSPACE_API_KEY:
        return False
    if not supplied_key:
        return False
    return hmac.compare_digest(supplied_key.strip(), _WORKSPACE_API_KEY)


# --- Standardized error response format ---
def error_response(error: str, code: str = "INTERNAL_ERROR", details: dict = None, status: int = 500):
    """Create standardized error response"""
    response = {
        "error": error,
        "code": code
    }
    if details:
        response["details"] = details
    return jsonify(response), status


# --- API version header on all responses ---
@app.after_request
def add_api_version_header(response):
    """Add API version header to all responses"""
    response.headers["X-API-Version"] = API_VERSION
    return response


# --- Global error handlers ---
@app.errorhandler(404)
def handle_404(e):
    """Handle 404 errors with standardized format"""
    if request.path.startswith("/api/"):
        return error_response("Endpoint not found", "NOT_FOUND", status=404)
    return e


@app.errorhandler(405)
def handle_405(e):
    """Handle 405 errors with standardized format"""
    if request.path.startswith("/api/"):
        return error_response("Method not allowed", "METHOD_NOT_ALLOWED", status=405)
    return e


@app.errorhandler(500)
def handle_500(e):
    """Handle 500 errors with standardized format"""
    if request.path.startswith("/api/"):
        return error_response("Internal server error", "INTERNAL_ERROR", status=500)
    return e

# --- Single instance lock ---
def acquire_lock():
    """Ensure only one instance runs on the port"""
    try:
        # Check PID file
        if PID_FILE.exists():
            try:
                old_pid = int(PID_FILE.read_text().strip())
                # Check if process still exists
                os.kill(old_pid, 0)  # Signal 0 just checks existence
                # Process exists, check if it's our app on the port
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(1)
                result = sock.connect_ex(('127.0.0.1', 8765))
                sock.close()
                if result == 0:
                    print(f"ERROR: Another instance is already running on port 8765 (PID: {old_pid})")
                    return False
            except (ProcessLookupError, ValueError, OSError):
                # Stale PID file
                pass

        # Create lock file
        LOCK_FILE.write_text(str(os.getpid()))
        PID_FILE.write_text(str(os.getpid()))

        def cleanup():
            try:
                PID_FILE.unlink(missing_ok=True)
                LOCK_FILE.unlink(missing_ok=True)
            except:
                pass
        atexit.register(cleanup)
        return True
    except Exception as e:
        print(f"Lock error: {e}")
        return False

# --- Projects table for proper project management ---
def init_projects_table(conn=None):
    """Create projects table for proper project management"""
    # Use passed connection or create new one
    should_close = False
    if conn is None:
        conn = db()
        should_close = True

    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS projects(
            name TEXT PRIMARY KEY,
            description TEXT DEFAULT '',
            created TEXT DEFAULT CURRENT_TIMESTAMP,
            archived INTEGER DEFAULT 0,
            color TEXT DEFAULT '#4041c9'
        )""")
        # Migrate existing projects from tasks/timeline/chat
        existing = set()
        for row in conn.execute("SELECT DISTINCT project FROM tasks WHERE project NOT LIKE 'archived_%'"):
            existing.add(row["project"])
        for row in conn.execute("SELECT DISTINCT project FROM timeline WHERE project NOT LIKE 'archived_%'"):
            existing.add(row["project"])
        for row in conn.execute("SELECT DISTINCT project FROM chat WHERE project NOT LIKE 'archived_%'"):
            existing.add(row["project"])

        for proj in existing:
            if proj and proj != 'General':
                conn.execute("INSERT OR IGNORE INTO projects(name, description, created) VALUES(?,?,?)",
                         (proj, f"Migrated from existing data", now()))
        # Ensure General project exists
        conn.execute("INSERT OR IGNORE INTO projects(name, description) VALUES('General', 'Default project')")
    finally:
        if should_close:
            conn.close()

# Add projects API endpoints
def get_projects(include_archived=False):
    """Get all projects from projects table"""
    with db() as c:
        # Check if projects table exists
        table_exists = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='projects'"
        ).fetchone()

        if not table_exists:
            # Fallback to old behavior - extract from tasks/timeline/chat
            projects = set()
            for row in c.execute("SELECT DISTINCT project FROM tasks WHERE project NOT LIKE 'archived_%'"):
                projects.add(row["project"])
            for row in c.execute("SELECT DISTINCT project FROM timeline WHERE project NOT LIKE 'archived_%'"):
                projects.add(row["project"])
            for row in c.execute("SELECT DISTINCT project FROM chat WHERE project NOT LIKE 'archived_%'"):
                projects.add(row["project"])
            return list(projects) if projects else ["General"]

        if include_archived:
            return [r["name"] for r in c.execute("SELECT name FROM projects ORDER BY name")]
        return [r["name"] for r in c.execute("SELECT name FROM projects WHERE archived=0 ORDER BY name")]

AGENTS = [
    ("atlas", "Atlas", "Architect"),
    ("pixel", "Pixel", "Frontend Developer"),
    ("forge", "Forge", "Backend Developer"),
    ("vault", "Vault", "Database Engineer"),
    ("pulse", "Pulse", "QA Tester"),
    ("sentinel", "Sentinel", "Code Reviewer"),
    ("deploy", "Deploy", "Build & DevOps"),
    ("scout", "Scout", "Researcher"),
]

def db():
    c = sqlite3.connect(DB, timeout=20.0)
    c.row_factory = sqlite3.Row
    # Enable WAL mode for better concurrency
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA busy_timeout=20000")
    return c

def now():
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


# --- Encryption for environment variables ---
def get_encryption_key():
    """Get or create encryption key for env vars (returns base64-encoded bytes for Fernet)"""
    with db() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", ("env_encryption_key",)).fetchone()
        if row:
            key_str = row["value"]
            # Fernet expects base64-encoded bytes, so return the string as bytes
            return key_str.encode()
        # Generate new key using Fernet.generate_key() (already base64-encoded bytes)
        key = Fernet.generate_key()
        # Store key (decode to string for DB storage)
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)",
                  ("env_encryption_key", key.decode()))
    return key


def encrypt_value(value: str) -> str:
    """Encrypt a value for storage"""
    key = get_encryption_key()
    f = Fernet(key)
    return f.encrypt(value.encode()).decode()


def decrypt_value(encrypted: str) -> str:
    """Decrypt a value from storage"""
    key = get_encryption_key()
    f = Fernet(key)
    return f.decrypt(encrypted.encode()).decode()


def mask_value(value: str) -> str:
    """Mask a value for display (show only first 4 and last 4 chars)"""
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "*" * (len(value) - 8) + value[-4:]

def log_event(project, title, detail):
    with db() as c:
        c.execute("INSERT INTO timeline(project,title,detail,created) VALUES(?,?,?,?)",
                 (project, title, detail, now()))

def validate_project_name(name: str) -> tuple[bool, str]:
    """Validate project name"""
    name = name.strip()
    if not name:
        return False, "Project name cannot be empty"
    if len(name) > 64:
        return False, "Project name too long (max 64 chars)"
    if not all(c.isalnum() or c in '-_ ' for c in name):
        return False, "Project name can only contain letters, numbers, spaces, hyphens, underscores"
    if name.lower() in ('general', 'all', 'archive', 'archived'):
        return False, f"'{name}' is a reserved name"
    return True, name

def init():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS agents(
            id TEXT PRIMARY KEY,name TEXT,role TEXT,enabled INTEGER DEFAULT 1,
            model TEXT, temperature REAL DEFAULT 0.7, max_tokens INTEGER DEFAULT 4096)""")
        # Add columns if they don't exist (migration)
        for col in [("model", "TEXT"), ("temperature", "REAL DEFAULT 0.7"), ("max_tokens", "INTEGER DEFAULT 4096")]:
            try:
                c.execute(f"ALTER TABLE agents ADD COLUMN {col[0]} {col[1]}")
            except sqlite3.OperationalError:
                pass
        c.execute("""CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,task TEXT,
            status TEXT DEFAULT 'pending',created TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS chat(
            id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,
            sender TEXT,message TEXT,created TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS timeline(
            id INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,
            title TEXT,detail TEXT,created TEXT)""")
        for a in AGENTS:
            c.execute("INSERT OR IGNORE INTO agents VALUES(?,?,?,1,NULL,0.7,4096)", a)
        # Custom agents table
        c.execute("""CREATE TABLE IF NOT EXISTS custom_agents(
            id TEXT PRIMARY KEY, name TEXT, role TEXT, instructions TEXT,
            provider TEXT, model TEXT, temperature REAL DEFAULT 0.7,
            max_tokens INTEGER DEFAULT 4096, enabled INTEGER DEFAULT 1,
            created TEXT DEFAULT CURRENT_TIMESTAMP, project TEXT DEFAULT 'General'
        )""")
        # Settings table
        c.execute("""CREATE TABLE IF NOT EXISTS settings(
            key TEXT PRIMARY KEY, value TEXT)""")
        # Projects table
        init_projects_table(c)
        # Provider tables
        init_provider_tables()
        # Tool registry
        from core.tool_registry import init_tool_registry
        init_tool_registry()
        # Live workspace tables
        init_live_workspace_tables(c)
        init_project_workspace_tables(c)
        init_cli_agent_tables(c)


def init_live_workspace_tables(conn=None):
    """Initialize live workspace tables for agent events, file changes, and project workspaces"""
    should_close = False
    if conn is None:
        conn = db()
        should_close = True

    try:
        # Agent execution events (persistent history for SSE recovery)
        conn.execute("""CREATE TABLE IF NOT EXISTS agent_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            payload TEXT DEFAULT '{}',
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # File changes tracking for live code viewer
        conn.execute("""CREATE TABLE IF NOT EXISTS file_changes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            file_path TEXT NOT NULL,
            change_type TEXT NOT NULL,  -- created, modified, deleted
            content_before TEXT,
            content_after TEXT,
            diff TEXT,
            language TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # Project workspaces configuration
        conn.execute("""CREATE TABLE IF NOT EXISTS project_workspaces(
            project TEXT PRIMARY KEY,
            workspace_path TEXT NOT NULL,
            preview_port INTEGER,
            preview_pid INTEGER,
            preview_url TEXT,
            project_type TEXT,  -- static, node, python, etc.
            preview_command TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP,
            updated TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # Project-Agent associations (which agents are invited to which projects)
        conn.execute("""CREATE TABLE IF NOT EXISTS project_agents(
            project TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            invited_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (project, agent_id),
            FOREIGN KEY (project) REFERENCES projects(name) ON DELETE CASCADE,
            FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE CASCADE
        )""")

        # Task execution tracking
        conn.execute("""CREATE TABLE IF NOT EXISTS task_executions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            project TEXT NOT NULL,
            agent_id TEXT,
            status TEXT DEFAULT 'pending',  -- pending, running, completed, failed, cancelled
            started TEXT,
            completed TEXT,
            error TEXT,
            output TEXT
        )""")

        # Environment variables table (encrypted storage)
        conn.execute("""CREATE TABLE IF NOT EXISTS env_vars(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT NOT NULL DEFAULT 'General',
            key TEXT NOT NULL,
            value_encrypted TEXT NOT NULL,
            value_masked TEXT NOT NULL,
            created TEXT DEFAULT CURRENT_TIMESTAMP,
            updated TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(project, key)
        )""")
    finally:
        if should_close:
            conn.close()

@app.get("/")
def home():
    return render_template("dashboard.html")

@app.get("/api/agents")
def agents():
    with db() as c:
        return jsonify([dict(x) for x in c.execute("SELECT * FROM agents ORDER BY id")])


@app.post("/api/agents")
def api_create_agent():
    """Create a new agent"""
    data = request.json or {}
    agent_id = data.get("id", "").strip().lower()
    name = data.get("name", "").strip()
    role = data.get("role", "").strip()
    model = data.get("model", "").strip() or None
    temperature = data.get("temperature")
    max_tokens = data.get("max_tokens")

    if not agent_id:
        return error_response("Agent ID required", "VALIDATION_ERROR", status=400)
    if not name:
        return error_response("Agent name required", "VALIDATION_ERROR", status=400)
    if not role:
        return error_response("Agent role required", "VALIDATION_ERROR", status=400)

    # Validate agent_id format
    if not re.match(r'^[a-z0-9_-]+$', agent_id):
        return error_response("Agent ID must be lowercase alphanumeric with underscores/hyphens only", "VALIDATION_ERROR", status=400)

    # Validate temperature
    if temperature is not None:
        try:
            temp_val = float(temperature)
            if not 0 <= temp_val <= 2:
                return error_response("Temperature must be between 0 and 2", "VALIDATION_ERROR", status=400)
            temperature = temp_val
        except (ValueError, TypeError):
            return error_response("Invalid temperature value", "VALIDATION_ERROR", status=400)
    else:
        temperature = 0.7

    # Validate max_tokens
    if max_tokens is not None:
        try:
            tokens_val = int(max_tokens)
            if not 1 <= tokens_val <= 100000:
                return error_response("Max tokens must be between 1 and 100000", "VALIDATION_ERROR", status=400)
            max_tokens = tokens_val
        except (ValueError, TypeError):
            return error_response("Invalid max_tokens value", "VALIDATION_ERROR", status=400)
    else:
        max_tokens = 4096

    with db() as c:
        # Check if agent already exists
        existing = c.execute("SELECT id FROM agents WHERE id=?", (agent_id,)).fetchone()
        if existing:
            return error_response(f"Agent '{agent_id}' already exists", "CONFLICT", status=409)

        c.execute("""INSERT INTO agents (id, name, role, enabled, model, temperature, max_tokens)
                     VALUES (?, ?, ?, 1, ?, ?, ?)""",
                  (agent_id, name, role, model, temperature, max_tokens))

    return jsonify(ok=True, id=agent_id), 201


@app.put("/api/agents/<agent_id>")
@app.patch("/api/agents/<agent_id>")
def api_update_agent(agent_id: str):
    """Update an agent (partial update for PATCH, full for PUT)"""
    data = request.json or {}
    agent_id = agent_id.lower()

    with db() as c:
        # Check if agent exists
        existing = c.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not existing:
            return error_response("Agent not found", "NOT_FOUND", status=404)

        updates = []
        params = []

        # For PUT, require all fields; for PATCH, only update provided fields
        if request.method == "PUT":
            # Full update - require name and role
            name = data.get("name", "").strip()
            role = data.get("role", "").strip()
            if not name:
                return error_response("Agent name required for PUT", "VALIDATION_ERROR", status=400)
            if not role:
                return error_response("Agent role required for PUT", "VALIDATION_ERROR", status=400)
            updates.append("name = ?")
            params.append(name)
            updates.append("role = ?")
            params.append(role)
        else:
            # PATCH - only update provided fields
            if "name" in data:
                name = data.get("name", "").strip()
                if not name:
                    return error_response("Agent name cannot be empty", "VALIDATION_ERROR", status=400)
                updates.append("name = ?")
                params.append(name)
            if "role" in data:
                role = data.get("role", "").strip()
                if not role:
                    return error_response("Agent role cannot be empty", "VALIDATION_ERROR", status=400)
                updates.append("role = ?")
                params.append(role)

        # Model (optional for both)
        if "model" in data:
            model = data.get("model", "").strip()
            updates.append("model = ?")
            params.append(model if model else None)

        # Temperature (optional for both)
        if "temperature" in data:
            try:
                temp_val = float(data.get("temperature"))
                if not 0 <= temp_val <= 2:
                    return error_response("Temperature must be between 0 and 2", "VALIDATION_ERROR", status=400)
                updates.append("temperature = ?")
                params.append(temp_val)
            except (ValueError, TypeError):
                return error_response("Invalid temperature value", "VALIDATION_ERROR", status=400)

        # Max tokens (optional for both)
        if "max_tokens" in data:
            try:
                tokens_val = int(data.get("max_tokens"))
                if not 1 <= tokens_val <= 100000:
                    return error_response("Max tokens must be between 1 and 100000", "VALIDATION_ERROR", status=400)
                updates.append("max_tokens = ?")
                params.append(tokens_val)
            except (ValueError, TypeError):
                return error_response("Invalid max_tokens value", "VALIDATION_ERROR", status=400)

        # Enabled (optional for both)
        if "enabled" in data:
            updates.append("enabled = ?")
            params.append(1 if data.get("enabled") else 0)

        if not updates:
            return error_response("No changes provided", "VALIDATION_ERROR", status=400)

        params.append(agent_id)
        c.execute(f"UPDATE agents SET {', '.join(updates)} WHERE id=?", params)

        updated = c.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()

    return jsonify({"data": dict(updated)})


@app.delete("/api/agents/<agent_id>")
def api_delete_agent(agent_id: str):
    """Delete an agent"""
    agent_id = agent_id.lower()

    with db() as c:
        # Check if agent exists
        existing = c.execute("SELECT id, name FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not existing:
            return error_response("Agent not found", "NOT_FOUND", status=404)

        # Check if it's one of the default 8 agents - prevent deletion of system agents
        system_agents = ["atlas", "pixel", "forge", "vault", "pulse", "sentinel", "deploy", "scout"]
        if agent_id in system_agents:
            return error_response("Cannot delete system agents", "FORBIDDEN", status=400)

        c.execute("DELETE FROM agents WHERE id=?", (agent_id,))
        # Also clean up agent_provider assignment
        c.execute("DELETE FROM agent_provider WHERE agent_id=?", (agent_id,))

    return jsonify(ok=True, message=f"Agent '{existing['name']}' deleted")

@app.get("/api/tasks")
def tasks():
    with db() as c:
        return jsonify([dict(x) for x in c.execute(
            "SELECT * FROM tasks ORDER BY id DESC LIMIT 100")])

@app.get("/api/chat")
def chats():
    project = request.args.get("project")

    # Validate project access if specified
    if project and project != "all":
        valid, msg = validate_project_access(project)
        if not valid:
            return error_response(msg, "INVALID_PROJECT", status=400)

    query = "SELECT * FROM chat"
    params = []

    if project and project != "all":
        query += " WHERE project = ?"
        params.append(project)

    query += " ORDER BY id DESC LIMIT 100"

    with db() as c:
        return jsonify([dict(x) for x in c.execute(query, params)])

@app.post("/api/agent/toggle")
def toggle():
    agent_id = request.json.get("id", "")
    with db() as c:
        row = c.execute("SELECT enabled,name FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not row:
            return error_response("Unknown agent", "NOT_FOUND", status=404)
        state = 0 if row["enabled"] else 1
        c.execute("UPDATE agents SET enabled=? WHERE id=?", (state, agent_id))
    log_event("General", "Agent status changed",
              f"{row['name']} turned {'ON' if state else 'OFF'}")
    return jsonify(ok=True, enabled=state, ui_only=True,
                   message="UI toggle only - actual agent execution not connected")

@app.get("/api/agents/execution-status")
def agent_execution_status():
    """Get actual agent execution availability (separate from UI toggle)"""
    # This would check actual runner/process status in production
    # For now, return mock status indicating not connected
    with db() as c:
        agents = [dict(x) for x in c.execute("SELECT id, name, enabled FROM agents")]
    return jsonify({
        "connected": False,
        "message": "Agent execution engine not connected",
        "agents": [
            {**a, "execution_available": False, "runner_status": "disconnected"}
            for a in agents
        ]
    })

def validate_project_access(project: str) -> tuple[bool, str]:
    """Validate project exists and is accessible"""
    if not project or not project.strip():
        return False, "Project name required"
    project = project.strip()
    with db() as c:
        # Check projects table first
        row = c.execute("SELECT name, archived FROM projects WHERE name=?", (project,)).fetchone()
        if row:
            if row["archived"]:
                return False, f"Project '{project}' is archived"
            return True, project
        # Fallback: check if project has data in other tables (backward compat)
        has_data = c.execute(
            "SELECT 1 FROM tasks WHERE project=? UNION SELECT 1 FROM timeline WHERE project=? UNION SELECT 1 FROM chat WHERE project=?",
            (project, project, project)
        ).fetchone()
        if has_data:
            return True, project
    return False, f"Project '{project}' not found"


@app.post("/api/task")
def create_task():
    data = request.json or {}
    task = data.get("task", "").strip()
    project = data.get("project", "General").strip() or "General"

    if not task:
        return error_response("Empty task", "VALIDATION_ERROR", status=400)

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        c.execute("INSERT INTO tasks(project,task,status,created) VALUES(?,?,?,?)",
                  (project, task, "pending", now()))
        c.execute("INSERT INTO chat(project,sender,message,created) VALUES(?,?,?,?)",
                  (project, "Owner", task, now()))
    log_event(project, "Task received", task)
    return jsonify(ok=True, message="Task saved. AI workers not connected yet.")

@app.post("/api/chat")
def send_chat():
    data = request.json or {}
    message = data.get("message", "").strip()
    project = data.get("project", "General").strip() or "General"
    sender = data.get("sender", "Owner").strip() or "Owner"

    if not message:
        return error_response("Empty message", "VALIDATION_ERROR", status=400)

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        c.execute("INSERT INTO chat(project,sender,message,created) VALUES(?,?,?,?)",
                  (project, sender, message, now()))
    return jsonify(ok=True, message="Message saved. AI connection is not enabled yet.")

@app.errorhandler(413)
def too_large(_):
    return error_response("Upload too large. Maximum request size is 50 MB.", "PAYLOAD_TOO_LARGE", status=413)


@app.errorhandler(415)
def unsupported_media_type(_):
    """Handle 415 errors with standardized format"""
    if request.path.startswith("/api/"):
        return error_response("Unsupported media type. Expected application/json.", "UNSUPPORTED_MEDIA_TYPE", status=415)
    return _

# Page routes
@app.get("/projects")
def projects_page():
    return render_template("projects.html")

@app.get("/activity")
def activity_page():
    return render_template("activity.html")

@app.get("/team-chat")
def team_chat_page():
    return render_template("team_chat.html")

@app.get("/settings")
def settings_page():
    return render_template("settings.html")

@app.get("/env")
def env_page():
    return render_template("env.html")

@app.get("/pipeline-init")
def pipeline_init_page():
    return render_template("pipeline_init.html")

@app.get("/task-execution")
def task_execution_page():
    return render_template("task_execution.html")

@app.get("/agent-config")
def agent_config_page():
    return render_template("agent_config.html")

@app.get("/live-workspace")
@app.get("/live-workspace/<project>")
def live_workspace_page(project="General"):
    return render_template("live_workspace.html", project=project)

# Projects API endpoints
@app.get("/api/projects")
def api_projects():
    include_archived = request.args.get("include_archived", "false").lower() == "true"
    projects = get_projects(include_archived=include_archived)
    return jsonify(projects)

@app.post("/api/projects")
def create_project():
    data = request.json or {}
    name = data.get("name", "").strip()
    description = data.get("description", "").strip()

    valid, msg = validate_project_name(name)
    if not valid:
        return error_response(msg, "VALIDATION_ERROR", status=400)

    with db() as c:
        # Check if project exists (including archived)
        existing = c.execute("SELECT name, archived FROM projects WHERE name=?", (name,)).fetchone()
        if existing:
            if existing["archived"]:
                # Unarchive it
                c.execute("UPDATE projects SET archived=0, description=? WHERE name=?", (description, name))
                log_event(name, "Project restored", description or "Restored from archive")
                return jsonify(ok=True, name=name, restored=True)
            return error_response("Project already exists", "CONFLICT", status=409)

        # Create in projects table
        c.execute("INSERT INTO projects(name, description, created) VALUES(?,?,?)",
                  (name, description, now()))
        # Also create a marker task for backward compatibility
        c.execute("INSERT INTO tasks(project,task,status,created) VALUES(?,?,?,?)",
                  (name, f"Project initialized: {description or 'No description'}", "completed", now()))

    log_event(name, "Project created", description or "New project initialized")
    return jsonify(ok=True, name=name)

@app.post("/api/projects/rename")
def rename_project():
    data = request.json or {}
    old_name = data.get("oldName", "").strip()
    new_name = data.get("newName", "").strip()

    if not old_name or not new_name:
        return error_response("Both names required", "VALIDATION_ERROR", status=400)

    if old_name == new_name:
        return error_response("New name must be different", "VALIDATION_ERROR", status=400)

    valid, msg = validate_project_name(new_name)
    if not valid:
        return error_response(msg, "VALIDATION_ERROR", status=400)

    with db() as c:
        # Check old project exists and not archived
        old_proj = c.execute("SELECT name, archived FROM projects WHERE name=?", (old_name,)).fetchone()
        if not old_proj:
            return error_response("Source project not found", "NOT_FOUND", status=404)
        if old_proj["archived"]:
            return error_response("Cannot rename archived project. Restore first.", "VALIDATION_ERROR", status=400)

        # Check new name not taken
        existing = c.execute("SELECT name FROM projects WHERE name=?", (new_name,)).fetchone()
        if existing:
            return error_response("Project with that name already exists", "CONFLICT", status=409)

        # Rename in projects table
        c.execute("UPDATE projects SET name=? WHERE name=?", (new_name, old_name))

        # Update all related data
        c.execute("UPDATE tasks SET project=? WHERE project=?", (new_name, old_name))
        c.execute("UPDATE timeline SET project=? WHERE project=?", (new_name, old_name))
        c.execute("UPDATE chat SET project=? WHERE project=?", (new_name, old_name))

    log_event(new_name, "Project renamed", f"Renamed from {old_name}")
    return jsonify(ok=True, old_name=old_name, new_name=new_name)

@app.post("/api/projects/archive")
def archive_project():
    data = request.json or {}
    name = data.get("name", "").strip()
    if not name:
        return error_response("Project name required", "VALIDATION_ERROR", status=400)

    if name == "General":
        return error_response("Cannot archive General project", "FORBIDDEN", status=400)

    with db() as c:
        proj = c.execute("SELECT name, archived FROM projects WHERE name=?", (name,)).fetchone()
        if not proj:
            return error_response("Project not found", "NOT_FOUND", status=404)
        if proj["archived"]:
            return error_response("Project already archived", "VALIDATION_ERROR", status=400)

        # Mark as archived in projects table
        c.execute("UPDATE projects SET archived=1 WHERE name=?", (name,))

        # Prefix data tables for backward compatibility
        c.execute("UPDATE tasks SET project=? WHERE project=?", (f"archived_{name}", name))
        c.execute("UPDATE timeline SET project=? WHERE project=?", (f"archived_{name}", name))
        c.execute("UPDATE chat SET project=? WHERE project=?", (f"archived_{name}", name))

    log_event(name, "Project archived", f"Archived as archived_{name}")
    return jsonify(ok=True, name=name)


# ============================================================
# Custom Agent Builder API Endpoints
# ============================================================

@app.get("/api/custom-agents")
def api_custom_agents_list():
    """Get list of custom agents (GET request)."""
    with db() as c:
        # First check if custom_agents table exists
        table_exists = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='custom_agents'"
        ).fetchone()

        if table_exists:
            rows = c.execute("SELECT * FROM custom_agents ORDER BY name").fetchall()
            return jsonify({
                "success": True,
                "agents": [dict(r) for r in rows],
            })
        else:
            # Return default system agents
            return jsonify({
                "success": True,
                "agents": [],
                "note": "Custom agents table not initialized",
            })


@app.post("/api/custom-agents")
def api_custom_agents_create():
    """Create a new custom agent (POST request with action=create)."""
    data = request.json or {}
    action = data.get("action", "create")

    with db() as c:
        if action == "list":
            # First check if custom_agents table exists
            table_exists = c.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='custom_agents'"
            ).fetchone()

            if table_exists:
                rows = c.execute("SELECT * FROM custom_agents ORDER BY name").fetchall()
                return jsonify({
                    "success": True,
                    "agents": [dict(r) for r in rows],
                })
            else:
                # Return default system agents
                return jsonify({
                    "success": True,
                    "agents": [],
                    "note": "Custom agents table not initialized",
                })
        elif action == "create":
            agent_id = data.get("id", "").strip().lower()
            name = data.get("name", "").strip()
            role = data.get("role", "").strip()
            instructions = data.get("instructions", "").strip()
            provider = data.get("provider", "").strip()
            model = data.get("model", "").strip() or None
            temperature = data.get("temperature", 0.7)
            max_tokens = data.get("max_tokens", 4096)
            tools = data.get("tools", [])
            project = data.get("project", "General").strip() or "General"

            valid, msg = validate_project_access(project)
            if not valid:
                return error_response(msg, "INVALID_PROJECT", status=400)

            if not agent_id:
                return error_response("Agent ID required", "VALIDATION_ERROR", status=400)
            if not name:
                return error_response("Agent name required", "VALIDATION_ERROR", status=400)
            if not role:
                return error_response("Agent role required", "VALIDATION_ERROR", status=400)

            # Check if agent already exists
            existing = c.execute("SELECT id FROM custom_agents WHERE id=?", (agent_id,)).fetchone()
            if existing:
                return error_response(f"Custom agent '{agent_id}' already exists", "CONFLICT", status=409)

            # Validate temperature
            try:
                temp_val = float(temperature)
                if not 0 <= temp_val <= 2:
                    return error_response("Temperature must be between 0 and 2", "VALIDATION_ERROR", status=400)
                temperature = temp_val
            except (ValueError, TypeError):
                return error_response("Invalid temperature value", "VALIDATION_ERROR", status=400)

            # Validate max_tokens
            try:
                tokens_val = int(max_tokens)
                if not 1 <= tokens_val <= 100000:
                    return error_response("Max tokens must be between 1 and 100000", "VALIDATION_ERROR", status=400)
                max_tokens = tokens_val
            except (ValueError, TypeError):
                return error_response("Invalid max_tokens value", "VALIDATION_ERROR", status=400)

            with db() as c:
                c.execute("""CREATE TABLE IF NOT EXISTS custom_agents(
                    id TEXT PRIMARY KEY, name TEXT, role TEXT, instructions TEXT,
                    provider TEXT, model TEXT, temperature REAL DEFAULT 0.7,
                    max_tokens INTEGER DEFAULT 4096, enabled INTEGER DEFAULT 1,
                    created TEXT DEFAULT CURRENT_TIMESTAMP, project TEXT DEFAULT 'General'
                )""")
                c.execute("""INSERT INTO custom_agents
                    (id, name, role, instructions, provider, model, temperature, max_tokens, enabled, project)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""",
                          (agent_id, name, role, instructions, provider, model, temperature, max_tokens, project))

            return jsonify(ok=True, id=agent_id), 201
    return jsonify({"success": False, "error": "Unknown action"}), 400


@app.put("/api/custom-agents/<agent_id>")
@app.patch("/api/custom-agents/<agent_id>")
def api_custom_agent_update(agent_id: str):
    """Update a custom agent (partial update for PATCH, full for PUT)."""
    agent_id = agent_id.lower()

    data = request.json or {}
    name = data.get("name", "").strip()
    role = data.get("role", "").strip()
    instructions = data.get("instructions", "").strip()
    provider = data.get("provider", "").strip()
    model = data.get("model", "").strip() or None
    temperature = data.get("temperature")
    max_tokens = data.get("max_tokens")
    enabled = data.get("enabled")

    with db() as c:
        # Check if custom agent exists
        existing = c.execute("SELECT * FROM custom_agents WHERE id=?", (agent_id,)).fetchone()
        if not existing:
            return error_response("Custom agent not found", "NOT_FOUND", status=404)

        updates = []
        params = []

        # For PUT, require name and role; for PATCH, only update provided fields
        if request.method == "PUT":
            # Full update - require name and role
            if not name:
                return error_response("Agent name required for PUT", "VALIDATION_ERROR", status=400)
            if not role:
                return error_response("Agent role required for PUT", "VALIDATION_ERROR", status=400)
            updates.append("name = ?")
            params.append(name)
            updates.append("role = ?")
            params.append(role)
        else:
            # PATCH - only update provided fields
            if "name" in data:
                if not name:
                    return error_response("Agent name cannot be empty", "VALIDATION_ERROR", status=400)
                updates.append("name = ?")
                params.append(name)
            if "role" in data:
                if not role:
                    return error_response("Agent role cannot be empty", "VALIDATION_ERROR", status=400)
                updates.append("role = ?")
                params.append(role)
            if "instructions" in data:
                updates.append("instructions = ?")
                params.append(instructions)
            if "provider" in data:
                updates.append("provider = ?")
                params.append(provider)
            if "model" in data:
                updates.append("model = ?")
                params.append(model if model else None)
            if "temperature" in data:
                try:
                    temp_val = float(temperature)
                    if not 0 <= temp_val <= 2:
                        return error_response("Temperature must be between 0 and 2", "VALIDATION_ERROR", status=400)
                    updates.append("temperature = ?")
                    params.append(temp_val)
                except (ValueError, TypeError):
                    return error_response("Invalid temperature value", "VALIDATION_ERROR", status=400)
            if "max_tokens" in data:
                try:
                    tokens_val = int(max_tokens)
                    if not 1 <= tokens_val <= 100000:
                        return error_response("Max tokens must be between 1 and 100000", "VALIDATION_ERROR", status=400)
                    updates.append("max_tokens = ?")
                    params.append(tokens_val)
                except (ValueError, TypeError):
                    return error_response("Invalid max_tokens value", "VALIDATION_ERROR", status=400)
            if "enabled" in data:
                updates.append("enabled = ?")
                params.append(1 if data.get("enabled") else 0)

        if not updates:
            return error_response("No changes provided", "VALIDATION_ERROR", status=400)

        params.append(agent_id)
        c.execute(f"UPDATE custom_agents SET {', '.join(updates)} WHERE id=?", params)

        updated = c.execute("SELECT * FROM custom_agents WHERE id=?", (agent_id,)).fetchone()

    return jsonify({"data": dict(updated)})


# ============================================================
# Repository Catalog API Routes (OpenCode integration)
# ============================================================

@app.get("/api/repository-catalog")
def api_list_catalog():
    """List all repositories in the catalog."""
    verified = request.args.get("verified")
    if verified and verified.lower() in ("true", "1", "yes"):
        repos = search(verified_only=True)
    else:
        repos = get_catalog()
    stats_data = stats()
    return jsonify({
        "repositories": repos,
        "total": stats_data["total"],
        "verified_count": stats_data["verified"],
        "categories": get_categories(),
        "note": "All repositories discovered-unverified; license/release/android/MCP/health NOT verified offline"
    })


@app.get("/api/repository-catalog/categories")
def api_list_categories():
    """List all repository categories."""
    return jsonify({
        "categories": get_categories(),
        "count": len(get_categories())
    })


@app.get("/api/repository-catalog/search")
def api_search_catalog():
    """Search repositories by query and/or category."""
    query = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    verified = request.args.get("verified")

    if verified and verified.lower() in ("true", "1", "yes"):
        results = search(query=query, category=category if category else None, verified_only=True)
        note = "Showing only verified repositories (none verified offline)"
    else:
        results = search(query=query, category=category if category else None)
        note = "All repositories discovered-unverified; license/release/android/MCP/health NOT verified"

    return jsonify({
        "results": results,
        "query": query,
        "category": category,
        "total": len(results),
        "note": note
    })


@app.get("/api/repository-catalog/<repo_name>")
def api_get_repository(repo_name: str):
    """Get a specific repository by name or URL slug."""
    repo = get_repo(repo_name)
    if not repo:
        return jsonify({"error": f"Repository '{repo_name}' not found", "code": "NOT_FOUND"}), 404

    return jsonify({
        "data": repo,
        "verification_status": "UNVERIFIED",
        "note": "Repository discovered from user-supplied URL; license, latest release, Android compatibility NOT verified offline"
    })


@app.get("/api/repository-catalog/stats")
def api_repository_stats():
    """Get repository catalog statistics."""
    return jsonify(stats())


@app.post("/api/project-recommender")
def api_project_recommend():
    """Get project recommendations based on requirements."""
    data = request.json or {}
    request_text = data.get("request", "")
    if request_text and hasattr(request_text, 'strip'):
        request_text = request_text.strip()
    project_type = data.get("project_type", "")
    if project_type and hasattr(project_type, 'strip'):
        project_type = project_type.strip() or None
    deployment_target = data.get("deployment_target", "")
    if deployment_target and hasattr(deployment_target, 'strip'):
        deployment_target = deployment_target.strip() or None
    resources = data.get("resources", [])
    user_preferences = data.get("preferences", [])
    needs_auth = bool(data.get("needs_auth"))
    needs_database = bool(data.get("needs_database"))
    mobile = bool(data.get("mobile"))

    # Ensure resources and user_preferences are lists
    if isinstance(resources, str):
        resources = [r.strip() for r in resources.split(",") if r.strip()]
    if isinstance(user_preferences, str):
        user_preferences = [p.strip() for p in user_preferences.split(",") if p.strip()]

    try:
        from core.project_recommender import recommend, Recommendation

        rec = recommend(
            request_text=request_text,
            project_type=project_type,
            deployment_target=deployment_target,
            resources=resources,
            user_preferences=user_preferences,
            needs_auth=needs_auth,
            needs_database=needs_database,
            mobile=mobile
        )

        # Get detailed repo info for recommended repositories
        detailed_repos = []
        for repo_entry in rec.repositories:
            # Handle both dict and string repo names
            if isinstance(repo_entry, dict):
                repo_name = repo_entry.get("name", "")
            else:
                repo_name = repo_entry

            repo_info = get_repo(repo_name)
            if repo_info:
                detailed_repos.append(repo_info)
            else:
                detailed_repos.append({
                    "name": repo_name,
                    "url": None,
                    "verified": False,
                    "verification_status": "UNKNOWN",
                    "note": "not in catalog; NOT verified"
                })

        return jsonify({
            "project_type": rec.project_type,
            "stack": rec.stack,
            "why": rec.why,
            "repositories": detailed_repos,
            "resources": rec.resources,
            "deployment": rec.deployment,
            "compatibility_notes": rec.compatibility_notes,
            "verified": rec.verified,
            "note": rec.note,
            "skills_suggested": rec.skills_suggested
        })
    except Exception as e:
        return error_response(f"Recommendation failed: {str(e)}", "INTERNAL_ERROR", status=500)


@app.delete("/api/custom-agents/<agent_id>")
def api_custom_agent_delete(agent_id: str):
    """Delete a custom agent."""
    agent_id = agent_id.lower()

    with db() as c:
        # Check if custom agent exists
        existing = c.execute("SELECT name FROM custom_agents WHERE id=?", (agent_id,)).fetchone()
        if not existing:
            return error_response("Custom agent not found", "NOT_FOUND", status=404)

        c.execute("DELETE FROM custom_agents WHERE id=?", (agent_id,))

    return jsonify(ok=True, message=f"Custom agent '{existing['name']}' deleted")


# ============================================================
# Website Page Routes
# ============================================================

@app.get("/agents")
def agents_page():
    """Agent builder/manager page."""
    return render_template("agents.html")


@app.get("/terminal-coder")
def terminal_coder_page():
    """Terminal Coder AI page."""
    return render_template("terminal-coder.html")


@app.get("/task-board")
def task_board_page():
    """Shared task board page."""
    return render_template("task-board.html")


@app.get("/agent-messages")
def agent_messages_page():
    """Agent messages page."""
    return render_template("agent-messages.html")


@app.get("/api-center")
def api_center_page():
    """API Control Center page."""
    return render_template("api_center.html")


@app.get("/api-center/provider/<provider_id>")
def api_center_provider_detail_page(provider_id: str):
    """Provider Detail monitoring page."""
    return render_template("provider_detail.html", provider_id=provider_id)

@app.post("/api/projects/restore")
def restore_project():
    data = request.json or {}
    name = data.get("name", "").strip()
    if not name:
        return error_response("Project name required", "VALIDATION_ERROR", status=400)

    with db() as c:
        proj = c.execute("SELECT name, archived FROM projects WHERE name=?", (name,)).fetchone()
        if not proj:
            return error_response("Project not found", "NOT_FOUND", status=404)
        if not proj["archived"]:
            return error_response("Project not archived", "VALIDATION_ERROR", status=400)

        c.execute("UPDATE projects SET archived=0 WHERE name=?", (name,))

        # Restore data tables
        c.execute("UPDATE tasks SET project=? WHERE project=?", (name, f"archived_{name}"))
        c.execute("UPDATE timeline SET project=? WHERE project=?", (name, f"archived_{name}"))
        c.execute("UPDATE chat SET project=? WHERE project=?", (name, f"archived_{name}"))

    log_event(name, "Project restored", "Restored from archive")
    return jsonify(ok=True, name=name)

@app.post("/api/projects/delete")
def delete_project():
    data = request.json or {}
    name = data.get("name", "").strip()
    confirm = data.get("confirm", False)

    if not name:
        return error_response("Project name required", "VALIDATION_ERROR", status=400)

    if name == "General":
        return error_response("Cannot delete General project", "FORBIDDEN", status=400)

    if not confirm:
        return error_response(
            "Deletion requires explicit confirmation",
            "CONFIRMATION_REQUIRED",
            details={
                "requires_confirmation": True,
                "message": f"This will permanently delete project '{name}' and ALL its data (tasks, timeline, chat). This cannot be undone."
            },
            status=400
        )

    with db() as c:
        proj = c.execute("SELECT name FROM projects WHERE name=?", (name,)).fetchone()
        if not proj:
            return error_response("Project not found", "NOT_FOUND", status=404)

        # Delete from projects table
        c.execute("DELETE FROM projects WHERE name=?", (name,))

        # Delete all related data (including archived versions)
        c.execute("DELETE FROM tasks WHERE project=? OR project=?", (name, f"archived_{name}"))
        c.execute("DELETE FROM timeline WHERE project=? OR project=?", (name, f"archived_{name}"))
        c.execute("DELETE FROM chat WHERE project=? OR project=?", (name, f"archived_{name}"))

    log_event("General", "Project deleted", f"Project '{name}' and all its data permanently deleted")
    return jsonify(ok=True, name=name)

# Enhanced timeline API with filters
@app.get("/api/timeline")
def timeline():
    project = request.args.get("project")
    limit = min(int(request.args.get("limit", 100)), 500)  # Cap at 500
    offset = max(int(request.args.get("offset", 0)), 0)
    timeframe = request.args.get("timeframe")
    event_type = request.args.get("type")  # Filter by event type/title

    # Validate project access if specified
    if project and project != "all":
        valid, msg = validate_project_access(project)
        if not valid:
            return error_response(msg, "INVALID_PROJECT", status=400)

    query = "SELECT * FROM timeline"
    params = []
    conditions = []

    if project and project != "all":
        conditions.append("project = ?")
        params.append(project)

    if event_type:
        conditions.append("title = ?")
        params.append(event_type)

    if timeframe:
        # Timeframe filtering (simple string matching for now)
        # In production would use proper date parsing
        pass

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    query += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    with db() as c:
        events = [dict(x) for x in c.execute(query, params)]

        # Get total count for pagination
        count_query = "SELECT COUNT(*) FROM timeline"
        if conditions:
            count_query += " WHERE " + " AND ".join(conditions)
        total = c.execute(count_query, params[:-2]).fetchone()[0]

    return jsonify({
        "events": events,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + limit < total
    })

# Valid settings keys with types
# Note: workspaceApiKey is NOT here - it's stored securely via env var/file, not the settings DB
VALID_SETTINGS = {
    "theme": {"type": "str", "allowed": ["default", "dark", "high-contrast", "auto"]},
    "compactMode": {"type": "bool"},
    "showAvatars": {"type": "bool"},
    "animationsEnabled": {"type": "bool"},
    "autoRefresh": {"type": "bool"},
    "fontScale": {"type": "str", "allowed": ["0.875", "1", "1.125", "1.25"]},
    "monoFont": {"type": "str"},
    "codeTheme": {"type": "str"},
    "apiTimeout": {"type": "int", "min": 5000, "max": 120000},
    "refreshInterval": {"type": "int", "min": 5000, "max": 300000},
    "maxTimelineEvents": {"type": "int", "min": 100, "max": 10000},
    "logLevel": {"type": "str", "allowed": ["error", "warn", "info", "debug"]},
}

def validate_setting(key: str, value) -> tuple[bool, any]:
    """Validate and coerce setting value"""
    if key not in VALID_SETTINGS:
        return False, f"Unknown setting: {key}"

    spec = VALID_SETTINGS[key]

    if spec["type"] == "bool":
        if isinstance(value, bool):
            return True, value
        if isinstance(value, str):
            return True, value.lower() in ("true", "1", "yes", "on")
        return True, bool(value)

    if spec["type"] == "int":
        try:
            ival = int(value)
            if "min" in spec and ival < spec["min"]:
                return False, f"{key} must be >= {spec['min']}"
            if "max" in spec and ival > spec["max"]:
                return False, f"{key} must be <= {spec['max']}"
            return True, ival
        except (ValueError, TypeError):
            return False, f"{key} must be an integer"

    if spec["type"] == "str":
        sval = str(value)
        if "allowed" in spec and sval not in spec["allowed"]:
            return False, f"{key} must be one of: {', '.join(spec['allowed'])}"
        return True, sval

    return True, value


# Settings API endpoints
@app.get("/api/settings")
def get_settings():
    """Get settings with explicit allowlist - only return known safe settings."""
    # Only return settings that are explicitly in VALID_SETTINGS (no sensitive keys exposed)
    with db() as c:
        rows = c.execute("SELECT key, value FROM settings").fetchall()
        result = {}
        for r in rows:
            key = r["key"]
            val = r["value"]
            # Only return keys that are in VALID_SETTINGS allowlist
            if key not in VALID_SETTINGS:
                continue
            # Coerce types
            spec = VALID_SETTINGS[key]
            if spec["type"] == "bool":
                result[key] = val.lower() in ("true", "1", "yes", "on")
            elif spec["type"] == "int":
                try:
                    result[key] = int(val)
                except:
                    result[key] = val
            else:
                result[key] = val
        return jsonify(result)


@app.post("/api/settings")
def save_settings():
    data = request.json or {}
    errors = []
    validated = {}

    for key, value in data.items():
        ok, result = validate_setting(key, value)
        if not ok:
            errors.append(result)
        else:
            validated[key] = result

    if errors:
        return error_response("Validation failed", "VALIDATION_ERROR", details=errors, status=400)

    with db() as c:
        for key, value in validated.items():
            c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?,?)",
                      (key, str(value)))

    return jsonify(ok=True, saved=validated)


@app.post("/api/settings/reset")
def reset_settings():
    with db() as c:
        c.execute("DELETE FROM settings")
    return jsonify(ok=True)


# ============================================================
# Environment Variables API Endpoints (/api/env)
# ============================================================

@app.get("/api/env")
def api_list_env():
    """List all environment variables for a project (masked values)"""
    project = request.args.get("project", "General").strip() or "General"

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        rows = c.execute(
            "SELECT id, project, key, value_masked, created, updated FROM env_vars WHERE project=? ORDER BY key",
            (project,)
        ).fetchall()

        result = [dict(row) for row in rows]

    return jsonify({
        "data": result,
        "meta": {
            "total": len(result),
            "project": project
        }
    })


@app.post("/api/env")
def api_create_env():
    """Create a new environment variable"""
    data = request.json or {}
    project = data.get("project", "General").strip() or "General"
    key = data.get("key", "").strip()
    value = data.get("value", "")

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    if not key:
        return error_response("Key is required", "VALIDATION_ERROR", status=400)

    if value == "":
        return error_response("Value is required", "VALIDATION_ERROR", status=400)

    # Validate key format
    import re
    if not re.match(r'^[A-Z_][A-Z0-9_]*$', key):
        return error_response("Key must be uppercase with underscores only (e.g., API_KEY)", "VALIDATION_ERROR", status=400)

    try:
        value_encrypted = encrypt_value(value)
        value_masked = mask_value(value)

        conn = db()
        try:
            cursor = conn.execute("""INSERT INTO env_vars(project, key, value_encrypted, value_masked)
                                     VALUES(?,?,?,?)""",
                                  (project, key, value_encrypted, value_masked))
            env_id = cursor.lastrowid
            conn.commit()
        finally:
            conn.close()

        return jsonify({
            "data": {
                "id": env_id,
                "project": project,
                "key": key,
                "value_masked": value_masked,
                "created": now()
            }
        }), 201

    except sqlite3.IntegrityError:
        return error_response(f"Environment variable '{key}' already exists for this project", "CONFLICT", status=409)
    except Exception as e:
        return error_response(f"Failed to create environment variable: {str(e)}", "INTERNAL_ERROR", status=500)


@app.put("/api/env/<int:env_id>")
@app.patch("/api/env/<int:env_id>")
def api_update_env(env_id: int):
    """Update an environment variable"""
    data = request.json or {}
    project = data.get("project", "General").strip() or "General"
    key = data.get("key", "").strip()
    value = data.get("value", "")

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        # Check if env var exists and belongs to project
        row = c.execute("SELECT * FROM env_vars WHERE id=? AND project=?", (env_id, project)).fetchone()
        if not row:
            return error_response("Environment variable not found", "NOT_FOUND", status=404)

        # If key is being changed, validate and check for conflicts
        if key and key != row["key"]:
            if not re.match(r'^[A-Z_][A-Z0-9_]*$', key):
                return error_response("Key must be uppercase with underscores only (e.g., API_KEY)", "VALIDATION_ERROR", status=400)
            existing = c.execute("SELECT id FROM env_vars WHERE project=? AND key=? AND id!=?",
                               (project, key, env_id)).fetchone()
            if existing:
                return error_response(f"Environment variable '{key}' already exists for this project", "CONFLICT", status=409)
        else:
            key = row["key"]

        # Update value if provided
        if value != "":
            value_encrypted = encrypt_value(value)
            value_masked = mask_value(value)
            c.execute("""UPDATE env_vars
                         SET key=?, value_encrypted=?, value_masked=?, updated=?
                         WHERE id=?""",
                      (key, value_encrypted, value_masked, now(), env_id))
        elif key != row["key"]:
            # Only key changed
            c.execute("""UPDATE env_vars
                         SET key=?, updated=?
                         WHERE id=?""",
                      (key, now(), env_id))
        else:
            return error_response("No changes provided", "VALIDATION_ERROR", status=400)

        updated_row = c.execute("SELECT id, project, key, value_masked, created, updated FROM env_vars WHERE id=?",
                               (env_id,)).fetchone()

    return jsonify({"data": dict(updated_row)})


@app.delete("/api/env/<int:env_id>")
def api_delete_env(env_id: int):
    """Delete an environment variable"""
    project = request.args.get("project", "General").strip() or "General"

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        row = c.execute("SELECT key FROM env_vars WHERE id=? AND project=?", (env_id, project)).fetchone()
        if not row:
            return error_response("Environment variable not found", "NOT_FOUND", status=404)

        c.execute("DELETE FROM env_vars WHERE id=? AND project=?", (env_id, project))

    return jsonify(ok=True, message=f"Environment variable '{row['key']}' deleted")


@app.post("/api/env/decrypt")
def api_decrypt_env():
    """Decrypt an environment variable value (for authorized use only)"""
    # Require workspace API key authentication - key comes from secure source (env var or file)
    # NOT from the settings database which can be modified unauthenticated
    api_key = request.headers.get("X-API-Key", "").strip()
    if not api_key:
        return error_response("Missing X-API-Key header", "UNAUTHORIZED", status=401)

    # Use constant-time comparison to prevent timing attacks
    if not _verify_workspace_api_key(api_key):
        return error_response("Invalid workspace API key", "UNAUTHORIZED", status=401)

    data = request.json or {}
    project = data.get("project", "General").strip() or "General"
    env_id = data.get("id")
    key = data.get("key")

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        if env_id:
            row = c.execute("SELECT value_encrypted FROM env_vars WHERE id=? AND project=?",
                          (env_id, project)).fetchone()
        elif key:
            row = c.execute("SELECT value_encrypted FROM env_vars WHERE project=? AND key=?",
                          (project, key)).fetchone()
        else:
            return error_response("Either id or key required", "VALIDATION_ERROR", status=400)

        if not row:
            return error_response("Environment variable not found", "NOT_FOUND", status=404)

        try:
            value = decrypt_value(row["value_encrypted"])
            return jsonify({"value": value})
        except Exception as e:
            return error_response(f"Failed to decrypt value: {str(e)}", "INTERNAL_ERROR", status=500)


import re

@app.post("/api/agents/update-model")
def update_agent_model():
    data = request.json or {}
    agent_id = data.get("id", "")
    model = data.get("model", "")
    temperature = data.get("temperature")
    max_tokens = data.get("max_tokens")

    with db() as c:
        agent = c.execute("SELECT id FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not agent:
            return error_response("Unknown agent", "NOT_FOUND", status=404)

        updates = []
        params = []
        if model is not None:
            updates.append("model = ?")
            params.append(model if model else None)
        if temperature is not None:
            try:
                temp_val = float(temperature)
                if not 0 <= temp_val <= 2:
                    return error_response("Temperature must be between 0 and 2", "VALIDATION_ERROR", status=400)
                updates.append("temperature = ?")
                params.append(temp_val)
            except (ValueError, TypeError):
                return error_response("Invalid temperature value", "VALIDATION_ERROR", status=400)
        if max_tokens is not None:
            try:
                tokens_val = int(max_tokens)
                if not 1 <= tokens_val <= 100000:
                    return error_response("Max tokens must be between 1 and 100000", "VALIDATION_ERROR", status=400)
                updates.append("max_tokens = ?")
                params.append(tokens_val)
            except (ValueError, TypeError):
                return error_response("Invalid max_tokens value", "VALIDATION_ERROR", status=400)

        if updates:
            params.append(agent_id)
            c.execute(f"UPDATE agents SET {', '.join(updates)} WHERE id=?", params)

    return jsonify(ok=True)

@app.get("/api/system/info")
def system_info():
    import sys
    import flask
    import sqlite3 as sql

    with db() as c:
        # Get database size
        db_size = DB.stat().st_size if DB.exists() else 0
        db_size_str = f"{db_size / 1024:.1f} KB" if db_size < 1024*1024 else f"{db_size / (1024*1024):.1f} MB"

        # Get total records
        total = 0
        for table in ["agents", "tasks", "chat", "timeline"]:
            try:
                total += c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except:
                pass

        return jsonify({
            "version": "v2.4.0",
            "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            "flask_version": flask.__version__,
            "sqlite_version": sql.sqlite_version,
            "db_path": str(DB),
            "db_size": db_size_str,
            "total_records": total
        })

@app.post("/api/system/vacuum")
def vacuum_db():
    with db() as c:
        c.execute("VACUUM")
    return jsonify(ok=True)


# Agent-Provider Assignment Endpoints
@app.get("/api/agents/providers")
def api_agent_providers():
    """Get all agent-provider assignments"""
    from providers import get_all_agent_providers
    return jsonify(get_all_agent_providers())


@app.get("/api/agents/<agent_id>/provider")
def api_get_agent_provider(agent_id: str):
    """Get provider assignment for an agent"""
    from providers import get_agent_provider
    assignment = get_agent_provider(agent_id)
    if not assignment:
        return jsonify(agent_id=agent_id, provider_id=None, model="", provider=None)
    return jsonify(assignment)


@app.post("/api/agents/<agent_id>/provider")
def api_assign_agent_provider(agent_id: str):
    """Assign provider to agent"""
    from providers import assign_agent_provider, get_provider
    data = request.json or {}
    provider_id = data.get("provider_id", "").strip()
    model = data.get("model", "").strip()

    if not provider_id:
        return error_response("Provider ID required", "VALIDATION_ERROR", status=400)

    if not get_provider(provider_id):
        return error_response("Provider not found", "NOT_FOUND", status=404)

    # Verify agent exists
    with db() as c:
        agent = c.execute("SELECT id FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not agent:
            return error_response("Agent not found", "NOT_FOUND", status=404)

    success = assign_agent_provider(agent_id, provider_id, model)
    if not success:
        return error_response("Failed to assign provider", "INTERNAL_ERROR", status=500)

    return jsonify(ok=True, agent_id=agent_id, provider_id=provider_id)


@app.delete("/api/agents/<agent_id>/provider")
def api_remove_agent_provider(agent_id: str):
    """Remove provider assignment from agent"""
    from providers import remove_agent_provider
    remove_agent_provider(agent_id)
    return jsonify(ok=True)


@app.post("/api/timeline/clear")
def clear_timeline():
    data = request.json or {}
    confirm = data.get("confirm", False)
    backup = data.get("backup", True)

    if not confirm:
        count = 0
        with db() as c:
            count = c.execute("SELECT COUNT(*) FROM timeline").fetchone()[0]
        return error_response(
            "Confirmation required",
            "CONFIRMATION_REQUIRED",
            details={"requires_confirmation": True, "message": f"This will permanently delete {count} timeline events. This cannot be undone.", "count": count},
            status=400
        )

    # Optional backup before delete
    backup_file = None
    if backup:
        import shutil
        from datetime import datetime as dt
        backup_name = f"database.sqlite.timeline_backup_{dt.now().strftime('%Y%m%d_%H%M%S')}"
        backup_path = ROOT / backup_name
        shutil.copy2(DB, backup_path)
        backup_file = backup_name

    with db() as c:
        count = c.execute("SELECT COUNT(*) FROM timeline").fetchone()[0]
        c.execute("DELETE FROM timeline")

    log_event("General", "Timeline cleared", f"Deleted {count} events" + (f", backup: {backup_file}" if backup_file else ""))
    return jsonify(ok=True, deleted=count, backup=backup_file)


# ============================================================
# Live Workspace API Endpoints
# ============================================================

@app.get("/api/live-workspace/agents")
def api_live_workspace_agents():
    """Get agents invited to a project with their live execution status"""
    project = request.args.get("project", "General")

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        # Get agents invited to this project
        agents = [dict(x) for x in c.execute("""
            SELECT a.* FROM agents a
            JOIN project_agents pa ON pa.agent_id = a.id
            WHERE pa.project = ? AND a.enabled = 1
            ORDER BY a.id
        """, (project,))]

        # Get latest event for each agent
        agent_events = {}
        for agent in agents:
            row = c.execute("""
                SELECT * FROM agent_events
                WHERE project=? AND agent_id=?
                ORDER BY created DESC LIMIT 1
            """, (project, agent["id"])).fetchone()
            if row:
                agent_events[agent["id"]] = dict(row)

        # Get current task execution for each agent
        agent_executions = {}
        for agent in agents:
            row = c.execute("""
                SELECT * FROM task_executions
                WHERE project=? AND agent_id=? AND status='running'
                ORDER BY started DESC LIMIT 1
            """, (project, agent["id"])).fetchone()
            if row:
                agent_executions[agent["id"]] = dict(row)

    return jsonify({
        "project": project,
        "agents": [
            {
                **agent,
                "live_status": get_agent_live_status(agent["id"], agent_events.get(agent["id"]), agent_executions.get(agent["id"])),
                "current_task": agent_executions.get(agent["id"]),
                "last_event": agent_events.get(agent["id"])
            }
            for agent in agents
        ]
    })


@app.get("/api/live-workspace/runner/status")
def api_live_workspace_runner_status():
    """Get task runner status"""
    from task_runner import get_runner
    runner = get_runner()

    with db() as c:
        # Get running executions
        running = [dict(x) for x in c.execute("""
            SELECT * FROM task_executions
            WHERE status='running'
            ORDER BY started DESC
        """)]

        # Get queue status (pending tasks with running executions)
        pending = [dict(x) for x in c.execute("""
            SELECT t.*, te.id as execution_id FROM tasks t
            LEFT JOIN task_executions te ON te.task_id = t.id AND te.status='running'
            WHERE t.status='pending'
            ORDER BY t.created DESC LIMIT 20
        """)]

        # Count pending tasks in the durable queue
        queue_size = c.execute("SELECT COUNT(*) FROM task_queue WHERE status='pending'").fetchone()[0]

    return jsonify({
        "running": runner.running,
        "current_task": {
            "execution_id": runner.current_context.execution_id if runner.current_context else None,
            "task_id": runner.current_context.task_id if runner.current_context else None,
            "project": runner.current_context.project if runner.current_context else None,
            "agent_id": runner.current_context.agent_id if runner.current_context else None,
        } if runner.current_context else None,
        "queue_size": queue_size,
        "running_executions": running,
        "pending_tasks": pending,
    })


@app.post("/api/live-workspace/task/<int:execution_id>/cancel")
def api_live_workspace_task_cancel(execution_id: int):
    """Cancel a running task execution"""
    project = request.args.get("project", "General")

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        execution = c.execute("SELECT * FROM task_executions WHERE id=? AND project=?",
                             (execution_id, project)).fetchone()
        if not execution:
            return error_response("Execution not found", "NOT_FOUND", status=404)

        if execution["status"] != "running":
            return error_response("Execution not running", "VALIDATION_ERROR", status=400)

        # Update execution status
        c.execute("""UPDATE task_executions
            SET status='cancelled', completed=?, error=?
            WHERE id=?""",
            (now(), "Cancelled by user", execution_id)
        )

        # Update task status
        c.execute("UPDATE tasks SET status='pending' WHERE id=?", (execution["task_id"],))

        # Emit cancellation event
        c.execute("""INSERT INTO agent_events
            (project, agent_id, event_type, payload, created)
            VALUES(?,?,?,?,?)""",
            (project, execution["agent_id"] or "system", "agent_failed",
             json.dumps({"task_id": execution["task_id"], "execution_id": execution_id,
                        "error": "Cancelled by user", "cancelled": True}), now())
        )

    # Signal runner to stop if it's the current task
    from task_runner import get_runner
    runner = get_runner()
    if runner.current_context and runner.current_context.execution_id == execution_id:
        runner.current_context.stop_flag.set()

    return jsonify(ok=True, message="Task cancelled")


def get_agent_live_status(agent_id: str, last_event: dict | None, current_execution: dict | None) -> dict:
    """Determine agent live status from events and executions"""
    if current_execution:
        return {
            "status": "working",
            "detail": f"Executing task #{current_execution['task_id']}",
            "since": current_execution["started"]
        }

    if last_event:
        event_type = last_event["event_type"]
        if event_type in ("agent_started", "planning"):
            return {"status": "planning", "detail": "Planning task", "since": last_event["created"]}
        elif event_type in ("file_read", "file_created", "file_modified", "code_output"):
            return {"status": "working", "detail": "Working on files", "since": last_event["created"]}
        elif event_type in ("command_started",):
            return {"status": "working", "detail": "Running commands", "since": last_event["created"]}
        elif event_type in ("test_result", "review_result"):
            return {"status": "testing", "detail": "Testing/Reviewing", "since": last_event["created"]}
        elif event_type == "agent_completed":
            return {"status": "completed", "detail": "Task completed", "since": last_event["created"]}
        elif event_type == "agent_failed":
            return {"status": "failed", "detail": "Task failed", "since": last_event["created"]}

    return {"status": "idle", "detail": "Waiting for task", "since": None}


@app.get("/api/live-workspace/events")
def api_live_workspace_events():
    """Get agent events for a project (SSE or polling)"""
    project = request.args.get("project", "General")
    since = request.args.get("since")  # timestamp or event ID
    limit = min(int(request.args.get("limit", 100)), 500)

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    query = "SELECT * FROM agent_events WHERE project=?"
    params = [project]

    if since:
        # Try as event ID first, then as timestamp
        try:
            since_id = int(since)
            query += " AND id > ?"
            params.append(since_id)
        except ValueError:
            query += " AND created > ?"
            params.append(since)

    query += " ORDER BY id DESC LIMIT ?"
    params.append(limit)

    with db() as c:
        events = [dict(x) for x in c.execute(query, params)]
        # Parse payload JSON
        for event in events:
            try:
                event["payload"] = json.loads(event["payload"])
            except:
                event["payload"] = {}

    return jsonify({
        "project": project,
        "events": list(reversed(events))  # Oldest first for display
    })


@app.get("/api/live-workspace/events/stream")
def api_live_workspace_events_stream():
    """SSE stream for live agent events"""
    project = request.args.get("project", "General")

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    def event_stream():
        last_id = 0
        yield ": connected\n\n"
        while True:
            try:
                with db() as c:
                    row = c.execute("""
                        SELECT * FROM agent_events
                        WHERE project=? AND id > ?
                        ORDER BY id ASC LIMIT 50
                    """, (project, last_id)).fetchall()

                    for event_row in row:
                        event = dict(event_row)
                        last_id = event["id"]
                        try:
                            event["payload"] = json.loads(event["payload"])
                        except:
                            event["payload"] = {}
                        yield f"data: {json.dumps(event)}\n\n"

                time.sleep(1)  # Poll interval
            except GeneratorExit:
                break
            except Exception as e:
                yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"
                time.sleep(5)

    return Response(event_stream(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/live-workspace/files")
def api_live_workspace_files():
    """Get file changes for live code viewer"""
    project = request.args.get("project", "General")
    agent_id = request.args.get("agent_id")
    since = request.args.get("since")
    limit = min(int(request.args.get("limit", 50)), 200)

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    query = "SELECT * FROM file_changes WHERE project=?"
    params = [project]

    if agent_id:
        query += " AND agent_id=?"
        params.append(agent_id)

    if since:
        try:
            since_id = int(since)
            query += " AND id > ?"
            params.append(since_id)
        except ValueError:
            query += " AND created > ?"
            params.append(since)

    query += " ORDER BY id DESC LIMIT ?"
    params.append(limit)

    with db() as c:
        changes = [dict(x) for x in c.execute(query, params)]
        # Redact secrets from content
        for change in changes:
            if change["content_after"]:
                change["content_after"] = redact_secrets(change["content_after"])
            if change["content_before"]:
                change["content_before"] = redact_secrets(change["content_before"])
            if change["diff"]:
                change["diff"] = redact_secrets(change["diff"])

    return jsonify({
        "project": project,
        "changes": list(reversed(changes))
    })


@app.get("/api/live-workspace/files/stream")
def api_live_workspace_files_stream():
    """SSE stream for live file changes"""
    project = request.args.get("project", "General")
    agent_id = request.args.get("agent_id")

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    def event_stream():
        last_id = 0
        yield ": connected\n\n"
        while True:
            try:
                with db() as c:
                    query = "SELECT * FROM file_changes WHERE project=? AND id > ?"
                    params = [project, last_id]
                    if agent_id:
                        query += " AND agent_id=?"
                        params.append(agent_id)
                    query += " ORDER BY id ASC LIMIT 20"

                    rows = c.execute(query, params).fetchall()

                    for row in rows:
                        change = dict(row)
                        last_id = change["id"]
                        if change["content_after"]:
                            change["content_after"] = redact_secrets(change["content_after"])
                        if change["content_before"]:
                            change["content_before"] = redact_secrets(change["content_before"])
                        if change["diff"]:
                            change["diff"] = redact_secrets(change["diff"])
                        yield f"data: {json.dumps(change)}\n\n"

                time.sleep(1)
            except GeneratorExit:
                break
            except Exception as e:
                yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"
                time.sleep(5)

    return Response(event_stream(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/live-workspace/workspace")
def api_live_workspace_config():
    """Get project workspace configuration"""
    project = request.args.get("project", "General")

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        row = c.execute("SELECT * FROM project_workspaces WHERE project=?", (project,)).fetchone()

    if not row:
        # Return default workspace config
        workspace_path = str(ROOT / "workspaces" / project)
        return jsonify({
            "project": project,
            "workspace_path": workspace_path,
            "preview_port": None,
            "preview_pid": None,
            "preview_url": None,
            "project_type": None,
            "preview_command": None,
            "configured": False
        })

    cfg = dict(row) | {"configured": True}
    pid = cfg.get("preview_pid")
    if pid:
        try:
            os.kill(int(pid), 0)
        except (ProcessLookupError, PermissionError, OSError, ValueError):
            cfg["preview_pid"] = None
            cfg["preview_port"] = None
            cfg["preview_url"] = None
    return jsonify(cfg)


@app.post("/api/live-workspace/workspace")
def api_live_workspace_configure():
    """Configure project workspace"""
    project = request.args.get("project", "General")
    data = request.json or {}

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    workspace_path = data.get("workspace_path", "").strip()
    preview_command = data.get("preview_command", "").strip()
    project_type = data.get("project_type", "").strip() or None
    preview_port = data.get("preview_port")

    if not workspace_path:
        return error_response("Workspace path required", "VALIDATION_ERROR", status=400)

    # Validate workspace path is within allowed directory
    allowed_root = ROOT / "workspaces"
    try:
        workspace_path_obj = Path(workspace_path).resolve()
        if not str(workspace_path_obj).startswith(str(allowed_root.resolve())):
            return error_response("Workspace path must be within project workspaces directory", "VALIDATION_ERROR", status=400)
    except Exception:
        return error_response("Invalid workspace path", "VALIDATION_ERROR", status=400)

    # Create workspace directory if it doesn't exist
    workspace_path_obj.mkdir(parents=True, exist_ok=True)

    with db() as c:
        c.execute("""INSERT OR REPLACE INTO project_workspaces
            (project, workspace_path, preview_command, project_type, preview_port, updated)
            VALUES(?,?,?,?,?,?)""",
            (project, str(workspace_path_obj), preview_command, project_type, preview_port, now())
        )

    return jsonify(ok=True, workspace_path=str(workspace_path_obj))


@app.post("/api/live-workspace/preview/start")
def api_live_workspace_preview_start():
    """Start preview server for project workspace"""
    project = request.args.get("project", "General")

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        row = c.execute("SELECT * FROM project_workspaces WHERE project=?", (project,)).fetchone()

    if not row:
        return error_response("Workspace not configured. Configure workspace first.", "NOT_CONFIGURED", status=400)

    workspace_path = row["workspace_path"]
    preview_command = row["preview_command"]
    project_type = row["project_type"]

    if not preview_command and not project_type:
        return error_response("Preview command or project type required", "VALIDATION_ERROR", status=400)

    # Find available port
    import socket
    def find_free_port(start=8766, end=8866):
        for port in range(start, end):
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.bind(('127.0.0.1', port))
                    return port
            except OSError:
                continue
        return None

    port = find_free_port()
    if not port:
        return error_response("No available ports for preview", "NO_PORTS_AVAILABLE", status=500)

    # Build command based on project type
    if project_type == "static":
        cmd = ["python3", "-m", "http.server", str(port)]
    elif project_type == "node":
        cmd = ["npm", "run", "dev"] if preview_command else ["npx", "vite", "--port", str(port)]
    elif project_type == "python":
        cmd = preview_command.split() if preview_command else ["python3", "-m", "http.server", str(port)]
    else:
        cmd = preview_command.split() if preview_command else ["python3", "-m", "http.server", str(port)]

    # Start preview process
    import subprocess
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=workspace_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True
        )

        preview_url = f"http://127.0.0.1:{port}"

        with db() as c:
            c.execute("""UPDATE project_workspaces
                SET preview_port=?, preview_pid=?, preview_url=?, updated=?
                WHERE project=?""",
                (port, proc.pid, preview_url, now(), project)
            )

        return jsonify(ok=True, preview_url=preview_url, port=port, pid=proc.pid)
    except Exception as e:
        return error_response(f"Failed to start preview: {str(e)}", "PREVIEW_START_FAILED", status=500)


@app.post("/api/live-workspace/preview/stop")
def api_live_workspace_preview_stop():
    """Stop preview server for project workspace"""
    project = request.args.get("project", "General")

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        row = c.execute("SELECT * FROM project_workspaces WHERE project=?", (project,)).fetchone()

    if not row or not row["preview_pid"]:
        return jsonify(ok=True, message="No preview running")

    try:
        import os
        os.kill(row["preview_pid"], 9)  # SIGKILL
    except ProcessLookupError:
        pass
    except Exception as e:
        return error_response(f"Failed to stop preview: {str(e)}", "PREVIEW_STOP_FAILED", status=500)

    with db() as c:
        c.execute("""UPDATE project_workspaces
            SET preview_port=NULL, preview_pid=NULL, preview_url=NULL, updated=?
            WHERE project=?""",
            (now(), project)
        )

    return jsonify(ok=True)


@app.get("/api/live-workspace/task-executions")
def api_live_workspace_task_executions():
    """Get task executions for a project"""
    project = request.args.get("project", "General")
    limit = min(int(request.args.get("limit", 50)), 200)

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        executions = [dict(x) for x in c.execute("""
            SELECT * FROM task_executions
            WHERE project=?
            ORDER BY id DESC LIMIT ?
        """, (project, limit))]

    return jsonify({
        "project": project,
        "executions": executions
    })


@app.post("/api/live-workspace/task/<int:task_id>/start")
def api_live_workspace_task_start(task_id: int):
    """Start task execution using the task runner"""
    project = request.args.get("project", "General")
    data = request.json or {}
    agent_id = data.get("agent_id", "")

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        task = c.execute("SELECT * FROM tasks WHERE id=? AND project=?", (task_id, project)).fetchone()
        if not task:
            return error_response("Task not found", "NOT_FOUND", status=404)

        # Verify agent exists and is enabled
        agent = c.execute("SELECT * FROM agents WHERE id=? AND enabled=1", (agent_id,)).fetchone()
        if not agent:
            return error_response("Agent not found or disabled", "NOT_FOUND", status=404)

        # Check agent has provider assignment
        from providers import get_agent_provider
        assignment = get_agent_provider(agent_id)
        if not assignment:
            return error_response("Agent has no provider assigned. Configure in Provider Manager.", "VALIDATION_ERROR", status=400)

    # Submit to task runner
    from task_runner import get_runner
    runner = get_runner()
    success = runner.submit_task(task_id, project, agent_id)

    if not success:
        return error_response("Failed to submit task (already running or invalid state)", "VALIDATION_ERROR", status=400)

    return jsonify(ok=True, message="Task submitted for execution")


@app.post("/api/live-workspace/task/<int:execution_id>/complete")
def api_live_workspace_task_complete(execution_id: int):
    """Mark task execution as completed"""
    project = request.args.get("project", "General")
    data = request.json or {}
    status = data.get("status", "completed")  # completed or failed
    error = data.get("error", "")
    output = data.get("output", "")

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    with db() as c:
        execution = c.execute("SELECT * FROM task_executions WHERE id=? AND project=?",
                             (execution_id, project)).fetchone()
        if not execution:
            return error_response("Execution not found", "NOT_FOUND", status=404)

        agent_id = execution["agent_id"]

        c.execute("""UPDATE task_executions
            SET status=?, completed=?, error=?, output=?
            WHERE id=?""",
            (status, now(), error, output, execution_id)
        )

        # Emit completion event
        event_type = "agent_completed" if status == "completed" else "agent_failed"
        c.execute("""INSERT INTO agent_events
            (project, agent_id, event_type, payload, created)
            VALUES(?,?,?,?,?)""",
            (project, agent_id or "system", event_type,
             json.dumps({"task_id": execution["task_id"], "execution_id": execution_id,
                        "error": error, "output": output}), now())
        )

    return jsonify(ok=True)


@app.post("/api/live-workspace/file-change")
def api_live_workspace_file_change():
    """Record a file change (called by agent during execution)"""
    project = request.args.get("project", "General")
    data = request.json or {}

    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    agent_id = data.get("agent_id", "")
    file_path = data.get("file_path", "").strip()
    change_type = data.get("change_type", "modified")  # created, modified, deleted
    content_before = data.get("content_before", "")
    content_after = data.get("content_after", "")
    diff = data.get("diff", "")
    language = data.get("language", "")

    if not file_path:
        return error_response("File path required", "VALIDATION_ERROR", status=400)

    # Validate file path is within workspace
    with db() as c:
        workspace_row = c.execute("SELECT workspace_path FROM project_workspaces WHERE project=?",
                                  (project,)).fetchone()
        if workspace_row:
            workspace_path = Path(workspace_row["workspace_path"])
            try:
                file_path_obj = (workspace_path / file_path).resolve()
                if not str(file_path_obj).startswith(str(workspace_path.resolve())):
                    return error_response("File path outside workspace", "VALIDATION_ERROR", status=400)
            except Exception:
                return error_response("Invalid file path", "VALIDATION_ERROR", status=400)

    # Detect language from file extension if not provided
    if not language:
        import mimetypes
        language = mimetypes.guess_type(file_path)[0] or "text"
        if language.startswith("text/"):
            language = language[5:]

    with db() as c:
        c.execute("""INSERT INTO file_changes
            (project, agent_id, file_path, change_type, content_before, content_after, diff, language, created)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (project, agent_id, file_path, change_type, content_before, content_after, diff, language, now())
        )

        # Also emit agent event
        event_type_map = {"created": "file_created", "modified": "file_modified", "deleted": "file_read"}
        c.execute("""INSERT INTO agent_events
            (project, agent_id, event_type, payload, created)
            VALUES(?,?,?,?,?)""",
            (project, agent_id, event_type_map.get(change_type, "file_modified"),
             json.dumps({"file_path": file_path, "language": language}), now())
        )

    return jsonify(ok=True)


@app.post("/api/chat/send")
def api_chat_send():
    """Send a chat message and optionally trigger agent task"""
    data = request.json or {}
    message = data.get("message", "").strip()
    project = data.get("project", "General").strip() or "General"
    agent_id = data.get("agent_id", "").strip()
    sender = data.get("sender", "Owner").strip() or "Owner"

    if not message:
        return error_response("Empty message", "VALIDATION_ERROR", status=400)

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    # Validate agent invitation before inserting chat message
    if agent_id:
        with db() as c:
            # Verify agent is invited to this project
            project_agent = c.execute("SELECT 1 FROM project_agents WHERE project=? AND agent_id=?",
                                      (project, agent_id)).fetchone()
            if not project_agent:
                return error_response("Agent not invited to this project", "VALIDATION_ERROR", status=400)

    # Save user message to chat
    with db() as conn:
        cur = conn.cursor()
        cur.execute("INSERT INTO chat(project,sender,message,created) VALUES(?,?,?,?)",
                  (project, sender, message, now()))

    # If agent_id provided, create a task for that agent
    task_id = None
    if agent_id:
        # Verify agent exists and is enabled
        with db() as c:
            agent = c.execute("SELECT * FROM agents WHERE id=? AND enabled=1", (agent_id,)).fetchone()
            if not agent:
                return error_response("Agent not found or disabled", "NOT_FOUND", status=404)

            # Check agent has provider assignment
            from providers import get_agent_provider
            assignment = get_agent_provider(agent_id)
            if not assignment:
                return error_response("Agent has no provider assigned. Configure in Provider Manager.", "VALIDATION_ERROR", status=400)

            # Check agent is invited to this project
            project_agent = c.execute("SELECT 1 FROM project_agents WHERE project=? AND agent_id=?",
                                      (project, agent_id)).fetchone()
            if not project_agent:
                return error_response("Agent not invited to this project", "VALIDATION_ERROR", status=400)

        # Create task
        with db() as c:
            cur = c.execute("INSERT INTO tasks(project,task,status,created) VALUES(?,?,?,?)",
                            (project, message, "pending", now()))
            task_id = cur.lastrowid

            # Also add to chat as agent message
            c.execute("INSERT INTO chat(project,sender,message,created) VALUES(?,?,?,?)",
                      (project, agent["name"], f"Task created: {message}", now()))

        log_event(project, "Task created for agent", f"{agent['name']}: {message}")

    return jsonify(ok=True, task_id=task_id, message="Message sent")


@app.post("/api/live-workspace/agents/invite")
def api_live_workspace_invite_agent():
    """Invite an agent to a project workspace"""
    data = request.json or {}
    project = data.get("project", "General").strip() or "General"
    agent_id = data.get("agent_id", "").strip()

    if not agent_id:
        return error_response("Agent ID required", "VALIDATION_ERROR", status=400)

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    # Verify agent exists
    with db() as c:
        agent = c.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not agent:
            return error_response("Agent not found", "NOT_FOUND", status=404)

        # Check if already invited
        existing = c.execute("SELECT 1 FROM project_agents WHERE project=? AND agent_id=?",
                             (project, agent_id)).fetchone()
        if existing:
            return jsonify(ok=True, message="Agent already invited to project")

        # Add agent to project
        c.execute("INSERT INTO project_agents(project, agent_id, invited_at) VALUES(?,?,?)",
                  (project, agent_id, now()))

    return jsonify(ok=True, message=f"Agent {agent['name']} invited to project")


# ============================================================
# Projects API (/api/projects/create)
# ============================================================

@app.get("/api/workspace/files")
def api_workspace_files():
    """List actual project files from workspace directory (not file_changes DB)"""
    project = request.args.get("project", "General").strip() or "General"
    path = request.args.get("path", "").strip()  # Optional subdirectory path

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    # Get workspace path from config or use default
    with db() as c:
        row = c.execute("SELECT workspace_path FROM project_workspaces WHERE project=?", (project,)).fetchone()

    if row and row["workspace_path"]:
        workspace_root = Path(row["workspace_path"])
    else:
        workspace_root = ROOT / "workspaces" / project

    # Ensure workspace exists
    if not workspace_root.exists():
        workspace_root.mkdir(parents=True, exist_ok=True)

    # Resolve target path
    if path:
        try:
            target_path = (workspace_root / path).resolve()
            # Security: ensure path is within workspace
            if not str(target_path).startswith(str(workspace_root.resolve())):
                return error_response("Path outside workspace", "VALIDATION_ERROR", status=400)
        except Exception:
            return error_response("Invalid path", "VALIDATION_ERROR", status=400)
    else:
        target_path = workspace_root

    if not target_path.exists():
        return error_response("Path not found", "NOT_FOUND", status=404)

    # List files
    files = []
    try:
        for item in sorted(target_path.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            stat = item.stat()
            rel_path = item.relative_to(workspace_root)
            files.append({
                "name": item.name,
                "path": str(rel_path),
                "is_dir": item.is_dir(),
                "size": stat.st_size if item.is_file() else 0,
                "modified": datetime.fromtimestamp(stat.st_mtime).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z"),
            })
    except PermissionError:
        return error_response("Permission denied", "FORBIDDEN", status=403)

    return jsonify({
        "project": project,
        "path": path,
        "files": files,
        "meta": {
            "total": len(files),
            "workspace_root": str(workspace_root)
        }
    })


# ============================================================
# Projects API (/api/projects/create, /api/plan/preview)
# ============================================================

@app.post("/api/projects/create")
def api_projects_create():
    """
    Create a new project and trigger Atlas (Architect agent) for initial planning.
    This is the main project creation pipeline entry point.
    Returns project info with generated plan.
    """
    data = request.json or {}
    prompt = data.get("prompt", "").strip()
    project_name = data.get("project_name", "").strip()
    description = data.get("description", "").strip()
    provider_id = data.get("provider_id", "").strip()
    model = data.get("model", "").strip()

    if not prompt:
        return error_response("Prompt required", "VALIDATION_ERROR", status=400)

    # Derive project name if not provided
    if not project_name:
        # Generate from prompt (Python equivalent of dashboard JS logic)
        import re
        words = re.sub(r'[^a-z0-9 ]', ' ', prompt.lower()).strip().split()
        words = [w for w in words if w][:3]
        if words:
            project_name = '-'.join(words)[:64]
        else:
            project_name = f"project-{str(int(time.time()))[-4:]}"

    # Validate project name
    valid, msg = validate_project_name(project_name)
    if not valid:
        return error_response(msg, "VALIDATION_ERROR", status=400)

    # Use Atlas (architect agent) for planning
    from providers import get_agent_provider, complete_with_provider, CompletionRequest

    # Check if Atlas has a provider assigned
    atlas_assignment = get_agent_provider("atlas")
    if not atlas_assignment:
        return error_response("Atlas agent has no provider assigned. Configure in Provider Manager.", "VALIDATION_ERROR", status=400)

    provider_id = provider_id or atlas_assignment["provider_id"]
    model = model or atlas_assignment.get("model") or ""

    # Build planning prompt for Atlas
    system_prompt = """You are Atlas, the Architect agent. Your role is to analyze user requirements and create a structured implementation plan with detailed task breakdown for multi-agent execution.

Given a user's project prompt, create a comprehensive plan that includes:
1. Project type detection (static, node, python, etc.)
2. File structure plan with detailed specifications
3. Key components/features to implement
4. Technical approach and architecture decisions
5. Estimated complexity
6. DETAILED TASK BREAKDOWN for multi-agent pipeline execution

Return a JSON object with this exact structure:
{
  "project_type": "static|node|python|other",
  "summary": "Brief 1-2 sentence summary",
  "files": [
    {"path": "index.html", "type": "html", "description": "Main landing page", "priority": "high", "agent": "forge", "dependencies": []},
    {"path": "style.css", "type": "css", "description": "Styling", "priority": "high", "agent": "forge", "dependencies": ["index.html"]},
    {"path": "script.js", "type": "js", "description": "Interactivity", "priority": "high", "agent": "forge", "dependencies": ["index.html", "style.css"]}
  ],
  "features": ["feature1", "feature2", "feature3"],
  "tech_stack": ["HTML", "CSS", "JavaScript"],
  "complexity": "low|medium|high",
  "estimated_files": 5,
  "warnings": [],
  "tasks": [
    {
      "id": "task-1",
      "title": "Setup project structure and configuration",
      "description": "Create package.json, tsconfig.json, and project directory structure",
      "agent": "forge",
      "priority": "critical",
      "estimated_minutes": 5,
      "dependencies": [],
      "files_to_create": ["package.json", "tsconfig.json"],
      "acceptance_criteria": ["package.json has correct dependencies", "tsconfig.json configured for React+TS"]
    },
    {
      "id": "task-2",
      "title": "Create main App component with TypeScript",
      "description": "Build the root React component with proper TypeScript types",
      "agent": "forge",
      "priority": "high",
      "estimated_minutes": 10,
      "dependencies": ["task-1"],
      "files_to_create": ["src/App.tsx", "src/types.ts"],
      "acceptance_criteria": ["App.tsx compiles without errors", "Types defined for Task interface"]
    }
  ],
  "task_breakdown_summary": {
    "total_tasks": 8,
    "by_agent": {"forge": 6, "sentinel": 1, "pulse": 1},
    "by_priority": {"critical": 2, "high": 4, "medium": 2, "low": 0},
    "estimated_total_minutes": 45,
    "parallelizable_groups": [["task-1"], ["task-2", "task-3"], ["task-4", "task-5"]]
  }
}

IMPORTANT RULES:
- tasks array MUST contain 5-15 tasks for a typical project
- Each task must have: id, title, description, agent (forge|sentinel|pulse|vault|deploy), priority (critical|high|medium|low), estimated_minutes (integer), dependencies (array of task IDs), files_to_create (array of file paths), acceptance_criteria (array of strings)
- Agents: forge=coder, sentinel=reviewer, pulse=tester, vault=security, deploy=deployment
- Dependencies must form a valid DAG (no cycles)
- Parallelizable_groups shows which tasks can run in parallel
- Priority critical tasks must complete first
- Return ONLY valid JSON, no markdown formatting"""

    user_prompt = f"Project: {project_name}\n\nUser Request: {prompt}\n\nCreate a structured implementation plan with detailed task breakdown as JSON."

    try:
        request_obj = CompletionRequest(
            prompt=user_prompt,
            model=model,
            temperature=0.3,  # Low temperature for structured output
            max_tokens=4096,
            system_prompt=system_prompt,
            agent_id="atlas",
        )

        result = complete_with_provider(provider_id, request_obj)

        if not result.success:
            # Return a fallback plan if provider fails
            fallback_plan = generate_fallback_plan(prompt, project_name)
            plan = fallback_plan
            generated_by = "fallback"
            meta = {
                "generated_by": "fallback",
                "provider": provider_id,
                "model": model,
                "note": "Provider call failed, using fallback plan"
            }
        else:
            # Parse the JSON response
            import json
            try:
                plan = json.loads(result.content)
                # Validate plan structure
                required_keys = ["project_type", "summary", "files", "features", "tech_stack", "complexity", "estimated_files"]
                for key in required_keys:
                    if key not in plan:
                        plan[key] = [] if key in ["files", "features", "tech_stack", "warnings"] else ("medium" if key == "complexity" else 0)

                plan["warnings"] = plan.get("warnings", [])
                generated_by = "atlas"
                meta = {
                    "generated_by": "atlas",
                    "provider": provider_id,
                    "model": result.model,
                    "latency_ms": result.latency_ms
                }
            except json.JSONDecodeError:
                # Fallback if response isn't valid JSON
                fallback_plan = generate_fallback_plan(prompt, project_name)
                plan = fallback_plan
                generated_by = "fallback"
                meta = {
                    "generated_by": "fallback",
                    "provider": provider_id,
                    "model": model,
                    "note": "Failed to parse Atlas response, using fallback plan"
                }

    except Exception as e:
        fallback_plan = generate_fallback_plan(prompt, project_name)
        plan = fallback_plan
        generated_by = "fallback"
        meta = {
            "generated_by": "fallback",
            "note": f"Error generating plan: {str(e)}"
        }

    # Now create the project in the database
    with db() as c:
        # Check if project exists (including archived)
        existing = c.execute("SELECT name, archived FROM projects WHERE name=?", (project_name,)).fetchone()
        if existing:
            if existing["archived"]:
                # Unarchive it
                c.execute("UPDATE projects SET archived=0, description=? WHERE name=?", (description or prompt[:180], project_name))
                log_event(project_name, "Project restored", description or "Restored from archive")
                restored = True
            else:
                return error_response("Project already exists", "CONFLICT", status=409)
        else:
            # Create in projects table
            c.execute("INSERT INTO projects(name, description, created) VALUES(?,?,?)",
                      (project_name, description or prompt[:180], now()))
            restored = False

        # Create workspace directory
        workspace_path = str(ROOT / "workspaces" / project_name)
        Path(workspace_path).mkdir(parents=True, exist_ok=True)

        # Create project workspace config with detected project type
        project_type = plan.get("project_type", "static")
        c.execute("""INSERT OR REPLACE INTO project_workspaces
            (project, workspace_path, preview_command, project_type, preview_port, preview_pid, preview_url, updated)
            VALUES (?, ?, '', ?, 0, 0, '', ?)
            ON CONFLICT(project) DO UPDATE SET
                workspace_path=excluded.workspace_path,
                project_type=excluded.project_type,
                updated=excluded.updated""",
            (project_name, workspace_path, project_type, now()))

        # Create initial task for the plan
        task_description = f"Project initialized: {prompt[:180]}"
        c.execute("INSERT INTO tasks(project,task,status,created) VALUES(?,?,?,?)",
                  (project_name, task_description, "completed", now()))

    log_event(project_name, "Project created", description or "New project initialized with Atlas plan")

    # Store the plan tasks in the tasks table for Forge to execute
    # This stores the full plan JSON in a task so Forge can pick it up
    from providers import execute_forge_task
    with db() as c:
        for task in plan.get("tasks", []):
            task_json = json.dumps(task)
            c.execute("INSERT INTO tasks(project,task,status,created) VALUES(?,?,?,?)",
                      (project_name, task_json, "pending", now()))

    return jsonify({
        "ok": True,
        "project": {
            "name": project_name,
            "description": description or prompt[:180],
            "workspace_path": workspace_path,
            "project_type": plan.get("project_type", "static"),
            "restored": restored
        },
        "plan": plan,
        "meta": meta
    })


@app.post("/api/projects/<project_name>/execute")
def api_projects_execute(project_name: str):
    """
    Execute the project plan using Forge (Coder agent) and other agents.
    This triggers the multi-agent pipeline execution with SSE streaming.
    """
    from providers import get_executable_tasks, execute_forge_task
    import json

    # Validate project access
    valid, msg = validate_project_access(project_name)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    # Get workspace path
    with db() as c:
        ws = c.execute("SELECT workspace_path FROM project_workspaces WHERE project=?", (project_name,)).fetchone()
        if not ws:
            return error_response("Project workspace not found", "NOT_FOUND", status=404)
        workspace_path = ws["workspace_path"]

    # Get executable tasks
    tasks = get_executable_tasks(project_name)

    if not tasks:
        return jsonify({
            "ok": True,
            "message": "No pending tasks to execute",
            "executed": 0
        })

    # For now, execute Forge tasks sequentially
    # In production, this would be an SSE stream
    executed = 0
    results = []

    for task in tasks:
        try:
            task_data = json.loads(task["task"])
            if task_data.get("agent") == "forge":
                # Update task status to in_progress
                with db() as c:
                    c.execute("UPDATE tasks SET status='in_progress' WHERE id=?", (task["id"],))

                # Execute the forge task
                success = execute_forge_task(str(task["id"]), workspace_path)

                # Update task status
                with db() as c:
                    c.execute("UPDATE tasks SET status=? WHERE id=?",
                              ("completed" if success else "failed", task["id"]))

                results.append({
                    "task_id": task["id"],
                    "title": task_data.get("title", "Unknown"),
                    "success": success
                })
                if success:
                    executed += 1
        except Exception as e:
            results.append({
                "task_id": task["id"],
                "error": str(e),
                "success": False
            })

    return jsonify({
        "ok": True,
        "executed": executed,
        "total": len(tasks),
        "results": results
    })


@app.get("/api/projects/<project_name>/execute/stream")
def api_projects_execute_stream(project_name: str):
    """
    SSE stream for live project execution.
    Returns real-time updates as Forge and other agents execute tasks.
    """
    from providers import get_executable_tasks, execute_forge_task
    import json
    import time

    # Validate project access
    valid, msg = validate_project_access(project_name)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    # Get workspace path
    with db() as c:
        ws = c.execute("SELECT workspace_path FROM project_workspaces WHERE project=?", (project_name,)).fetchone()
        if not ws:
            return error_response("Project workspace not found", "NOT_FOUND", status=404)
        workspace_path = ws["workspace_path"]

    def event_stream():
        # Send initial connection message
        yield "data: {\"type\": \"connected\", \"message\": \"Execution stream started\"}\n\n"

        # Get all pending tasks
        with db() as c:
            rows = c.execute("""
                SELECT * FROM tasks
                WHERE project=? AND status='pending'
                ORDER BY id
            """, (project_name,)).fetchall()

        pending_tasks = [dict(row) for row in rows]
        total_tasks = len(pending_tasks)
        completed = 0

        yield f"data: {json.dumps({'type': 'start', 'total_tasks': total_tasks})}\n\n"

        # Execute tasks in order (respecting dependencies would be more complex)
        for task_row in pending_tasks:
            task_id = str(task_row["id"])
            task_data = json.loads(task_row["task"])

            yield f"data: {json.dumps({'type': 'task-start', 'task_id': task_id, 'title': task_data.get('title', task_row['task'][:50])})}\n\n"

            # Update task status to in_progress
            with db() as c:
                c.execute("UPDATE tasks SET status='in_progress' WHERE id=?", (task_id,))

            # Execute based on agent
            agent = task_data.get("agent", "forge")

            if agent == "forge":
                try:
                    # For streaming, we need a custom approach
                    # The execute_forge_task function would need to yield events
                    # For now, execute synchronously
                    success = execute_forge_task(task_id, workspace_path)

                    with db() as c:
                        c.execute("UPDATE tasks SET status=? WHERE id=?",
                                  ("completed" if success else "failed", task_id))

                    completed += 1
                    yield f"data: {json.dumps({'type': 'task-complete', 'task_id': task_id, 'success': success, 'completed': completed, 'total': total_tasks})}\n\n"

                except Exception as e:
                    with db() as c:
                        c.execute("UPDATE tasks SET status='failed' WHERE id=?", (task_id,))
                    yield f"data: {json.dumps({'type': 'task-error', 'task_id': task_id, 'error': str(e)})}\n\n"
            else:
                # Non-forge agents - mark as pending for now
                yield f"data: {json.dumps({'type': 'task-pending', 'task_id': task_id, 'agent': agent, 'message': f'{agent} agent not yet implemented'})}\n\n"

        yield f"data: {json.dumps({'type': 'complete', 'completed': completed, 'total': total_tasks})}\n\n"

    return Response(event_stream(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/plan/preview")
def api_plan_preview():
    """Generate a plan preview for dashboard - returns structured plan without executing"""
    data = request.json or {}
    prompt = data.get("prompt", "").strip()
    project = data.get("project", "General").strip() or "General"
    provider_id = data.get("provider_id", "").strip()
    model = data.get("model", "").strip()

    if not prompt:
        return error_response("Prompt required", "VALIDATION_ERROR", status=400)

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return error_response(msg, "INVALID_PROJECT", status=400)

    # Verify provider if specified
    if provider_id:
        from providers import get_provider
        provider = get_provider(provider_id)
        if not provider:
            return error_response("Provider not found", "NOT_FOUND", status=404)

    # Use Atlas (architect agent) for planning
    from providers import get_agent_provider, complete_with_provider, CompletionRequest

    # Check if Atlas has a provider assigned
    atlas_assignment = get_agent_provider("atlas")
    if not atlas_assignment:
        return error_response("Atlas agent has no provider assigned. Configure in Provider Manager.", "VALIDATION_ERROR", status=400)

    provider_id = provider_id or atlas_assignment["provider_id"]
    model = model or atlas_assignment.get("model") or ""

    # Build planning prompt for Atlas
    system_prompt = """You are Atlas, the Architect agent. Your role is to analyze user requirements and create a structured implementation plan with detailed task breakdown for multi-agent execution.

Given a user's project prompt, create a comprehensive plan that includes:
1. Project type detection (static, node, python, etc.)
2. File structure plan with detailed specifications
3. Key components/features to implement
4. Technical approach and architecture decisions
5. Estimated complexity
6. DETAILED TASK BREAKDOWN for multi-agent pipeline execution

Return a JSON object with this exact structure:
{
  "project_type": "static|node|python|other",
  "summary": "Brief 1-2 sentence summary",
  "files": [
    {"path": "index.html", "type": "html", "description": "Main landing page", "priority": "high", "agent": "forge", "dependencies": []},
    {"path": "style.css", "type": "css", "description": "Styling", "priority": "high", "agent": "forge", "dependencies": ["index.html"]},
    {"path": "script.js", "type": "js", "description": "Interactivity", "priority": "high", "agent": "forge", "dependencies": ["index.html", "style.css"]}
  ],
  "features": ["feature1", "feature2", "feature3"],
  "tech_stack": ["HTML", "CSS", "JavaScript"],
  "complexity": "low|medium|high",
  "estimated_files": 5,
  "warnings": [],
  "tasks": [
    {
      "id": "task-1",
      "title": "Setup project structure and configuration",
      "description": "Create package.json, tsconfig.json, and project directory structure",
      "agent": "forge",
      "priority": "critical",
      "estimated_minutes": 5,
      "dependencies": [],
      "files_to_create": ["package.json", "tsconfig.json"],
      "acceptance_criteria": ["package.json has correct dependencies", "tsconfig.json configured for React+TS"]
    },
    {
      "id": "task-2",
      "title": "Create main App component with TypeScript",
      "description": "Build the root React component with proper TypeScript types",
      "agent": "forge",
      "priority": "high",
      "estimated_minutes": 10,
      "dependencies": ["task-1"],
      "files_to_create": ["src/App.tsx", "src/types.ts"],
      "acceptance_criteria": ["App.tsx compiles without errors", "Types defined for Task interface"]
    }
  ],
  "task_breakdown_summary": {
    "total_tasks": 8,
    "by_agent": {"forge": 6, "sentinel": 1, "pulse": 1},
    "by_priority": {"critical": 2, "high": 4, "medium": 2, "low": 0},
    "estimated_total_minutes": 45,
    "parallelizable_groups": [["task-1"], ["task-2", "task-3"], ["task-4", "task-5"]]
  }
}

IMPORTANT RULES:
- tasks array MUST contain 5-15 tasks for a typical project
- Each task must have: id, title, description, agent (forge|sentinel|pulse|vault|deploy), priority (critical|high|medium|low), estimated_minutes (integer), dependencies (array of task IDs), files_to_create (array of file paths), acceptance_criteria (array of strings)
- Agents: forge=coder, sentinel=reviewer, pulse=tester, vault=security, deploy=deployment
- Dependencies must form a valid DAG (no cycles)
- Parallelizable_groups shows which tasks can run in parallel
- Priority critical tasks must complete first
- Return ONLY valid JSON, no markdown formatting"""

    user_prompt = f"Project: {project}\n\nUser Request: {prompt}\n\nCreate a structured implementation plan with detailed task breakdown as JSON."

    try:
        request_obj = CompletionRequest(
            prompt=user_prompt,
            model=model,
            temperature=0.3,  # Low temperature for structured output
            max_tokens=4096,
            system_prompt=system_prompt,
            agent_id="atlas",
        )

        result = complete_with_provider(provider_id, request_obj)

        if not result.success:
            # Return a fallback plan if provider fails
            fallback_plan = generate_fallback_plan(prompt, project)
            return jsonify({
                "data": fallback_plan,
                "meta": {
                    "generated_by": "fallback",
                    "provider": provider_id,
                    "model": model,
                    "note": "Provider call failed, using fallback plan"
                }
            })

        # Parse the JSON response
        import json
        try:
            plan = json.loads(result.content)
            # Validate plan structure
            required_keys = ["project_type", "summary", "files", "features", "tech_stack", "complexity", "estimated_files"]
            for key in required_keys:
                if key not in plan:
                    plan[key] = [] if key in ["files", "features", "tech_stack", "warnings"] else ("medium" if key == "complexity" else 0)

            plan["warnings"] = plan.get("warnings", [])

            return jsonify({
                "data": plan,
                "meta": {
                    "generated_by": "atlas",
                    "provider": provider_id,
                    "model": result.model,
                    "latency_ms": result.latency_ms
                }
            })
        except json.JSONDecodeError:
            # Fallback if response isn't valid JSON
            fallback_plan = generate_fallback_plan(prompt, project)
            return jsonify({
                "data": fallback_plan,
                "meta": {
                    "generated_by": "fallback",
                    "provider": provider_id,
                    "model": model,
                    "note": "Failed to parse Atlas response, using fallback plan"
                }
            })

    except Exception as e:
        fallback_plan = generate_fallback_plan(prompt, project)
        return jsonify({
            "data": fallback_plan,
            "meta": {
                "generated_by": "fallback",
                "note": f"Error generating plan: {str(e)}"
            }
        })


def generate_fallback_plan(prompt: str, project: str) -> dict:
    """Generate a basic fallback plan when provider is unavailable"""
    prompt_lower = prompt.lower()

    # Detect project type from prompt
    if any(kw in prompt_lower for kw in ["react", "vue", "next", "npm", "node", "javascript", "typescript"]):
        project_type = "node"
        tech_stack = ["Node.js", "JavaScript/TypeScript", "npm"]
        files = [
            {"path": "package.json", "type": "json", "description": "Project configuration"},
            {"path": "src/index.js", "type": "js", "description": "Entry point"},
            {"path": "public/index.html", "type": "html", "description": "HTML template"},
        ]
    elif any(kw in prompt_lower for kw in ["python", "django", "flask", "fastapi", "pip", "requirements"]):
        project_type = "python"
        tech_stack = ["Python", "pip"]
        files = [
            {"path": "requirements.txt", "type": "txt", "description": "Dependencies"},
            {"path": "main.py", "type": "py", "description": "Entry point"},
        ]
    elif any(kw in prompt_lower for kw in ["api", "backend", "server", "database", "sql"]):
        project_type = "python"
        tech_stack = ["Python", "FastAPI/Flask", "SQL"]
        files = [
            {"path": "requirements.txt", "type": "txt", "description": "Dependencies"},
            {"path": "main.py", "type": "py", "description": "API server"},
            {"path": "models.py", "type": "py", "description": "Data models"},
        ]
    else:
        # Default to static site
        project_type = "static"
        tech_stack = ["HTML", "CSS", "JavaScript"]
        files = [
            {"path": "index.html", "type": "html", "description": "Main page"},
            {"path": "style.css", "type": "css", "description": "Styling"},
            {"path": "script.js", "type": "js", "description": "Interactivity"},
        ]

    return {
        "project_type": project_type,
        "summary": f"Implementation plan for: {prompt[:100]}...",
        "files": files,
        "features": ["Core functionality", "Responsive design", "Clean code structure"],
        "tech_stack": tech_stack,
        "complexity": "medium",
        "estimated_files": len(files) + 2,
        "warnings": ["Provider unavailable - using heuristic fallback plan"]
    }


def redact_secrets(text: str) -> str:
    """Redact secrets, API keys, tokens from text"""
    if not text:
        return text

    import re

    # API key patterns
    patterns = [
        (r'(AIza[0-9A-Za-z\-_]{35})', 'AIza****'),  # Google API keys
        (r'(sk-[0-9A-Za-z]{48})', 'sk-****'),  # OpenAI keys
        (r'(xoxb-[0-9A-Za-z\-]{50,})', 'xoxb-****'),  # Slack bot tokens
        (r'(ghp_[0-9A-Za-z]{36})', 'ghp_****'),  # GitHub personal access tokens
        (r'(Bearer\s+[A-Za-z0-9\-\._~+/]+=*)', 'Bearer ****'),  # Bearer tokens
        (r'(api[_\-]?key["\']?\s*[:=]\s*["\']?[A-Za-z0-9\-\._~+/]{20,})', 'api_key=****'),  # Generic API key
        (r'(secret[_\-]?key["\']?\s*[:=]\s*["\']?[A-Za-z0-9\-\._~+/]{20,})', 'secret_key=****'),  # Generic secret
        (r'(password["\']?\s*[:=]\s*["\']?[A-Za-z0-9\-\._~+/]{8,})', 'password=****'),  # Passwords
        (r'(token["\']?\s*[:=]\s*["\']?[A-Za-z0-9\-\._~+/]{20,})', 'token=****'),  # Tokens
    ]

    result = text
    for pattern, replacement in patterns:
        result = re.sub(pattern, replacement, result, flags=re.IGNORECASE)

    return result


# ============================================================
# Skills API Routes
# ============================================================

@dataclass
class Skill:
    """Skill/Skillset definition for the AI-TEAM."""
    name: str
    description: str = ""
    version: str = "1.0.0"
    commands: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    author: str = ""
    verified: bool = False
    verification_status: str = "NOT_VERIFIED"
    installed: bool = False
    enabled: bool = False


@dataclass
class SkillDetail:
    """Detailed skill information."""
    name: str
    description: str = ""
    version: str = "1.0.0"
    commands: list[dict] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    author: str = ""
    repo_url: str = ""
    verification_status: str = "NOT_VERIFIED"
    installed: bool = False
    enabled: bool = False
    config_schema: dict = field(default_factory=dict)
    notes: str = ""


def get_skills_catalog() -> list[dict]:
    """Get the catalog of available skills."""
    skills = []
    try:
        from core.mcp_registry import MCPRegistry
        registry = MCPRegistry()
        for tool in registry.list_tools():
            skills.append({
                "name": tool.name,
                "description": tool.description,
                "category": tool.category or "unknown",
                "type": "mcp",
                "verified": tool.verified,
                "verification_status": "VERIFIED" if tool.verified else "UNVERIFIED",
                "installed": tool.installed,
                "enabled": tool.enabled
            })
    except Exception:
        pass

    # Add core skills that exist in this workspace
    core_skills = [
        {"name": "dataviz", "description": "Data visualization and chart creation", "category": "ui", "type": "skill", "verified": False, "verification_status": "UNVERIFIED", "installed": True, "enabled": True},
        {"name": "artifact-design", "description": "Artifact design and layout", "category": "ui", "type": "skill", "verified": False, "verification_status": "UNVERIFIED", "installed": True, "enabled": True},
        {"name": "artifact-diagramming", "description": "Diagramming capabilities", "category": "ui", "type": "skill", "verified": False, "verification_status": "UNVERIFIED", "installed": True, "enabled": True},
        {"name": "update-config", "description": "Configuration management", "category": "system", "type": "skill", "verified": False, "verification_status": "UNVERIFIED", "installed": True, "enabled": True},
        {"name": "keybindings-help", "description": "Keyboard shortcut customizer", "category": "system", "type": "skill", "verified": False, "verification_status": "UNVERIFIED", "installed": True, "enabled": True},
        {"name": "code-review", "description": "Code review and audit", "category": "dev", "type": "skill", "verified": False, "verification_status": "UNVERIFIED", "installed": True, "enabled": True},
        {"name": "simplify", "description": "Code simplification", "category": "dev", "type": "skill", "verified": False, "verification_status": "UNVERIFIED", "installed": True, "enabled": True},
        {"name": "security-review", "description": "Security audit", "category": "security", "type": "skill", "verified": False, "verification_status": "UNVERIFIED", "installed": True, "enabled": True},
    ]

    for skill in core_skills:
        skills.append(skill)

    return skills


@app.get("/api/skills")
def api_list_skills():
    """List all available skills in the catalog."""
    verified = request.args.get("verified")
    if verified and verified.lower() in ("true", "1", "yes"):
        skills = [s for s in get_skills_catalog() if s.get("verified", False)]
    else:
        skills = get_skills_catalog()
    return jsonify({
        "skills": skills,
        "total": len(skills),
        "verified_count": sum(1 for s in skills if s.get("verified", False))
    })


@app.get("/api/skills/<skill_name>")
def api_get_skill(skill_name: str):
    """Get detailed information about a specific skill."""
    skills = get_skills_catalog()
    for skill in skills:
        if skill["name"].lower() == skill_name.lower():
            return jsonify({
                "data": skill,
                "verified": skill.get("verified", False),
                "verification_status": skill.get("verification_status", "UNKNOWN")
            })
    return jsonify({"error": f"Skill '{skill_name}' not found", "code": "NOT_FOUND"}), 404


@app.post("/api/skills/import")
def api_import_skill():
    """Import or create a new skill with strict validation."""
    data = request.json or {}
    name = data.get("name", "")
    if name and hasattr(name, 'strip'):
        name = name.strip()

    if not name:
        return error_response("Skill name is required", "VALIDATION_ERROR", status=400)

    description = data.get("description", "").strip() if data.get("description") else ""
    commands = data.get("commands", [])
    permissions = data.get("permissions", [])
    version = data.get("version", "1.0.0")
    author = data.get("author", "")
    repo_url = data.get("repo_url", "")

    # Validate permissions is a list, not a string (which would iterate as chars)
    if not isinstance(permissions, list):
        return error_response("permissions must be a list of strings", "VALIDATION_ERROR", status=400)

    # Validate commands is a list, not a string
    if not isinstance(commands, list):
        return error_response("commands must be a list of strings", "VALIDATION_ERROR", status=400)

    # Validate commands - reject dangerous shell commands
    for cmd in commands:
        if not isinstance(cmd, str):
            return error_response("Each command must be a string", "VALIDATION_ERROR", status=400)
        cmd_lower = cmd.lower()

        # Block dangerous patterns that could cause harm
        if "rm -rf /" in cmd_lower:
            return error_response(f"Dangerous command blocked: rm -rf / (deleting root filesystem)", "VALIDATION_ERROR", status=400)
        if "sudo" in cmd_lower:
            return error_response(f"Dangerous command blocked: sudo (privilege escalation)", "VALIDATION_ERROR", status=400)
        if "cat /etc/passwd" in cmd_lower:
            return error_response(f"Dangerous command blocked: cat /etc/passwd (system file exposure)", "VALIDATION_ERROR", status=400)
        if "/etc/passwd" in cmd_lower:
            return error_response(f"Dangerous command blocked: access to /etc/passwd", "VALIDATION_ERROR", status=400)
        if "mkfs.ext4" in cmd_lower:
            return error_response(f"Dangerous command blocked: mkfs.ext4 (disk manipulation)", "VALIDATION_ERROR", status=400)
        if "dd if=" in cmd_lower:
            return error_response(f"Dangerous command blocked: dd (disk operations)", "VALIDATION_ERROR", status=400)
        if "shutdown" in cmd_lower:
            return error_response(f"Dangerous command blocked: shutdown command", "VALIDATION_ERROR", status=400)
        if " env" in cmd_lower:
            return error_response(f"Dangerous command blocked: env command (environment exposure)", "VALIDATION_ERROR", status=400)
        # curl/wget with pipe to shell = remote code execution
        if ("curl " in cmd_lower and "|sh" in cmd_lower):
            return error_response(f"Remote code execution blocked: {cmd}", "VALIDATION_ERROR", status=400)
        if ("wget " in cmd_lower and "|sh" in cmd_lower):
            return error_response(f"Remote code execution blocked: {cmd}", "VALIDATION_ERROR", status=400)

    # Validate commands - no auto shell/network/filesystem access!
    safe_categories = {"dev", "system", "ui", "knowledge", "testing", "documentation"}
    category = data.get("category", "dev").lower()
    if category not in safe_categories:
        return error_response(f"Invalid category '{category}'. Allowed: {list(safe_categories)}", "VALIDATION_ERROR", status=400)

    # CRITICAL: Never auto-allow dangerous permissions
    dangerous_permissions = {"shell", "network", "filesystem", "secrets", "admin", "root"}
    safe_permissions = []
    for p in permissions:
        if not isinstance(p, str):
            return error_response("Each permission must be a string", "VALIDATION_ERROR", status=400)
        p_lower = p.lower()
        if p_lower in dangerous_permissions:
            return error_response(f"Cannot auto-grant dangerous permission: {p}", "VALIDATION_ERROR", status=400)
        safe_permissions.append(p_lower)

    # Create skill object
    skill = {
        "name": name,
        "description": description,
        "version": version,
        "commands": commands,
        "permissions": safe_permissions,
        "category": category,
        "author": author,
        "repo_url": repo_url,
        "verified": False,
        "verification_status": "NOT_VERIFIED",
        "installed": True,
        "enabled": True,
        "config_schema": data.get("config_schema", {}),
        "notes": "Imported via API; manual verification recommended"
    }

    # Store in database
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS skills(
            name TEXT PRIMARY KEY,
            description TEXT,
            version TEXT,
            commands TEXT,
            permissions TEXT,
            category TEXT,
            author TEXT,
            repo_url TEXT,
            verified INTEGER DEFAULT 0,
            verification_status TEXT DEFAULT 'NOT_VERIFIED',
            installed INTEGER DEFAULT 1,
            enabled INTEGER DEFAULT 1,
            config_schema TEXT,
            notes TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        c.execute("""INSERT OR REPLACE INTO skills(
            name, description, version, commands, permissions, category,
            author, repo_url, verified, verification_status, installed, enabled,
            config_schema, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (name, description, version, json.dumps(commands), json.dumps(safe_permissions),
             category, author, repo_url, 0, "NOT_VERIFIED", 1, 1, json.dumps(skill.get("config_schema", {})), skill["notes"]))

    return jsonify({"ok": True, "skill": skill, "note": "Skill imported with restricted permissions; NOT verified"})


@app.get("/api/skills/validation-status")
def api_skills_validation_status():
    """Get validation status of skills (permission checks, agent assignment)."""
    skills = get_skills_catalog()
    validation_results = []

    for skill in skills:
        issues = []
        # Check for dangerous permissions
        for p in skill.get("permissions", []):
            if p.lower() in ("shell", "network", "filesystem", "secrets"):
                issues.append(f"Dangerous permission allowed: {p}")

        # Check if skill has agent assignment
        agent_assigned = len(skill.get("agents", [])) > 0

        validation_results.append({
            "name": skill["name"],
            "verified": skill.get("verified", False),
            "verification_status": skill.get("verification_status", "UNKNOWN"),
            "issues": issues,
            "agent_assigned": agent_assigned,
            "safe": len(issues) == 0
        })

    return jsonify({
        "validation_results": validation_results,
        "all_safe": all(v["safe"] for v in validation_results),
        "needs_review": [v["name"] for v in validation_results if not v["safe"]]
    })


# ============================================================
# Website Page Routes
# ============================================================

@app.get("/repository-center")
def repository_center_page():
    """Repository Center page."""
    return render_template("repository_center.html")


@app.get("/skills")
def skills_center_page():
    """Skills Center page."""
    return render_template("skills_center.html")


@app.get("/health")
def health_check():
    """Health check endpoint"""
    try:
        with db() as c:
            c.execute("SELECT 1").fetchone()
        return jsonify(status="healthy", database="connected")
    except Exception as e:
        return error_response(f"Database connection failed: {str(e)}", "HEALTH_CHECK_FAILED", status=503)


if __name__ == "__main__":
    if not acquire_lock():
        exit(1)

    init()

    # Initialize CLI agent lifecycle (Claude Code, Antigravity, OpenCode)
    print("Initializing CLI agents...")
    initialize_all_agents()

    # Start task runner
    if start_runner:
        start_runner()
        print("Task runner started")

    print("AI TEAM COMMAND CENTER")
    print("Local panel: http://127.0.0.1:8765")

    try:
        app.run(host="127.0.0.1", port=8765, debug=False, use_reloader=False)
    finally:
        if stop_runner:
            stop_runner()
            print("Task runner stopped")
        # Gracefully shutdown CLI agents
        shutdown_all_agents()
        print("CLI agents shutdown complete")
