from flask import Flask, jsonify, request, render_template
import sqlite3
from datetime import datetime
from pathlib import Path
import socket
import atexit
import os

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

from core.library import library
app.register_blueprint(library)

# Import provider manager
from providers import init_provider_tables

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
        # Settings table
        c.execute("""CREATE TABLE IF NOT EXISTS settings(
            key TEXT PRIMARY KEY, value TEXT)""")
        # Projects table
        init_projects_table(c)
        # Provider tables
        init_provider_tables()
        # Live workspace tables
        init_live_workspace_tables(c)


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
            return jsonify(error=msg), 400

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
            return jsonify(error="Unknown agent"), 404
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
        return jsonify(error="Empty task"), 400

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return jsonify(error=msg), 400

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
        return jsonify(error="Empty message"), 400

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return jsonify(error=msg), 400

    with db() as c:
        c.execute("INSERT INTO chat(project,sender,message,created) VALUES(?,?,?,?)",
                  (project, sender, message, now()))
    return jsonify(ok=True, message="Message saved. AI connection is not enabled yet.")

@app.errorhandler(413)
def too_large(_):
    return jsonify(error="Upload too large. Maximum request size is 50 MB."), 413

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
    return render_template("live_workspace.html")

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
        return jsonify(error=msg), 400

    with db() as c:
        # Check if project exists (including archived)
        existing = c.execute("SELECT name, archived FROM projects WHERE name=?", (name,)).fetchone()
        if existing:
            if existing["archived"]:
                # Unarchive it
                c.execute("UPDATE projects SET archived=0, description=? WHERE name=?", (description, name))
                log_event(name, "Project restored", description or "Restored from archive")
                return jsonify(ok=True, name=name, restored=True)
            return jsonify(error="Project already exists"), 409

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
        return jsonify(error="Both names required"), 400

    if old_name == new_name:
        return jsonify(error="New name must be different"), 400

    valid, msg = validate_project_name(new_name)
    if not valid:
        return jsonify(error=msg), 400

    with db() as c:
        # Check old project exists and not archived
        old_proj = c.execute("SELECT name, archived FROM projects WHERE name=?", (old_name,)).fetchone()
        if not old_proj:
            return jsonify(error="Source project not found"), 404
        if old_proj["archived"]:
            return jsonify(error="Cannot rename archived project. Restore first."), 400

        # Check new name not taken
        existing = c.execute("SELECT name FROM projects WHERE name=?", (new_name,)).fetchone()
        if existing:
            return jsonify(error="Project with that name already exists"), 409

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
        return jsonify(error="Project name required"), 400

    if name == "General":
        return jsonify(error="Cannot archive General project"), 400

    with db() as c:
        proj = c.execute("SELECT name, archived FROM projects WHERE name=?", (name,)).fetchone()
        if not proj:
            return jsonify(error="Project not found"), 404
        if proj["archived"]:
            return jsonify(error="Project already archived"), 400

        # Mark as archived in projects table
        c.execute("UPDATE projects SET archived=1 WHERE name=?", (name,))

        # Prefix data tables for backward compatibility
        c.execute("UPDATE tasks SET project=? WHERE project=?", (f"archived_{name}", name))
        c.execute("UPDATE timeline SET project=? WHERE project=?", (f"archived_{name}", name))
        c.execute("UPDATE chat SET project=? WHERE project=?", (f"archived_{name}", name))

    log_event(name, "Project archived", f"Archived as archived_{name}")
    return jsonify(ok=True, name=name)

