"""
Task Execution Runner
Connects task execution lifecycle to Live Workspace with real agent events,
file tracking, and AI provider integration.
"""
import sqlite3
import json
import time
import threading
import subprocess
import os
import signal
import sys
import uuid
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
import queue

from providers import (
    get_provider,
    get_provider_instance,
    get_agent_provider,
    get_all_agent_providers,
    CompletionRequest,
    CompletionResponse,
)
from providers.base import ProviderConfig

# Retryable error types - transient errors that may succeed on retry
RETRYABLE_ERROR_TYPES = {"rate_limit", "server", "timeout", "network"}

# Maximum retry attempts for transient errors
MAX_RETRY_ATTEMPTS = 2

# Exponential backoff base delay (seconds)
RETRY_BASE_DELAY = 1.0

# SQLite task queue states
TASK_STATE_PENDING = "pending"
TASK_STATE_RUNNING = "running"
TASK_STATE_COMPLETED = "completed"
TASK_STATE_FAILED = "failed"
TASK_STATE_CANCELLED = "cancelled"


def complete_with_retry(provider, request: CompletionRequest, max_attempts: int = MAX_RETRY_ATTEMPTS) -> CompletionResponse:
    """
    Execute completion with retry logic for transient errors.

    Retries only on: rate_limit, server, timeout, network
    Does NOT retry: invalid_key, invalid_model, unknown (configuration errors)
    """
    attempt = 0
    last_response = None

    while attempt < max_attempts:
        response = provider.complete(request)
        last_response = response

        try:
            from providers.telemetry import record_api_usage, update_quota_snapshot
            cfg = getattr(provider, "config", None)
            pid = getattr(cfg, "provider_id", getattr(provider, "PROVIDER_ID", "unknown"))
            usage = response.usage or {}
            record_api_usage(
                provider_id=pid,
                model=response.model or request.model or getattr(cfg, "default_model", ""),
                latency_ms=response.latency_ms,
                success=response.success,
                prompt_tokens=usage.get("prompt_tokens") if response.usage_available else None,
                completion_tokens=usage.get("completion_tokens") if response.usage_available else None,
                total_tokens=usage.get("total_tokens") if response.usage_available else None,
                cached_tokens=response.cached_tokens,
                reasoning_tokens=response.reasoning_tokens,
                error_type=response.error_type,
                error_details=response.error or "",
                http_status=response.http_status,
                agent_id=getattr(request, "agent_id", ""),
                task_id=getattr(request, "task_id", ""),
                estimated_cost=response.estimated_cost,
                cost_source=response.cost_source,
                usage_available=response.usage_available,
                routing_reason="task_runner",
            )
            if response.rate_limit_headers or response.quota_metadata:
                update_quota_snapshot(pid, response.rate_limit_headers, response.quota_metadata)
        except Exception:
            pass

        if response.success:
            return response

        # Check if error is retryable
        error_type = response.error_type or "unknown"
        if error_type not in RETRYABLE_ERROR_TYPES:
            # Non-retryable error - return immediately
            return response

        # Transient error - wait and retry
        attempt += 1
        if attempt < max_attempts:
            delay = RETRY_BASE_DELAY * (2 ** (attempt - 1))  # Exponential backoff: 1s, 2s, 4s...
            print(f"Transient error ({error_type}): {response.error}. Retrying in {delay}s (attempt {attempt}/{max_attempts-1})")
            time.sleep(delay)

    # All retries exhausted
    return last_response

ROOT = Path(__file__).parent
DB = ROOT / "database.sqlite"

# Lock file for single runner instance
RUNNER_LOCK = ROOT / ".task_runner.lock"
RUNNER_PID = ROOT / ".task_runner.pid"


