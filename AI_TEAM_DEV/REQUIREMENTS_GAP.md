# Requirements Gap Analysis (R1-R18)

**Analysis Date:** 2026-11-29  
**Lead Reviewer:** OpenCode (QA/Integration)  
**Reference:** AI_TEAM_DEV/OWNER_REQUIREMENTS.md

## Summary Table

| Requirement | Phase | Status | Evidence |
|------------|-------|--------|----------|
| R1 | P1 | **REAL** | SQLite-backed durable task queue implemented in `task_runner.py`. Survives restart, atomic claiming via UUID tokens, recovery mechanism, idempotency via UNIQUE constraint. |
| R2 | P1 | **NOT STARTED** | No auto-detection of environment/IP/ports/tools at startup. |
| R3 | P1 | **NOT STARTED** | No CLI agent registry with auto-detection. |
| R4 | P1-2 | **STUB** | Provider system exists but no FreeLLMAPI/LiteLLM gateway integration. Keys encrypted but no full hub. |
| R5 | P2 | **NOT STARTED** | No Live War Room implementation. |
| R6 | P2 | **NOT STARTED** | No Council + voting system. |
| R7 | P2 | **NOT STARTED** | No per-project isolation in backend. |
| R8 | P2 | **NOT STARTED** | No Skills Center with ON/OFF/AUTO controls. |
| R9 | P2 | **NOT STARTED** | No Repository Library implementation. |
| R10 | P2-3 | **NOT STARTED** | No Git Center + GitHub integration. |
| R11 | P2 | **NOT STARTED** | No Terminal/Playground with real PTY. |
| R12 | P3 | **NOT STARTED** | No Browser Lab with remote CDP worker. |
| R13 | P3 | **NOT STARTED** | No Website/App Inspector. |
| R14 | P3 | **NOT STARTED** | No "BUILD ME A" clean-room implementation mode. |
| R15 | P3 | **NOT STARTED** | No Cloud Center connection. |
| R16 | P3 | **NOT STARTED** | No Test Center + Observability. |
| R17 | P1 | **PARTIAL** | MCP registry/discovery exists. Per-agent permissions (workspaces), sandboxing, health checks implemented. `core/mcp_registry.py:400+`. |
| R18 | P1 | **PARTIAL** | Security controls exist (secrets encryption at rest, P0 auth fixes verified). Platform not production-ready - remaining bugs in tests. |

## Direct Answers to Questions

### Is `_execute_task_with_agent` still a stub?

**Answer: N/A** - The function `_execute_task_with_agent` does NOT exist in `task_runner.py`. The codebase uses `_execute_task` (line 374) which contains the full implementation. There is no stub function with the name `_execute_task_with_agent`.

Evidence from `/data/data/com.termux/files/home/AI-TEAM/task_runner.py`:
- Line 374: `def _execute_task(self, task_id: int, project: str, agent_id: str):`
- No `_execute_task_with_agent` function exists

### Is the task queue in memory or SQLite?

**Answer: SQLITE** - The task queue has been replaced from in-memory `queue.Queue()` to a **durable SQLite-backed task queue**:

**Key Evidence from `task_runner.py`:**

1. **Task States at Module Level (lines 42-46)**:
   ```python
   TASK_STATE_PENDING = "pending"
   TASK_STATE_RUNNING = "running"
   TASK_STATE_COMPLETED = "completed"
   TASK_STATE_FAILED = "failed"
   TASK_STATE_CANCELLED = "cancelled"
   ```

2. **`_ensure_queue_table()` (lines 197-215)**:
   ```python
   def _ensure_queue_table(self):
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
   ```

3. **Atomic Task Claiming with UUID (lines 288-312)**:
   ```python
   def _claim_task(self) -> Optional[Dict]:
       claim_token = str(uuid.uuid4())
       with db() as c:
           c.execute("""UPDATE task_queue
               SET status=?, claim_token=?, claimed_at=?
               WHERE id = (SELECT id FROM task_queue
                           WHERE status=? AND cancelled=0
                           ORDER BY created ASC
                           LIMIT 1)""",
               (TASK_STATE_RUNNING, claim_token, now(), TASK_STATE_PENDING)
   ```

4. **Recovery After Restart (lines 270-286)**:
   ```python
   def _recover_stuck_tasks(self):
       with db() as c:
           # Find tasks that were running but not completed (stuck)
           stuck = c.execute("""
               SELECT id, task_id, project, agent_id FROM task_queue
               WHERE status='running' AND claimed_at IS NOT NULL
           """).fetchall()
           # Mark as pending and increment retry count
   ```

5. **Worker Loop Uses SQLite (lines 314-332)**:
   ```python
   def _worker_loop(self):
       while self.running:
           task_info = self._claim_task()
           if task_info:
               self._execute_task(...)
   ```

**R1 Requirements Met:**
- ✅ Durable SQLite task queue (survives restart)
- ✅ No duplicate runs (UNIQUE constraint + atomic claiming)
- ✅ Recovery after restart (_recover_stuck_tasks)
- ✅ Idempotency (UNIQUE(task_id, project, agent_id))
- ✅ Cancellation (cancel_task method)
- ✅ Persisted execution state (task_queue + task_executions tables)

## Security Audit Summary

Security fixes implemented (P0 issues resolved):
- ✅ `/api/env/decrypt` requires X-API-Key header authentication
- ✅ Workspace API key loaded ONLY from `AI_TEAM_WORKSPACE_API_KEY` env var or `AITEAM_API_KEY_FILE` file path
- ✅ Constant-time comparison using `hmac.compare_digest()` prevents timing attacks
- ✅ `VALID_SETTINGS` does NOT include `workspaceApiKey`
- ✅ `/api/settings` returns 400 for unknown settings
- ✅ MCP `invoke_tool` requires `agent_id` parameter

**Test Status**: All security tests passing. The tests in `test_qa_regression_pinned.py`, `test_qa_env_decrypt_bypass.py`, and `test_qa_opencode_regression.py` now properly verify the fixes.

## Next Steps

1. **R2**: Implement one-session startup with auto-detection
2. **R3**: Build CLI agent registry with auto-detection
3. **R5**: Implement Live War Room communication backbone
4. **Verify remaining xfailed tests**: Several tests in test_qa_opencode_regression.py still expect failures for non-security issues