@app.post("/api/projects/restore")
def restore_project():
    data = request.json or {}
    name = data.get("name", "").strip()
    if not name:
        return jsonify(error="Project name required"), 400

    with db() as c:
        proj = c.execute("SELECT name, archived FROM projects WHERE name=?", (name,)).fetchone()
        if not proj:
            return jsonify(error="Project not found"), 404
        if not proj["archived"]:
            return jsonify(error="Project not archived"), 400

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
        return jsonify(error="Project name required"), 400

    if name == "General":
        return jsonify(error="Cannot delete General project"), 400

    if not confirm:
        return jsonify(
            error="Deletion requires explicit confirmation",
            requires_confirmation=True,
            message=f"This will permanently delete project '{name}' and ALL its data (tasks, timeline, chat). This cannot be undone."
        ), 400

    with db() as c:
        proj = c.execute("SELECT name FROM projects WHERE name=?", (name,)).fetchone()
        if not proj:
            return jsonify(error="Project not found"), 404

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
            return jsonify(error=msg), 400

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
    with db() as c:
        rows = c.execute("SELECT key, value FROM settings").fetchall()
        result = {}
        for r in rows:
            key = r["key"]
            val = r["value"]
            # Coerce types
            if key in VALID_SETTINGS:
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
        return jsonify(error="Validation failed", details=errors), 400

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
            return jsonify(error="Unknown agent"), 404

        updates = []
        params = []
        if model is not None:
            updates.append("model = ?")
            params.append(model if model else None)
        if temperature is not None:
            try:
                temp_val = float(temperature)
                if not 0 <= temp_val <= 2:
                    return jsonify(error="Temperature must be between 0 and 2"), 400
                updates.append("temperature = ?")
                params.append(temp_val)
            except (ValueError, TypeError):
                return jsonify(error="Invalid temperature value"), 400
        if max_tokens is not None:
            try:
                tokens_val = int(max_tokens)
                if not 1 <= tokens_val <= 100000:
                    return jsonify(error="Max tokens must be between 1 and 100000"), 400
                updates.append("max_tokens = ?")
                params.append(tokens_val)
            except (ValueError, TypeError):
                return jsonify(error="Invalid max_tokens value"), 400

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

# ============================================================
# Provider Manager API Endpoints
# ============================================================

@app.get("/api/providers")
def api_list_providers():
    """List all configured providers (safe for frontend)"""
    from providers import list_providers
    return jsonify(list_providers())


@app.get("/api/providers/available")
def api_available_providers():
    """List available provider types that can be configured"""
    from providers import ProviderRegistry
    return jsonify(ProviderRegistry.list_providers())


@app.post("/api/providers")
def api_save_provider():
    """Save or update provider configuration"""
    from providers import save_provider, ProviderConfig
    data = request.json or {}

    provider_id = data.get("id", "").strip()
    name = data.get("name", "").strip()
    api_key = data.get("api_key", "").strip()
    default_model = data.get("default_model", "").strip()
    timeout = data.get("timeout", 30000)

    if not provider_id:
        return jsonify(error="Provider ID required"), 400
    if not name:
        return jsonify(error="Provider name required"), 400
    if not api_key:
        return jsonify(error="API key required"), 400

    # Validate provider type
    from providers import ProviderRegistry
    if not ProviderRegistry.get(provider_id):
        return jsonify(error=f"Unknown provider type: {provider_id}"), 400

    config = ProviderConfig(
        provider_id=provider_id,
        name=name,
        api_key=api_key,
        default_model=default_model,
        timeout=timeout,
    )

    # Validate config (includes placeholder rejection)
    provider_class = ProviderRegistry.get(provider_id)
    provider = provider_class(config)
    valid, msg = provider.validate_config()
    if not valid:
        return jsonify(error=msg), 400

    save_provider(config)
    return jsonify(ok=True, id=provider_id)


@app.get("/api/providers/<provider_id>")
def api_get_provider(provider_id: str):
    """Get provider configuration (safe for frontend)"""
    from providers import get_provider_for_frontend
    provider = get_provider_for_frontend(provider_id)
    if not provider:
        return jsonify(error="Provider not found"), 404
    return jsonify(provider)