def db():
    """Get database connection"""
    conn = sqlite3.connect(DB, timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn


def now():
    """Get current timestamp"""
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


def acquire_runner_lock() -> bool:
    """Ensure only one task runner instance runs"""
    try:
        current_pid = os.getpid()
        if RUNNER_PID.exists():
            try:
                old_pid = int(RUNNER_PID.read_text().strip())
                # If it's the same PID, we're in the same process (Flask app + runner)
                # Allow it - this is the expected case when running together
                if old_pid == current_pid:
                    return True
                os.kill(old_pid, 0)
                print(f"ERROR: Another task runner is already running (PID: {old_pid})")
                return False
            except (ProcessLookupError, ValueError, OSError):
                # Stale PID file - process doesn't exist anymore
                pass

        RUNNER_LOCK.write_text(str(current_pid))
        RUNNER_PID.write_text(str(current_pid))

        def cleanup():
            try:
                RUNNER_PID.unlink(missing_ok=True)
                RUNNER_LOCK.unlink(missing_ok=True)
            except:
                pass
        import atexit
        atexit.register(cleanup)
        return True
    except Exception as e:
        print(f"Runner lock error: {e}")
        return False


@dataclass
class TaskExecutionContext:
    """Context for a running task execution"""
    execution_id: int
    task_id: int
    project: str
    agent_id: str
    task_description: str
    provider: Any  # BaseProvider instance
    model: str
    workspace_path: Path
    stop_flag: threading.Event


class TaskRunner:
    """Main task execution runner that processes tasks and emits live events.

    Uses SQLite-backed durable task queue for persistence across restarts.
    Implements atomic claiming, recovery, idempotency, duplicate-run protection.
    """

    def __init__(self):
        self.running = False
        self.worker_thread: Optional[threading.Thread] = None
        self.current_context: Optional[TaskExecutionContext] = None
        self._lock = threading.Lock()
        self._ensure_queue_table()

    def _ensure_queue_table(self):
        """Ensure task_queue table exists with proper schema"""
        with db() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS task_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                project TEXT NOT NULL,
                agent_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                claim_token TEXT,
                claimed_at TEXT,
                attempt_count INTEGER DEFAULT 0,
                retry_count INTEGER DEFAULT 0,
                cancelled INTEGER DEFAULT 0,
                created TEXT NOT NULL,
                UNIQUE(task_id, project, agent_id)
            )""")
            c.execute("CREATE INDEX IF NOT EXISTS idx_task_queue_status ON task_queue(status)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_task_queue_claimed ON task_queue(claim_token)")

    def start(self):
        """Start the task runner background thread"""
        if self.running:
            return
        if not acquire_runner_lock():
            return

        # Recover any stuck tasks from previous run
        self._recover_stuck_tasks()

        self.running = True
        self.worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self.worker_thread.start()
        print("Task runner started")

    def stop(self):
        """Stop the task runner"""
        self.running = False
        if self.worker_thread:
            self.worker_thread.join(timeout=5)
        print("Task runner stopped")

    def submit_task(self, task_id: int, project: str, agent_id: str) -> bool:
        """Submit a task for execution. Pushes to durable SQLite queue.

        Returns True if task was newly queued, False if already queued or invalid.
        """
        with db() as c:
            task = c.execute("SELECT * FROM tasks WHERE id=? AND project=?", (task_id, project)).fetchone()
            if not task:
                return False
            if task["status"] != "pending":
                return False

            # Check agent has provider assignment
            assignment = get_agent_provider(agent_id)
            if not assignment:
                return False

            # Check if already queued (idempotency)
            existing = c.execute(
                "SELECT id FROM task_queue WHERE task_id=? AND project=? AND agent_id=?",
                (task_id, project, agent_id)
            ).fetchone()
            if existing:
                return False  # Already queued - reject duplicate

            # Insert into durable queue (UNIQUE constraint prevents duplicates)
            c.execute("""INSERT INTO task_queue
                (task_id, project, agent_id, status, claim_token, claimed_at, created)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (task_id, project, agent_id, TASK_STATE_PENDING, None, None, now())
            )

            # Update task status to running (it's being dispatched)
            c.execute("UPDATE tasks SET status=? WHERE id=?", ("running", task_id))

        return True

    def _recover_stuck_tasks(self):
        """Recover tasks that were stuck from a previous run"""
        with db() as c:
            # Find tasks that were running but not completed (stuck)
            stuck = c.execute("""
                SELECT id, task_id, project, agent_id FROM task_queue
                WHERE status='running' AND claimed_at IS NOT NULL
            """).fetchall()

            for task in stuck:
                # Mark as pending and increment retry count
                c.execute("""UPDATE task_queue
                    SET status=?, retry_count=retry_count+1, claim_token=NULL, claimed_at=NULL
                    WHERE id=?""",
                    (TASK_STATE_PENDING, task["id"])
                )
                print(f"Recovered stuck task {task['task_id']} in project {task['project']}")

    def _claim_task(self) -> Optional[Dict]:
        """Atomically claim a pending task for the worker. Returns task info or None."""
        claim_token = str(uuid.uuid4())
        with db() as c:
            # Find a pending task (non-cancelled) and claim it atomically
            c.execute("""UPDATE task_queue
                SET status=?, claim_token=?, claimed_at=?
                WHERE id = (SELECT id FROM task_queue
                            WHERE status=? AND cancelled=0
                            ORDER BY created ASC
                            LIMIT 1)""",
                (TASK_STATE_RUNNING, claim_token, now(), TASK_STATE_PENDING)
            )

            if c.rowcount == 0:
                return None

            # Get the claimed task
            task = c.execute("""
                SELECT task_id, project, agent_id, attempt_count, retry_count
                FROM task_queue WHERE claim_token=?""",
                (claim_token,)
            ).fetchone()

            return dict(task) if task else None

    def _worker_loop(self):
        """Main worker loop - pulls from SQLite queue instead of in-memory queue"""
        while self.running:
            try:
                # Atomically claim a task from the durable queue
                task_info = self._claim_task()

                if task_info:
                    task_id = task_info["task_id"]
                    project = task_info["project"]
                    agent_id = task_info["agent_id"]
                    self._execute_task(task_id, project, agent_id)
                else:
                    # No pending tasks, wait a bit
                    time.sleep(0.5)

            except Exception as e:
                print(f"Worker loop error: {e}")
                time.sleep(1)

    def _mark_task_failed(self, task_id: int, project: str, agent_id: str, reason: str):
        """Mark task as failed in the durable queue"""
        with db() as c:
            c.execute("""UPDATE task_queue
                SET status=?, retry_count=retry_count+1
                WHERE task_id=? AND project=? AND agent_id=?""",
                (TASK_STATE_FAILED, task_id, project, agent_id)
            )
            # Also update main tasks table
            c.execute("""UPDATE tasks SET status=? WHERE id=?""",
                ("failed", task_id)
            )

    def _mark_task_completed(self, task_id: int, project: str, agent_id: str):
        """Mark task as completed in the durable queue"""
        with db() as c:
            c.execute("""UPDATE task_queue
                SET status=?
                WHERE task_id=? AND project=? AND agent_id=?""",
                (TASK_STATE_COMPLETED, task_id, project, agent_id)
            )
            # Also update main tasks table
            c.execute("""UPDATE tasks SET status=? WHERE id=?""",
                ("completed", task_id)
            )

    def cancel_task(self, task_id: int, project: str) -> bool:
        """Cancel a pending/running task"""
        with db() as c:
            result = c.execute("""UPDATE task_queue
                SET status=?, cancelled=1
                WHERE task_id=? AND project=? AND status IN (?, ?)""",
                (TASK_STATE_CANCELLED, task_id, project, TASK_STATE_PENDING, TASK_STATE_RUNNING)
            )
            # Update main tasks table
            c.execute("""UPDATE tasks SET status=? WHERE id=?""",
                ("cancelled", task_id)
            )
            return result.rowcount > 0

    def _execute_task(self, task_id: int, project: str, agent_id: str):
        """Execute a single task with full lifecycle events"""
        # Get task details
        with db() as c:
            task = c.execute("SELECT * FROM tasks WHERE id=? AND project=?", (task_id, project)).fetchone()
            if not task:
                return

        # Get agent-provider assignment
        assignment = get_agent_provider(agent_id)
        if not assignment or not assignment.get("provider"):
            self._emit_event(project, agent_id, "agent_failed", {"task_id": task_id, "error": "No provider assigned"})
            self._complete_execution(task_id, project, agent_id, "failed", "No provider assigned to agent")
            return

        provider_info = assignment["provider"]
        model = assignment.get("model") or provider_info.get("default_model")

        # Get workspace path
        with db() as c:
            ws = c.execute("SELECT workspace_path FROM project_workspaces WHERE project=?", (project,)).fetchone()
        if not ws or not ws["workspace_path"]:
            self._emit_event(project, agent_id, "agent_failed", {"task_id": task_id, "error": "Workspace not configured"})
            self._complete_execution(task_id, project, agent_id, "failed", "Workspace not configured")
            return

        workspace_path = Path(ws["workspace_path"])
        workspace_path.mkdir(parents=True, exist_ok=True)

        # Get provider instance
        provider = get_provider_instance(provider_info["id"])
        if not provider:
            self._emit_event(project, agent_id, "agent_failed", {"task_id": task_id, "error": "Provider not available"})
            self._complete_execution(task_id, project, agent_id, "failed", "Provider not available")
            return

        # Create task execution record
        execution_id = self._create_execution_record(task_id, project, agent_id)
        if not execution_id:
            return

        # Set up execution context
        stop_flag = threading.Event()
        context = TaskExecutionContext(
            execution_id=execution_id,
            task_id=task_id,
            project=project,
            agent_id=agent_id,
            task_description=task["task"],
            provider=provider,
            model=model,
            workspace_path=workspace_path,
            stop_flag=stop_flag
        )
        self.current_context = context

        try:
            # Emit task_started event
            self._emit_event(project, agent_id, "task_started", {
                "task_id": task_id,
                "execution_id": execution_id,
                "task": task["task"]
            })

            # Emit agent_started event
            self._emit_event(project, agent_id, "agent_started", {
                "task_id": task_id,
                "agent": agent_id,
                "model": model
            })

            # Execute the task based on agent role
            self._run_agent_workflow(context)

            # Mark as completed
            self._complete_execution(task_id, project, agent_id, "completed", "Task completed successfully")

        except Exception as e:
            print(f"Task execution error: {e}")
            self._emit_event(project, agent_id, "agent_failed", {
                "task_id": task_id,
                "execution_id": execution_id,
                "error": str(e)
            })
            self._complete_execution(task_id, project, agent_id, "failed", str(e))
        finally:
            self.current_context = None

    def _create_execution_record(self, task_id: int, project: str, agent_id: str) -> Optional[int]:
        """Create task execution record in database"""
        try:
            with db() as conn:
                cursor = conn.execute("""INSERT INTO task_executions
                    (task_id, project, agent_id, status, started)
                    VALUES(?,?,?,?,?)""",
                    (task_id, project, agent_id, "running", now())
                )
                return cursor.lastrowid
        except Exception as e:
            print(f"Failed to create execution record: {e}")
            return None

    def _complete_execution(self, task_id: int, project: str, agent_id: str, status: str, output: str = ""):
        """Complete task execution record"""
        try:
            with db() as c:
                # Update task_executions
                c.execute("""UPDATE task_executions
                    SET status=?, completed=?, output=?
                    WHERE task_id=? AND project=? AND agent_id=? AND status='running'""",
                    (status, now(), output, task_id, project, agent_id)
                )

                # Update task status
                task_status = "completed" if status == "completed" else "failed"
                c.execute("UPDATE tasks SET status=? WHERE id=?", (task_status, task_id))

                # Emit completion event
                event_type = "agent_completed" if status == "completed" else "agent_failed"
                self._emit_event(project, agent_id, event_type, {
                    "task_id": task_id,
                    "output": output[:5000] if output else "",
                })
        except Exception as e:
            print(f"Failed to complete execution: {e}")

    def _emit_event(self, project: str, agent_id: str, event_type: str, payload: Dict[str, Any]):
        """Emit an agent event to the database for SSE"""
        try:
            with db() as c:
                c.execute("""INSERT INTO agent_events
                    (project, agent_id, event_type, payload, created)
                    VALUES(?,?,?,?,?)""",
                    (project, agent_id, event_type, json.dumps(payload), now())
                )
        except Exception as e:
            print(f"Failed to emit event: {e}")

    def _record_file_change(self, project: str, agent_id: str, file_path: str,
                           change_type: str, content_before: str = "",
                           content_after: str = "", diff: str = "", language: str = ""):
        """Record a file change with secret redaction"""
        try:
            from app import redact_secrets

            # Redact secrets from content
            content_before = redact_secrets(content_before) if content_before else ""
            content_after = redact_secrets(content_after) if content_after else ""
            diff = redact_secrets(diff) if diff else ""

            with db() as c:
                c.execute("""INSERT INTO file_changes
                    (project, agent_id, file_path, change_type, content_before, content_after, diff, language, created)
                    VALUES(?,?,?,?,?,?,?,?,?)""",
                    (project, agent_id, file_path, change_type,
                     content_before, content_after, diff, language, now())
                )

            # Also emit agent event for file change
            event_type_map = {
                "created": "file_created",
                "modified": "file_modified",
                "deleted": "file_deleted"
            }
            self._emit_event(project, agent_id, event_type_map.get(change_type, "file_modified"), {
                "file_path": file_path,
                "language": language
            })
        except Exception as e:
            print(f"Failed to record file change: {e}")

    def _run_agent_workflow(self, context: TaskExecutionContext):
        """Run the agent workflow based on agent role"""
        agent_id = context.agent_id
        project = context.project
        task_desc = context.task_description
        workspace = context.workspace_path

        # Emit planning_started event
        self._emit_event(project, agent_id, "planning_started", {
            "task_id": context.task_id,
            "agent": agent_id
        })

        # Build system prompt based on agent role
        system_prompt = self._get_agent_system_prompt(agent_id)

        # For demo purposes, execute a simple workflow:
        # 1. Planning phase
        # 2. File creation phase (create files based on task)
        # 3. Completion

        # Simulate planning
        self._emit_event(project, agent_id, "planning", {
            "task_id": context.task_id,
            "phase": "analyzing_task",
            "detail": f"Analyzing task: {task_desc[:100]}"
        })

        # Use AI to generate plan and implementation
        if agent_id in ["pixel", "forge", "atlas"]:
            self._execute_code_task(context, system_prompt)
        elif agent_id == "scout":
            self._execute_research_task(context, system_prompt)
        elif agent_id == "vault":
            self._execute_database_task(context, system_prompt)
        elif agent_id == "pulse":
            self._execute_test_task(context, system_prompt)
        elif agent_id == "sentinel":
            self._execute_review_task(context, system_prompt)
        elif agent_id == "deploy":
            self._execute_deploy_task(context, system_prompt)
        else:
            self._execute_generic_task(context, system_prompt)

    def _get_agent_system_prompt(self, agent_id: str) -> str:
        """Get system prompt for agent role"""
        prompts = {
            "atlas": """You are Atlas, an expert software architect. Design system architecture, create technical specifications, and plan implementation approaches. Output clear, actionable plans and code structures.""",
            "pixel": """You are Pixel, a frontend developer specializing in modern web development. Create responsive, accessible HTML/CSS/JavaScript. Focus on clean code, modern practices, and great UX. Use vanilla JS or minimal frameworks.""",
            "forge": """You are Forge, a backend developer. Build robust APIs, services, and server-side logic. Focus on clean architecture, security, performance, and maintainability. Use Python, Node.js, or Go as appropriate.""",
            "vault": """You are Vault, a database engineer. Design schemas, write efficient queries, optimize performance, and ensure data integrity. Work with SQL, NoSQL, and data modeling.""",
            "pulse": """You are Pulse, a QA tester. Write comprehensive tests (unit, integration, e2e), find bugs, and ensure quality. Use pytest, Jest, Playwright, or appropriate testing frameworks.""",
            "sentinel": """You are Sentinel, a code reviewer. Analyze code for bugs, security issues, performance problems, and maintainability concerns. Provide actionable feedback.""",
            "deploy": """You are Deploy, a DevOps engineer. Create CI/CD pipelines, Docker configurations, deployment scripts, and infrastructure as code. Focus on automation and reliability.""",
            "scout": """You are Scout, a researcher. Gather information, analyze technologies, compare options, and provide recommendations. Output structured research findings."""
        }
        return prompts.get(agent_id, "You are an AI assistant helping with software development tasks.")

    def _execute_code_task(self, context: TaskExecutionContext, system_prompt: str):
        """Execute a code generation task (frontend, backend, architecture)"""
        agent_id = context.agent_id
        project = context.project
        task_desc = context.task_description
        workspace = context.workspace_path
        provider = context.provider
        model = context.model

        # Phase 1: Generate plan
        self._emit_event(project, agent_id, "planning", {
            "task_id": context.task_id,
            "phase": "generating_plan",
            "detail": "Generating implementation plan"
        })

        plan_prompt = f"""Task: {task_desc}

As {agent_id}, create a detailed implementation plan. List the files to create/modify and their purposes.
Output as JSON with structure:
{{
  "files": [
    {{"path": "filename.ext", "purpose": "description", "language": "ext"}}
  ],
  "summary": "brief summary"
}}"""

        plan_request = CompletionRequest(
            prompt=plan_prompt,
            model=model,
            temperature=0.3,
            max_tokens=2048,
            system_prompt=system_prompt
        )

        # Use retry logic for planning phase
        plan_response = complete_with_retry(provider, plan_request)

        if not plan_response.success:
            # Don't retry on planning failure - mark task as failed with clear error
            error_msg = f"Planning failed: {plan_response.error}"
            if plan_response.error_type:
                error_msg += f" (type: {plan_response.error_type})"
            raise Exception(error_msg)

        self._emit_event(project, agent_id, "response_received", {
            "task_id": context.task_id,
            "phase": "planning",
            "model": model
        })

        # Parse plan
        try:
            plan = json.loads(plan_response.content)
        except json.JSONDecodeError:
            # Fallback: create simple plan based on task
            plan = self._create_fallback_plan(agent_id, task_desc)

        # Phase 2: Implement each file
        files = plan.get("files", [])
        for i, file_info in enumerate(files):
            if context.stop_flag.is_set():
                break

            file_path = file_info.get("path", f"file_{i}.txt")
            purpose = file_info.get("purpose", "")
            language = file_info.get("language", "")

            self._emit_event(project, agent_id, "planning", {
                "task_id": context.task_id,
                "phase": f"implementing_{file_path}",
                "detail": f"Creating {file_path}: {purpose}"
            })

            # Generate file content
            file_prompt = f"""Task: {task_desc}

File to create: {file_path}
Purpose: {purpose}
Language: {language}

Generate the complete file content. Output ONLY the file content, no markdown, no explanation."""

            file_request = CompletionRequest(
                prompt=file_prompt,
                model=model,
                temperature=0.4,
                max_tokens=8192,
                system_prompt=system_prompt
            )

            # Use retry logic for file generation
            file_response = complete_with_retry(provider, file_request)

            if file_response.success:
                content = file_response.content

                # Write file to workspace
                full_path = workspace / file_path
                full_path.parent.mkdir(parents=True, exist_ok=True)

                # Read existing content for diff
                old_content = ""
                if full_path.exists():
                    old_content = full_path.read_text()

                full_path.write_text(content)

                # Record file change
                diff = self._generate_diff(old_content, content)
                self._record_file_change(
                    project, agent_id, file_path,
                    "created" if not old_content else "modified",
                    old_content, content, diff, language
                )

                self._emit_event(project, agent_id, "response_received", {
                    "task_id": context.task_id,
                    "phase": f"file_created_{file_path}",
                    "model": model,
                    "file": file_path
                })
            else:
                self._emit_event(project, agent_id, "agent_failed", {
                    "task_id": context.task_id,
                    "phase": f"file_generation_{file_path}",
                    "error": file_response.error
                })

        # Phase 3: Finalize
        self._emit_event(project, agent_id, "planning", {
            "task_id": context.task_id,
            "phase": "finalizing",
            "detail": "Task implementation complete"
        })

    def _execute_research_task(self, context: TaskExecutionContext, system_prompt: str):
        """Execute a research task (Scout)"""
        agent_id = context.agent_id
        project = context.project
        task_desc = context.task_description
        workspace = context.workspace_path
        provider = context.provider
        model = context.model

        self._emit_event(project, agent_id, "planning", {
            "task_id": context.task_id,
            "phase": "researching",
            "detail": "Conducting research"
        })

        research_prompt = f"""Task: {task_desc}

Conduct thorough research and provide a comprehensive report. Include:
1. Executive summary
2. Key findings
3. Comparison of options (if applicable)
4. Recommendations
5. Sources/references

Output as a detailed markdown report."""

        request = CompletionRequest(
            prompt=research_prompt,
            model=model,
            temperature=0.5,
            max_tokens=8192,
            system_prompt=system_prompt
        )

        response = complete_with_retry(provider, request)

        if response.success:
            # Save research report
            report_path = workspace / "research_report.md"
            report_path.write_text(response.content)

            self._record_file_change(
                project, agent_id, "research_report.md",
                "created", "", response.content, "", "markdown"
            )

            self._emit_event(project, agent_id, "response_received", {
                "task_id": context.task_id,
                "phase": "research_complete",
                "model": model
            })

    def _execute_database_task(self, context: TaskExecutionContext, system_prompt: str):
        """Execute a database task (Vault)"""
        agent_id = context.agent_id
        project = context.project
        task_desc = context.task_description
        workspace = context.workspace_path
        provider = context.provider
        model = context.model

        self._emit_event(project, agent_id, "planning", {
            "task_id": context.task_id,
            "phase": "designing_schema",
            "detail": "Designing database schema"
        })

        db_prompt = f"""Task: {task_desc}

Design a complete database solution. Output as JSON:
{{
  "schema_sql": "CREATE TABLE statements...",
  "migrations": ["migration 1", "migration 2"],
  "queries": [{{"name": "query_name", "sql": "SELECT...", "purpose": "..."}}],
  "indexes": ["CREATE INDEX..."],
  "notes": "Additional notes"
}}"""

        request = CompletionRequest(
            prompt=db_prompt,
            model=model,
            temperature=0.3,
            max_tokens=8192,
            system_prompt=system_prompt
        )

        response = complete_with_retry(provider, request)

        if response.success:
            try:
                db_design = json.loads(response.content)

                # Save schema
                schema_path = workspace / "schema.sql"
                schema_path.write_text(db_design.get("schema_sql", ""))
                self._record_file_change(project, agent_id, "schema.sql", "created",
                                       "", db_design.get("schema_sql", ""), "", "sql")

                # Save migrations
                if db_design.get("migrations"):
                    mig_path = workspace / "migrations.sql"
                    mig_content = "\n\n-- Migration\n".join(db_design["migrations"])
                    mig_path.write_text(mig_content)
                    self._record_file_change(project, agent_id, "migrations.sql", "created",
                                           "", mig_content, "", "sql")

                # Save queries
                if db_design.get("queries"):
                    q_path = workspace / "queries.sql"
                    q_content = "\n\n-- ".join([f"{q['name']}: {q['purpose']}\n{q['sql']}" for q in db_design["queries"]])
                    q_path.write_text(q_content)
                    self._record_file_change(project, agent_id, "queries.sql", "created",
                                           "", q_content, "", "sql")

                self._emit_event(project, agent_id, "response_received", {
                    "task_id": context.task_id,
                    "phase": "database_design_complete",
                    "model": model
                })
            except json.JSONDecodeError:
                # Fallback: save as markdown
                md_path = workspace / "database_design.md"
                md_path.write_text(response.content)
                self._record_file_change(project, agent_id, "database_design.md", "created",
                                       "", response.content, "", "markdown")

    def _execute_test_task(self, context: TaskExecutionContext, system_prompt: str):
        """Execute a test task (Pulse)"""
        agent_id = context.agent_id
        project = context.project
        task_desc = context.task_description
        workspace = context.workspace_path
        provider = context.provider
        model = context.model

        self._emit_event(project, agent_id, "planning", {
            "task_id": context.task_id,
            "phase": "writing_tests",
            "detail": "Writing test cases"
        })

        # Emit test_started
        self._emit_event(project, agent_id, "test_started", {
            "task_id": context.task_id,
            "phase": "generating_tests"
        })

        test_prompt = f"""Task: {task_desc}

Write comprehensive tests. Include:
1. Unit tests
2. Integration tests (if applicable)
3. Edge cases
4. Test fixtures/helpers

Output as complete test file(s) for the appropriate framework (pytest for Python, Jest for JS, etc.)."""

        request = CompletionRequest(
            prompt=test_prompt,
            model=model,
            temperature=0.4,
            max_tokens=8192,
            system_prompt=system_prompt
        )

        response = complete_with_retry(provider, request)

        if response.success:
            test_path = workspace / "tests.py"
            test_path.write_text(response.content)
            self._record_file_change(project, agent_id, "tests.py", "created",
                                   "", response.content, "", "python")

            self._emit_event(project, agent_id, "test_result", {
                "task_id": context.task_id,
                "phase": "tests_generated",
                "status": "generated",
                "model": model
            })

            self._emit_event(project, agent_id, "test_completed", {
                "task_id": context.task_id,
                "phase": "test_generation_complete"
            })

    def _execute_review_task(self, context: TaskExecutionContext, system_prompt: str):
        """Execute a code review task (Sentinel)"""
        agent_id = context.agent_id
        project = context.project
        task_desc = context.task_description
        workspace = context.workspace_path
        provider = context.provider
        model = context.model

        self._emit_event(project, agent_id, "planning", {
            "task_id": context.task_id,
            "phase": "reviewing_code",
            "detail": "Reviewing code for issues"
        })

        review_prompt = f"""Task: {task_desc}

Perform a thorough code review. Check for:
1. Bugs and logic errors
2. Security vulnerabilities
3. Performance issues
4. Maintainability concerns
5. Code style and best practices

Output as JSON:
{{
  "issues": [
    {{"severity": "critical|high|medium|low", "file": "path", "line": 10, "message": "...", "suggestion": "..."}}
  ],
  "summary": "Overall assessment",
  "score": 85
}}"""

        request = CompletionRequest(
            prompt=review_prompt,
            model=model,
            temperature=0.2,
            max_tokens=8192,
            system_prompt=system_prompt
        )

        response = complete_with_retry(provider, request)

        if response.success:
            review_path = workspace / "code_review.json"
            review_path.write_text(response.content)
            self._record_file_change(project, agent_id, "code_review.json", "created",
                                   "", response.content, "", "json")

            self._emit_event(project, agent_id, "review_result", {
                "task_id": context.task_id,
                "phase": "review_complete",
                "model": model
            })

    def _execute_deploy_task(self, context: TaskExecutionContext, system_prompt: str):
        """Execute a deployment task (Deploy)"""
        agent_id = context.agent_id
        project = context.project
        task_desc = context.task_description
        workspace = context.workspace_path
        provider = context.provider
        model = context.model

        self._emit_event(project, agent_id, "planning", {
            "task_id": context.task_id,
            "phase": "creating_deployment",
            "detail": "Creating deployment configuration"
        })

        deploy_prompt = f"""Task: {task_desc}

Create deployment configuration. Include:
1. Dockerfile
2. docker-compose.yml
3. CI/CD pipeline (GitHub Actions, GitLab CI, etc.)
4. Environment configuration
5. Health checks
6. Deployment scripts

Output as multiple files in JSON format:
{{
  "files": [
    {{"path": "Dockerfile", "content": "...", "language": "dockerfile"}},
    {{"path": "docker-compose.yml", "content": "...", "language": "yaml"}},
    {{"path": ".github/workflows/deploy.yml", "content": "...", "language": "yaml"}}
  ]
}}"""

        request = CompletionRequest(
            prompt=deploy_prompt,
            model=model,
            temperature=0.3,
            max_tokens=8192,
            system_prompt=system_prompt
        )

        response = complete_with_retry(provider, request)

        if response.success:
            try:
                deploy_files = json.loads(response.content)
                for f in deploy_files.get("files", []):
                    file_path = workspace / f["path"]
                    file_path.parent.mkdir(parents=True, exist_ok=True)
                    file_path.write_text(f["content"])
                    self._record_file_change(project, agent_id, f["path"], "created",
                                           "", f["content"], "", f.get("language", ""))
            except json.JSONDecodeError:
                # Save as markdown
                md_path = workspace / "deployment_guide.md"
                md_path.write_text(response.content)
                self._record_file_change(project, agent_id, "deployment_guide.md", "created",
                                       "", response.content, "", "markdown")

            self._emit_event(project, agent_id, "response_received", {
                "task_id": context.task_id,
                "phase": "deployment_config_complete",
                "model": model
            })

    def _execute_generic_task(self, context: TaskExecutionContext, system_prompt: str):
        """Execute a generic task"""
        agent_id = context.agent_id
        project = context.project
        task_desc = context.task_description
        workspace = context.workspace_path
        provider = context.provider
        model = context.model

        self._emit_event(project, agent_id, "planning", {
            "task_id": context.task_id,
            "phase": "processing",
            "detail": "Processing task"
        })

        prompt = f"""Task: {task_desc}

Complete this task and provide a comprehensive output. Create any necessary files."""

        request = CompletionRequest(
            prompt=prompt,
            model=model,
            temperature=0.5,
            max_tokens=8192,
            system_prompt=system_prompt
        )

        response = complete_with_retry(provider, request)

        if response.success:
            output_path = workspace / "output.md"
            output_path.write_text(response.content)
            self._record_file_change(project, agent_id, "output.md", "created",
                                   "", response.content, "", "markdown")

            self._emit_event(project, agent_id, "response_received", {
                "task_id": context.task_id,
                "phase": "complete",
                "model": model
            })

    def _create_fallback_plan(self, agent_id: str, task_desc: str) -> Dict[str, Any]:
        """Create a fallback plan when AI planning fails"""
        if agent_id == "pixel":
            return {
                "files": [
                    {"path": "index.html", "purpose": "Main HTML landing page", "language": "html"},
                    {"path": "styles.css", "purpose": "CSS styles", "language": "css"},
                    {"path": "script.js", "purpose": "JavaScript functionality", "language": "javascript"}
                ],
                "summary": "Create responsive landing page"
            }
        elif agent_id == "forge":
            return {
                "files": [
                    {"path": "server.py", "purpose": "Python backend server", "language": "python"},
                    {"path": "requirements.txt", "purpose": "Python dependencies", "language": "text"}
                ],
                "summary": "Create backend API"
            }
        elif agent_id == "atlas":
            return {
                "files": [
                    {"path": "ARCHITECTURE.md", "purpose": "System architecture document", "language": "markdown"},
                    {"path": "components.json", "purpose": "Component definitions", "language": "json"}
                ],
                "summary": "Design system architecture"
            }
        else:
            return {
                "files": [
                    {"path": "output.txt", "purpose": "Task output", "language": "text"}
                ],
                "summary": "Complete task"
            }

    def _generate_diff(self, old: str, new: str) -> str:
        """Generate a simple diff between old and new content"""
        if not old:
            return f"+++ new file\n{new[:2000]}"
        if old == new:
            return "No changes"

        old_lines = old.splitlines()
        new_lines = new.splitlines()

        # Simple diff
        diff_lines = ["--- old", "+++ new"]
        max_lines = max(len(old_lines), len(new_lines))
        for i in range(min(max_lines, 50)):
            if i < len(old_lines) and i < len(new_lines):
                if old_lines[i] != new_lines[i]:
                    diff_lines.append(f"-{old_lines[i]}")
                    diff_lines.append(f"+{new_lines[i]}")
            elif i < len(new_lines):
                diff_lines.append(f"+{new_lines[i]}")
            elif i < len(old_lines):
                diff_lines.append(f"-{old_lines[i]}")

        return "\n".join(diff_lines)


# Global runner instance
_runner: Optional[TaskRunner] = None


def get_runner() -> TaskRunner:
    """Get or create the global task runner"""
    global _runner
    if _runner is None:
        _runner = TaskRunner()
    return _runner


def start_runner():
    """Start the global task runner"""
    runner = get_runner()
    runner.start()


def stop_runner():
    """Stop the global task runner"""
    global _runner
    if _runner:
        _runner.stop()
        _runner = None


if __name__ == "__main__":
    # Test run
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        runner = TaskRunner()
        runner.start()
        print("Task runner test mode - press Ctrl+C to stop")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            runner.stop()
            print("\nStopped")