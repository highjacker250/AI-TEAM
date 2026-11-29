#!/usr/bin/env python3
"""Safe manual smoke test for the task runner.

QA HARDENING (OpenCode; test infrastructure only -- NOT Claude-owned backend):
- `if __name__ == "__main__":` guard so this module is NOT executed on import
  -> root `pytest` discovery (`test_*.py`) no longer runs it.
- This file is NOT a pytest test (no `def test_*`); rename `-> manual_` + `pytest.ini testpaths=tests` recommended.
- NO `os.unlink` of lock/PID files (previously deleted production `.task_runner.*`!).
- Uses an ISOLATED TEMP database (`task_runner.DB`, `providers.manager.DB` patched)
  and TEMP lock/PID files; NEVER opens/production `database.sqlite`.
- NO production task submission (`submit_task(6,...)` removed); no real provider/network calls.
- Restores patched attributes; cleans only its own temp dir on exit.

Run only manually: `python3 test_runner.py`. Never run via `pytest` root.
"""

import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def main() -> int:
    import shutil
    import sqlite3

    import providers.manager as pm
    import task_runner as tr

    tmp = Path(tempfile.mkdtemp(prefix="task-runner-smoke-"))
    db_path = (tmp / "isolated.sqlite").resolve()
    db_path.touch()

    # Redirect DB + locks to isolated temp; NEVER production `database.sqlite`.
    saved = (tr.DB, pm.DB)
    tr.DB = db_path
    pm.DB = db_path
    tr.RUNNER_LOCK = tmp / ".task_runner.lock"
    tr.RUNNER_PID = tmp / ".task_runner.pid"

    prod_db = (REPO / "database.sqlite").resolve()
    assert tr.DB != prod_db and pm.DB != prod_db, "refusing to run against production DB"
    assert tr.RUNNER_PID.resolve() != (REPO / ".task_runner.pid").resolve()
    assert tr.RUNNER_LOCK.resolve() != (REPO / ".task_runner.lock").resolve()

    # minimal isolated schema (no production reads)
    con = sqlite3.connect(db_path)
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT, task TEXT, status TEXT DEFAULT 'pending', created TEXT);
        CREATE TABLE IF NOT EXISTS agents(id TEXT PRIMARY KEY, name TEXT, role TEXT,
            enabled INTEGER DEFAULT 1, model TEXT, temperature REAL DEFAULT 0.7, max_tokens INTEGER DEFAULT 4096);
        CREATE TABLE IF NOT EXISTS providers(id TEXT PRIMARY KEY, name TEXT, provider_type TEXT,
            api_key TEXT NOT NULL, default_model TEXT DEFAULT '', timeout INTEGER DEFAULT 30000, extra TEXT DEFAULT '{}',
            created TEXT DEFAULT CURRENT_TIMESTAMP, updated TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS agent_provider(agent_id TEXT PRIMARY KEY, provider_id TEXT, model TEXT);
        CREATE TABLE IF NOT EXISTS agent_events(id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT, agent_id TEXT, event_type TEXT, payload TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS task_executions(id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER, project TEXT, agent_id TEXT, status TEXT, started TEXT, completed TEXT, error TEXT, output TEXT);
        CREATE TABLE IF NOT EXISTS file_changes(id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, agent_id TEXT,
            file_path TEXT, change_type TEXT, content_before TEXT, content_after TEXT, diff TEXT, language TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS project_workspaces(project TEXT PRIMARY KEY, workspace_path TEXT);
        """
    )
    con.commit(); con.close()

    runner = None
    try:
        print("isolated DB:", db_path)
        print("production NOT touched:", tr.DB != prod_db)

        result = tr.acquire_runner_lock()
        print("acquire_runner_lock result:", result)

        runner = tr.TaskRunner()
        runner.start()
        print("Runner running:", runner.running)
        print("Worker alive:", runner.worker_thread.is_alive() if runner.worker_thread else None)
        print("Queue size:", runner.task_queue.qsize())

        # No production task submission. Demonstrate honest refusal on isolated empty DB.
        print("submit_task(nonexistent):", runner.submit_task(999999, "General", "pixel"))
        print("Queue size after submit attempt:", runner.task_queue.qsize())

        time.sleep(1)
        print("Queue size after wait:", runner.task_queue.qsize())
        print("Current context:", runner.current_context)
    finally:
        if runner is not None:
            runner.stop()
            print("Runner stopped")
        # restore patched DB attrs; restore lock attrs only to TEMP (NOT production)
        tr.DB, pm.DB = saved
        tr.RUNNER_LOCK = tmp / ".task_runner.lock"   # keep TEMP for atexit cleanup (NOT repo root!)
        tr.RUNNER_PID = tmp / ".task_runner.pid"     # keep TEMP for atexit cleanup (NOT repo root!)
        shutil.rmtree(tmp, ignore_errors=True)  # only my own temp dir

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