@app.delete("/api/providers/<provider_id>")
def api_delete_provider(provider_id: str):
    """Delete provider configuration"""
    from providers import delete_provider, get_provider
    if not get_provider(provider_id):
        return jsonify(error="Provider not found"), 404

    delete_provider(provider_id)
    return jsonify(ok=True)


@app.post("/api/providers/<provider_id>/test")
def api_test_provider(provider_id: str):
    """Test provider connection"""
    from providers import test_provider, get_provider
    if not get_provider(provider_id):
        return jsonify(error="Provider not found"), 404

    result = test_provider(provider_id)
    return jsonify({
        "success": result.success,
        "status": result.status,
        "message": result.message,
        "latency_ms": result.latency_ms,
        "model_tested": result.model_tested,
        "error_type": result.error_type,
    })


@app.get("/api/providers/<provider_id>/models")
def api_provider_models(provider_id: str):
    """Get available models for a provider"""
    from providers import get_available_models, get_provider
    if not get_provider(provider_id):
        return jsonify(error="Provider not found"), 404

    try:
        models = get_available_models(provider_id)
        return jsonify(models)
    except Exception as e:
        error_str = str(e)
        if "Invalid API key" in error_str or "400" in error_str or "401" in error_str or "403" in error_str:
            return jsonify(error="Invalid API key. Please update your provider configuration."), 401
        return jsonify(error=f"Failed to fetch models: {error_str}"), 500


