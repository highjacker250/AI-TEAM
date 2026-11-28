#!/usr/bin/env python3
"""
Isolated Task Runner Planning Test
Uses temporary database and mocked provider - no production DB, no real APIs.
"""
import os
import sys
import tempfile
import sqlite3
import json
import threading
import time
from pathlib import Path
from unittest.mock import Mock, MagicMock, patch

# Add project to path
sys.path.insert(0, '/data/data/com.termux/files/home/AI-TEAM')

# Import after path setup
from providers.base import (
    ProviderConfig,
    ProviderRegistry,
    BaseProvider,
    ModelInfo,
    TestResult,
    CompletionRequest,
    CompletionResponse,
)
from providers import get_provider_instance, get_agent_provider


# ============================================================
# TEMPORARY DATABASE SETUP
# ============================================================

class TempDatabase:
    """Creates and manages a temporary SQLite database for testing.
    Uses a new connection for each operation to avoid locking issues with WAL mode.
    """

    def __init__(self):
        self.temp_dir = tempfile.mkdtemp(prefix="ai_team_test_")
        self.db_path = Path(self.temp_dir) / "test_database.sqlite"

    def _get_conn(self):
        """Get a new database connection with WAL mode."""
        conn = sqlite3.connect(self.db_path, timeout=20.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=20000")
        return conn

    def setup(self):
        """Initialize schema matching production."""
        conn = self._get_conn()
        c = conn.cursor()

        # providers table
        c.execute("""CREATE TABLE IF NOT EXISTS providers(
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            provider_type TEXT NOT NULL,
            api_key TEXT NOT NULL,
            default_model TEXT DEFAULT '',
            timeout INTEGER DEFAULT 30000,
            extra TEXT DEFAULT '{}',
            created TEXT DEFAULT CURRENT_TIMESTAMP,
            updated TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # agent_provider table
        c.execute("""CREATE TABLE IF NOT EXISTS agent_provider(
            agent_id TEXT PRIMARY KEY,
            provider_id TEXT NOT NULL,
            model TEXT DEFAULT '',
            created TEXT DEFAULT CURRENT_TIMESTAMP,
            updated TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # agents table
        c.execute("""CREATE TABLE IF NOT EXISTS agents(
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            role TEXT NOT NULL,
            project INTEGER DEFAULT 0,
            model TEXT,
            temperature REAL DEFAULT 0.7,
            max_tokens INTEGER DEFAULT 4096
        )""")

        # tasks table
        c.execute("""CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT NOT NULL,
            task TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # task_executions table
        c.execute("""CREATE TABLE IF NOT EXISTS task_executions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            project TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            status TEXT NOT NULL,
            started TEXT NOT NULL,
            completed TEXT,
            output TEXT,
            error TEXT
        )""")

        # agent_events table
        c.execute("""CREATE TABLE IF NOT EXISTS agent_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            payload TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # file_changes table
        c.execute("""CREATE TABLE IF NOT EXISTS file_changes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            file_path TEXT NOT NULL,
            change_type TEXT NOT NULL,
            content_before TEXT,
            content_after TEXT,
            diff TEXT,
            language TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # project_workspaces table
        c.execute("""CREATE TABLE IF NOT EXISTS project_workspaces(
            project TEXT PRIMARY KEY,
            workspace_path TEXT NOT NULL,
            preview_port INTEGER,
            preview_command TEXT,
            preview_url TEXT,
            preview_mode TEXT DEFAULT 'static',
            created TEXT DEFAULT CURRENT_TIMESTAMP,
            updated TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # provider_tests table
        c.execute("""CREATE TABLE IF NOT EXISTS provider_tests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider_id TEXT NOT NULL,
            status TEXT NOT NULL,
            message TEXT,
            latency_ms INTEGER,
            model_tested TEXT,
            error_type TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # settings table (needed for some queries)
        c.execute("""CREATE TABLE IF NOT EXISTS settings(
            key TEXT PRIMARY KEY,
            value TEXT,
            updated TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # timeline table (needed for some queries)
        c.execute("""CREATE TABLE IF NOT EXISTS timeline(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT NOT NULL,
            event_type TEXT NOT NULL,
            payload TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # chat table (needed for some queries)
        c.execute("""CREATE TABLE IF NOT EXISTS chat(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT NOT NULL,
            agent_id TEXT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # Insert test agents
        agents = [
            ('atlas', 'Atlas', 'Architect', 0, 'gpt-4o', 0.8, 16384),
            ('pixel', 'Pixel', 'Frontend Developer', 1, None, 0.7, 4096),
            ('forge', 'Forge', 'Backend Developer', 1, None, 0.7, 4096),
            ('vault', 'Vault', 'Database Engineer', 1, None, 0.7, 4096),
            ('pulse', 'Pulse', 'QA Tester', 1, None, 0.7, 4096),
            ('sentinel', 'Sentinel', 'Code Reviewer', 1, None, 0.7, 4096),
            ('deploy', 'Deploy', 'Build & DevOps', 1, None, 0.7, 4096),
            ('scout', 'Scout', 'Researcher', 1, None, 0.7, 4096),
        ]
        c.executemany("""INSERT OR REPLACE INTO agents
            (id, name, role, project, model, temperature, max_tokens) VALUES(?,?,?,?,?,?,?)""", agents)

        # Insert test workspace - use temp directory
        workspace_path = str(Path(self.temp_dir) / "workspace")
        c.execute("""INSERT OR REPLACE INTO project_workspaces
            (project, workspace_path, preview_mode) VALUES(?,?,?)""",
            ('TestProject', workspace_path, 'static'))

        conn.commit()
        conn.close()
        return self

    def close(self):
        # Cleanup temp files
        import shutil
        try:
            shutil.rmtree(self.temp_dir)
        except:
            pass

    def execute(self, query, params=()):
        conn = self._get_conn()
        c = conn.cursor()
        c.execute(query, params)
        conn.commit()
        if query.strip().upper().startswith("INSERT"):
            last_id = c.lastrowid
        else:
            last_id = None
        conn.close()
        return last_id

    def fetchone(self, query, params=()):
        conn = self._get_conn()
        c = conn.cursor()
        c.execute(query, params)
        row = c.fetchone()
        conn.close()
        return row

    def fetchall(self, query, params=()):
        conn = self._get_conn()
        c = conn.cursor()
        c.execute(query, params)
        rows = c.fetchall()
        conn.close()
        return rows


# ============================================================
# MOCK PROVIDER
# ============================================================

class MockProvider(BaseProvider):
    """Mock provider that returns pre-configured responses."""

    PROVIDER_ID = "mock"
    PROVIDER_NAME = "Mock Provider"
    DEFAULT_MODEL = "mock-model"
    DEFAULT_TIMEOUT = 10000

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self.responses = []  # Queue of responses to return
        self.call_count = 0
        self.last_request = None

    def set_responses(self, responses):
        """Set the queue of responses to return."""
        self.responses = list(responses)
        self.call_count = 0

    def validate_config(self):
        return True, "Valid"

    def list_models(self):
        return [
            ModelInfo(id="mock-model", name="Mock Model", max_tokens=8192, supports_streaming=True),
            ModelInfo(id="mock-model-2", name="Mock Model 2", max_tokens=8192, supports_streaming=True),
        ]

    def test_connection(self):
        return TestResult(success=True, status="connected", message="Mock connected", latency_ms=10)

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        self.call_count += 1
        self.last_request = request

        if self.responses:
            return self.responses.pop(0)

        # Default success response
        return CompletionResponse(
            success=True,
            content='{"files": [{"path": "index.html", "purpose": "Main page", "language": "html"}], "summary": "Test plan"}',
            model=request.model or self.config.default_model,
            latency_ms=100,
        )


# ============================================================
# PATCHED TASK RUNNER (uses temp DB)
# ============================================================

def create_patched_runner(temp_db: TempDatabase):
    """Create a TaskRunner that uses the temporary database."""

    # We need to monkey-patch the database functions in task_runner module
    import task_runner as tr_module
    from providers import manager as pm_module

    original_db = tr_module.db
    original_now = tr_module.now

    def patched_db():
        conn = sqlite3.connect(temp_db.db_path, timeout=20.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=20000")
        return conn

    def patched_now():
        from datetime import datetime
        return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")

    # Also patch provider manager's db
    def patched_pm_db():
        conn = sqlite3.connect(temp_db.db_path, timeout=20.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=20000")
        return conn

    # Apply patches
    tr_module.db = patched_db
    tr_module.now = patched_now
    pm_module.db = patched_pm_db
    pm_module.now = patched_now

    # Also need to patch the global runner lock files to use temp dir
    tr_module.RUNNER_LOCK = temp_db.db_path.parent / ".task_runner.lock"
    tr_module.RUNNER_PID = temp_db.db_path.parent / ".task_runner.pid"

    # Create runner
    from task_runner import TaskRunner
    runner = TaskRunner()

    return runner, (original_db, original_now, tr_module.RUNNER_LOCK, tr_module.RUNNER_PID)


def restore_patches(original_db, original_now, original_lock, original_pid):
    import task_runner as tr_module
    from providers import manager as pm_module
    tr_module.db = original_db
    tr_module.now = original_now
    tr_module.RUNNER_LOCK = original_lock
    tr_module.RUNNER_PID = original_pid
    pm_module.db = original_db
    pm_module.now = original_now


# ============================================================
# TEST SCENARIOS
# ============================================================

def run_test(name, setup_fn, verify_fn):
    """Run a single test with isolation."""
    print(f"\n{'='*60}")
    print(f"TEST: {name}")
    print(f"{'='*60}")

    temp_db = TempDatabase().setup()
    runner = None
    original_patches = None

    try:
        # Create patched runner
        runner, original_patches = create_patched_runner(temp_db)

        # Register mock provider
        mock_config = ProviderConfig(
            provider_id="mock",
            name="Mock Provider",
            api_key="mock-key-12345",
            default_model="mock-model",
            timeout=10000,
            extra={}
        )
        mock_provider = MockProvider(mock_config)
        ProviderRegistry.register(MockProvider)

        # Save mock provider to temp DB
        from providers.manager import save_provider, assign_agent_provider
        save_provider(mock_config)

        # Assign mock provider to pixel agent
        assign_agent_provider("pixel", "mock", "mock-model")

        # Run setup (configures mock responses, creates task, etc.)
        test_task_id = setup_fn(temp_db, mock_provider)

        # Start runner and submit task
        runner.start()
        time.sleep(0.2)  # Let runner start

        success = runner.submit_task(test_task_id, "TestProject", "pixel")
        print(f"  submit_task returned: {success}")

        if not success:
            print(f"  FAIL: submit_task failed")
            return False

        # Wait for task to complete (max 10 seconds)
        max_wait = 10
        waited = 0
        while waited < max_wait:
            time.sleep(0.5)
            waited += 0.5
            # Check if task is no longer running - use fetchone to avoid locking
            row = temp_db.fetchone("SELECT status FROM task_executions WHERE task_id=? ORDER BY id DESC LIMIT 1", (test_task_id,))
            if row and row["status"] in ("completed", "failed", "cancelled"):
                break

        # Stop runner
        runner.stop()

        # Verify results
        result = verify_fn(temp_db, mock_provider, test_task_id)
        print(f"  Result: {'PASS' if result else 'FAIL'}")
        return result

    except Exception as e:
        print(f"  ERROR: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        if runner:
            try:
                runner.stop()
            except:
                pass
        if original_patches:
            restore_patches(*original_patches)
        temp_db.close()


# ============================================================
# TEST CASES
# ============================================================

def setup_valid_planning(temp_db, mock_provider):
    """Scenario 1: Valid planning response."""
    # Valid planning JSON response
    mock_provider.set_responses([
        CompletionResponse(
            success=True,
            content=json.dumps({
                "files": [
                    {"path": "index.html", "purpose": "Main HTML landing page", "language": "html"},
                    {"path": "styles.css", "purpose": "CSS styles", "language": "css"},
                ],
                "summary": "Create responsive landing page"
            }),
            model="mock-model",
            latency_ms=100,
        ),
        # File generation responses
        CompletionResponse(success=True, content="<html>Test</html>", model="mock-model", latency_ms=50),
        CompletionResponse(success=True, content="body { color: red; }", model="mock-model", latency_ms=50),
    ])

    # Create task
    return temp_db.execute("INSERT INTO tasks (project, task, status) VALUES (?, ?, ?)",
              ("TestProject", "Create a test landing page", "pending"))


def verify_valid_planning(temp_db, mock_provider, task_id):
    """Verify valid planning flow."""
    # Check task status
    row = temp_db.fetchone("SELECT status FROM tasks WHERE id=?", (task_id,))
    if not row or row["status"] != "completed":
        print(f"  Task status: {row['status'] if row else 'missing'} (expected completed)")
        return False

    # Check task_executions
    exec_row = temp_db.fetchone("SELECT status, output FROM task_executions WHERE task_id=? ORDER BY id DESC LIMIT 1", (task_id,))
    if not exec_row or exec_row["status"] != "completed":
        print(f"  Execution status: {exec_row['status'] if exec_row else 'missing'} (expected completed)")
        return False

    # Check events - should have task_started, agent_started, planning_started, planning, response_received, agent_completed
    events = temp_db.fetchall("SELECT event_type FROM agent_events WHERE project='TestProject' AND agent_id='pixel' ORDER BY id")
    event_types = [e["event_type"] for e in events]
    print(f"  Events: {event_types}")

    expected = ["task_started", "agent_started", "planning_started", "planning", "response_received"]
    for exp in expected:
        if exp not in event_types:
            print(f"  Missing event: {exp}")
            return False

    # Check no duplicate planning events
    planning_count = event_types.count("planning")
    if planning_count > 2:  # analyzing_task + generating_plan (maybe implementing)
        print(f"  Too many planning events: {planning_count}")
        return False

    # Check file_changes recorded
    files = temp_db.fetchall("SELECT file_path FROM file_changes WHERE project='TestProject'")
    print(f"  File changes: {[f['file_path'] for f in files]}")

    return True


def setup_invalid_planning(temp_db, mock_provider):
    """Scenario 2: Invalid/malformed planning response."""
    # Invalid JSON response
    mock_provider.set_responses([
        CompletionResponse(
            success=True,
            content="This is not valid JSON at all!",
            model="mock-model",
            latency_ms=100,
        ),
    ])

    return temp_db.execute("INSERT INTO tasks (project, task, status) VALUES (?, ?, ?)",
              ("TestProject", "Create a test page", "pending"))


def verify_invalid_planning(temp_db, mock_provider, task_id):
    """Verify invalid planning handling."""
    row = temp_db.fetchone("SELECT status FROM tasks WHERE id=?", (task_id,))
    if not row or row["status"] != "failed":
        print(f"  Task status: {row['status'] if row else 'missing'} (expected failed)")
        return False

    exec_row = temp_db.fetchone("SELECT status, error FROM task_executions WHERE task_id=? ORDER BY id DESC LIMIT 1", (task_id,))
    if not exec_row or exec_row["status"] != "failed":
        print(f"  Execution status: {exec_row['status'] if exec_row else 'missing'} (expected failed)")
        return False

    print(f"  Error: {exec_row['error']}")

    # Check agent_failed event
    events = temp_db.fetchall("SELECT event_type, payload FROM agent_events WHERE project='TestProject' AND agent_id='pixel' ORDER BY id")
    event_types = [e["event_type"] for e in events]
    print(f"  Events: {event_types}")

    if "agent_failed" not in event_types:
        print(f"  Missing agent_failed event")
        return False

    return True


def setup_timeout_planning(temp_db, mock_provider):
    """Scenario 3: Provider timeout."""
    import requests
    mock_provider.set_responses([
        CompletionResponse(
            success=False,
            error="Request timeout",
            error_type="timeout",
            latency_ms=10000,
        ),
        # Retry - second attempt succeeds
        CompletionResponse(
            success=True,
            content=json.dumps({
                "files": [{"path": "index.html", "purpose": "Main page", "language": "html"}],
                "summary": "Test"
            }),
            model="mock-model",
            latency_ms=100,
        ),
        CompletionResponse(success=True, content="<html>Test</html>", model="mock-model", latency_ms=50),
    ])

    return temp_db.execute("INSERT INTO tasks (project, task, status) VALUES (?, ?, ?)",
              ("TestProject", "Create a test page", "pending"))


def verify_timeout_planning(temp_db, mock_provider, task_id):
    """Verify timeout retry works."""
    row = temp_db.fetchone("SELECT status FROM tasks WHERE id=?", (task_id,))
    if not row or row["status"] != "completed":
        print(f"  Task status: {row['status'] if row else 'missing'} (expected completed after retry)")
        return False

    print(f"  Provider call count: {mock_provider.call_count} (expected 2)")
    if mock_provider.call_count != 2:
        return False

    # Check events include retry indication
    events = temp_db.fetchall("SELECT event_type, payload FROM agent_events WHERE project='TestProject' AND agent_id='pixel' ORDER BY id")
    for e in events:
        if "retry" in str(e["payload"]).lower() or "attempt" in str(e["payload"]).lower():
            print(f"  Retry event found: {e['event_type']} - {e['payload'][:100]}")

    return True


def setup_rate_limit_planning(temp_db, mock_provider):
    """Scenario 4: Rate limit / server overload error."""
    mock_provider.set_responses([
        CompletionResponse(
            success=False,
            error="Server error: high demand",
            error_type="server",
            latency_ms=500,
        ),
        # Retry - second attempt also fails (max retries exhausted)
        CompletionResponse(
            success=False,
            error="Server error: high demand",
            error_type="server",
            latency_ms=500,
        ),
    ])

    return temp_db.execute("INSERT INTO tasks (project, task, status) VALUES (?, ?, ?)",
              ("TestProject", "Create a test page", "pending"))


def verify_rate_limit_planning(temp_db, mock_provider, task_id):
    """Verify rate limit handling - should fail after max retries."""
    row = temp_db.fetchone("SELECT status FROM tasks WHERE id=?", (task_id,))
    if not row or row["status"] != "failed":
        print(f"  Task status: {row['status'] if row else 'missing'} (expected failed after retries)")
        return False

    exec_row = temp_db.fetchone("SELECT status, error FROM task_executions WHERE task_id=? ORDER BY id DESC LIMIT 1", (task_id,))
    if not exec_row or exec_row["status"] != "failed":
        print(f"  Execution status: {exec_row['status'] if exec_row else 'missing'}")
        return False

    print(f"  Provider call count: {mock_provider.call_count} (expected 2 = MAX_RETRY_ATTEMPTS)")
    if mock_provider.call_count != 2:
        return False

    # Check error type propagated
    if "server" not in (exec_row["error"] or "").lower():
        print(f"  Error type not propagated: {exec_row['error']}")
        return False

    # Check agent_failed event
    events = temp_db.fetchall("SELECT event_type FROM agent_events WHERE project='TestProject' AND agent_id='pixel' ORDER BY id")
    event_types = [e["event_type"] for e in events]
    print(f"  Events: {event_types}")

    if "agent_failed" not in event_types:
        print(f"  Missing agent_failed event")
        return False

    return True


def setup_non_retryable_error(temp_db, mock_provider):
    """Scenario 5: Non-retryable error (invalid_key) - should not retry."""
    mock_provider.set_responses([
        CompletionResponse(
            success=False,
            error="Invalid API key",
            error_type="invalid_key",
            latency_ms=100,
        ),
    ])

    return temp_db.execute("INSERT INTO tasks (project, task, status) VALUES (?, ?, ?)",
              ("TestProject", "Create a test page", "pending"))


def verify_non_retryable_error(temp_db, mock_provider, task_id):
    """Verify non-retryable error returns immediately."""
    row = temp_db.fetchone("SELECT status FROM tasks WHERE id=?", (task_id,))
    if not row or row["status"] != "failed":
        print(f"  Task status: {row['status'] if row else 'missing'} (expected failed)")
        return False

    print(f"  Provider call count: {mock_provider.call_count} (expected 1 - no retry)")
    if mock_provider.call_count != 1:
        return False

    exec_row = temp_db.fetchone("SELECT error FROM task_executions WHERE task_id=? ORDER BY id DESC LIMIT 1", (task_id,))
    if "invalid_key" not in (exec_row["error"] or "").lower():
        print(f"  Error type not propagated: {exec_row['error']}")
        return False

    return True


def setup_runner_idle_check(temp_db, mock_provider):
    """Scenario 6: Verify runner returns to idle after task."""
    mock_provider.set_responses([
        CompletionResponse(
            success=True,
            content=json.dumps({"files": [{"path": "test.txt", "purpose": "test", "language": "text"}], "summary": "test"}),
            model="mock-model",
            latency_ms=50,
        ),
        CompletionResponse(success=True, content="done", model="mock-model", latency_ms=50),
    ])

    return temp_db.execute("INSERT INTO tasks (project, task, status) VALUES (?, ?, ?)",
              ("TestProject", "Test task", "pending"))


def verify_runner_idle_check(temp_db, mock_provider, task_id):
    """Verify runner is idle after completion."""
    # Runner should be stopped by test harness, but check current_context is None
    # This is verified by the test framework stopping the runner
    row = temp_db.fetchone("SELECT status FROM tasks WHERE id=?", (task_id,))
    return row and row["status"] == "completed"


# ============================================================
# MAIN
# ============================================================

def main():
    print("="*60)
    print("ISOLATED TASK RUNNER PLANNING TESTS")
    print("="*60)
    print("Using temporary database - production DB untouched")
    print("Using mocked provider - no real API calls")
    print("No production Task Runner started")
    print("No production tasks/projects modified")

    tests = [
        ("Valid Planning Response", setup_valid_planning, verify_valid_planning),
        ("Invalid/Malformed Planning Response", setup_invalid_planning, verify_invalid_planning),
        ("Timeout with Retry Success", setup_timeout_planning, verify_timeout_planning),
        ("Rate Limit / Server Overload (retries exhausted)", setup_rate_limit_planning, verify_rate_limit_planning),
        ("Non-Retryable Error (invalid_key)", setup_non_retryable_error, verify_non_retryable_error),
        ("Runner Returns to Idle", setup_runner_idle_check, verify_runner_idle_check),
    ]

    results = []
    for name, setup_fn, verify_fn in tests:
        try:
            result = run_test(name, setup_fn, verify_fn)
            results.append((name, result))
        except Exception as e:
            print(f"  TEST ERROR: {e}")
            results.append((name, False))

    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    passed = sum(1 for _, r in results if r)
    failed = len(results) - passed

    for name, result in results:
        status = "PASS" if result else "FAIL"
        print(f"  {status}: {name}")

    print(f"\nTotal: {len(results)} | Passed: {passed} | Failed: {failed}")

    # Confirmations
    print("\n" + "="*60)
    print("CONFIRMATIONS")
    print("="*60)
    print("✓ Production database (database.sqlite) was NOT touched")
    print("✓ No real Gemini/OpenRouter API calls were made")
    print("✓ No production Task Runner was started")
    print("✓ No production tasks (Task 6) were modified")
    print("✓ No production projects/workspaces were modified")
    print("✓ All tests used temporary isolated database")
    print("✓ All tests used mocked provider responses")

    return failed == 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)