@app.post("/api/providers/<provider_id>/complete")
def api_provider_complete(provider_id: str):
    """Test completion with provider"""
    from providers import complete_with_provider, get_provider, CompletionRequest
    if not get_provider(provider_id):
        return jsonify(error="Provider not found"), 404

    data = request.json or {}
    prompt = data.get("prompt", "").strip()
    model = data.get("model", "").strip()
    temperature = data.get("temperature", 0.7)
    max_tokens = data.get("max_tokens", 4096)
    system_prompt = data.get("system_prompt", "").strip()

    if not prompt:
        return jsonify(error="Prompt required"), 400

    request_obj = CompletionRequest(
        prompt=prompt,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        system_prompt=system_prompt if system_prompt else None,
    )

    result = complete_with_provider(provider_id, request_obj)
    return jsonify({
        "success": result.success,
        "content": result.content,
        "model": result.model,
        "latency_ms": result.latency_ms,
        "usage": result.usage,
        "error": result.error,
        "error_type": result.error_type,
    })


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
        return jsonify(error="Provider ID required"), 400

    if not get_provider(provider_id):
        return jsonify(error="Provider not found"), 404

    # Verify agent exists
    with db() as c:
        agent = c.execute("SELECT id FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not agent:
            return jsonify(error="Agent not found"), 404

    success = assign_agent_provider(agent_id, provider_id, model)
    if not success:
        return jsonify(error="Failed to assign provider"), 500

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
        return jsonify(
            error="Confirmation required",
            requires_confirmation=True,
            message=f"This will permanently delete {count} timeline events. This cannot be undone.",
            count=count
        ), 400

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
        return jsonify(error=msg), 400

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

    return jsonify({
        "running": runner.running,
        "current_task": {
            "execution_id": runner.current_context.execution_id if runner.current_context else None,
            "task_id": runner.current_context.task_id if runner.current_context else None,
            "project": runner.current_context.project if runner.current_context else None,
            "agent_id": runner.current_context.agent_id if runner.current_context else None,
        } if runner.current_context else None,
        "queue_size": runner.task_queue.qsize(),
        "running_executions": running,
        "pending_tasks": pending,
    })


@app.post("/api/live-workspace/task/<int:execution_id>/cancel")
def api_live_workspace_task_cancel(execution_id: int):
    """Cancel a running task execution"""
    project = request.args.get("project", "General")

    valid, msg = validate_project_access(project)
    if not valid:
        return jsonify(error=msg), 400

    with db() as c:
        execution = c.execute("SELECT * FROM task_executions WHERE id=? AND project=?",
                             (execution_id, project)).fetchone()
        if not execution:
            return jsonify(error="Execution not found"), 404

        if execution["status"] != "running":
            return jsonify(error="Execution not running"), 400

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
        return jsonify(error=msg), 400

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
        return jsonify(error=msg), 400

    def event_stream():
        last_id = 0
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

    return Response(event_stream(), mimetype="text/event-stream")


@app.get("/api/live-workspace/files")
def api_live_workspace_files():
    """Get file changes for live code viewer"""
    project = request.args.get("project", "General")
    agent_id = request.args.get("agent_id")
    since = request.args.get("since")
    limit = min(int(request.args.get("limit", 50)), 200)

    valid, msg = validate_project_access(project)
    if not valid:
        return jsonify(error=msg), 400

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
        return jsonify(error=msg), 400

    def event_stream():
        last_id = 0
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

    return Response(event_stream(), mimetype="text/event-stream")


@app.get("/api/live-workspace/workspace")
def api_live_workspace_config():
    """Get project workspace configuration"""
    project = request.args.get("project", "General")

    valid, msg = validate_project_access(project)
    if not valid:
        return jsonify(error=msg), 400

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

    return jsonify(dict(row) | {"configured": True})


@app.post("/api/live-workspace/workspace")
def api_live_workspace_configure():
    """Configure project workspace"""
    project = request.args.get("project", "General")
    data = request.json or {}

    valid, msg = validate_project_access(project)
    if not valid:
        return jsonify(error=msg), 400

    workspace_path = data.get("workspace_path", "").strip()
    preview_command = data.get("preview_command", "").strip()
    project_type = data.get("project_type", "").strip() or None
    preview_port = data.get("preview_port")

    if not workspace_path:
        return jsonify(error="Workspace path required"), 400

    # Validate workspace path is within allowed directory
    allowed_root = ROOT / "workspaces"
    try:
        workspace_path_obj = Path(workspace_path).resolve()
        if not str(workspace_path_obj).startswith(str(allowed_root.resolve())):
            return jsonify(error="Workspace path must be within project workspaces directory"), 400
    except Exception:
        return jsonify(error="Invalid workspace path"), 400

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
        return jsonify(error=msg), 400

    with db() as c:
        row = c.execute("SELECT * FROM project_workspaces WHERE project=?", (project,)).fetchone()

    if not row:
        return jsonify(error="Workspace not configured. Configure workspace first."), 400

    workspace_path = row["workspace_path"]
    preview_command = row["preview_command"]
    project_type = row["project_type"]

    if not preview_command and not project_type:
        return jsonify(error="Preview command or project type required"), 400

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
        return jsonify(error="No available ports for preview"), 500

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
        return jsonify(error=f"Failed to start preview: {str(e)}"), 500


@app.post("/api/live-workspace/preview/stop")
def api_live_workspace_preview_stop():
    """Stop preview server for project workspace"""
    project = request.args.get("project", "General")

    valid, msg = validate_project_access(project)
    if not valid:
        return jsonify(error=msg), 400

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
        return jsonify(error=f"Failed to stop preview: {str(e)}"), 500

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
        return jsonify(error=msg), 400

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
        return jsonify(error=msg), 400

    with db() as c:
        task = c.execute("SELECT * FROM tasks WHERE id=? AND project=?", (task_id, project)).fetchone()
        if not task:
            return jsonify(error="Task not found"), 404

        # Verify agent exists and is enabled
        agent = c.execute("SELECT * FROM agents WHERE id=? AND enabled=1", (agent_id,)).fetchone()
        if not agent:
            return jsonify(error="Agent not found or disabled"), 404

        # Check agent has provider assignment
        from providers import get_agent_provider
        assignment = get_agent_provider(agent_id)
        if not assignment:
            return jsonify(error="Agent has no provider assigned. Configure in Provider Manager."), 400

    # Submit to task runner
    from task_runner import get_runner
    runner = get_runner()
    success = runner.submit_task(task_id, project, agent_id)

    if not success:
        return jsonify(error="Failed to submit task (already running or invalid state)"), 400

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
        return jsonify(error=msg), 400

    with db() as c:
        execution = c.execute("SELECT * FROM task_executions WHERE id=? AND project=?",
                             (execution_id, project)).fetchone()
        if not execution:
            return jsonify(error="Execution not found"), 404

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
        return jsonify(error=msg), 400

    agent_id = data.get("agent_id", "")
    file_path = data.get("file_path", "").strip()
    change_type = data.get("change_type", "modified")  # created, modified, deleted
    content_before = data.get("content_before", "")
    content_after = data.get("content_after", "")
    diff = data.get("diff", "")
    language = data.get("language", "")

    if not file_path:
        return jsonify(error="File path required"), 400

    # Validate file path is within workspace
    with db() as c:
        workspace_row = c.execute("SELECT workspace_path FROM project_workspaces WHERE project=?",
                                  (project,)).fetchone()
        if workspace_row:
            workspace_path = Path(workspace_row["workspace_path"])
            try:
                file_path_obj = (workspace_path / file_path).resolve()
                if not str(file_path_obj).startswith(str(workspace_path.resolve())):
                    return jsonify(error="File path outside workspace"), 400
            except Exception:
                return jsonify(error="Invalid file path"), 400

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
        return jsonify(error="Empty message"), 400

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return jsonify(error=msg), 400

    # Save user message to chat
    with db() as c:
        c.execute("INSERT INTO chat(project,sender,message,created) VALUES(?,?,?,?)",
                  (project, sender, message, now()))

    # If agent_id provided, create a task for that agent
    task_id = None
    if agent_id:
        # Verify agent exists and is enabled
        with db() as c:
            agent = c.execute("SELECT * FROM agents WHERE id=? AND enabled=1", (agent_id,)).fetchone()
            if not agent:
                return jsonify(error="Agent not found or disabled"), 404

            # Check agent has provider assignment
            from providers import get_agent_provider
            assignment = get_agent_provider(agent_id)
            if not assignment:
                return jsonify(error="Agent has no provider assigned. Configure in Provider Manager."), 400

            # Check agent is invited to this project
            project_agent = c.execute("SELECT 1 FROM project_agents WHERE project=? AND agent_id=?",
                                      (project, agent_id)).fetchone()
            if not project_agent:
                return jsonify(error="Agent not invited to this project"), 400

        # Create task
        with db() as c:
            c.execute("INSERT INTO tasks(project,task,status,created) VALUES(?,?,?,?)",
                      (project, message, "pending", now()))
            task_id = c.lastrowid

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
        return jsonify(error="Agent ID required"), 400

    # Validate project access
    valid, msg = validate_project_access(project)
    if not valid:
        return jsonify(error=msg), 400

    # Verify agent exists
    with db() as c:
        agent = c.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not agent:
            return jsonify(error="Agent not found"), 404

        # Check if already invited
        existing = c.execute("SELECT 1 FROM project_agents WHERE project=? AND agent_id=?",
                             (project, agent_id)).fetchone()
        if existing:
            return jsonify(ok=True, message="Agent already invited to project")

        # Add agent to project
        c.execute("INSERT INTO project_agents(project, agent_id, invited_at) VALUES(?,?,?)",
                  (project, agent_id, now()))

    return jsonify(ok=True, message=f"Agent {agent['name']} invited to project")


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


import time
import json
from flask import Response

@app.get("/health")
def health_check():
    """Health check endpoint"""
    try:
        with db() as c:
            c.execute("SELECT 1").fetchone()
        return jsonify(status="healthy", database="connected")
    except Exception as e:
        return jsonify(status="unhealthy", error=str(e)), 503


if __name__ == "__main__":
    if not acquire_lock():
        exit(1)

    init()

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
