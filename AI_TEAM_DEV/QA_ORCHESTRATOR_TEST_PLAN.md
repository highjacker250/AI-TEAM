# QA Test PLAN — future orchestrator (document only; NOT implemented; NOT a claim of passing)

**Owner:** OpenCode (QA). **Target:** future Claude-owned `task_runner`/`core.agent_lifecycle`/orchestrator. **No edits to app.py/core/providers/task_runner; no production; no network; no real keys; no fake. NOT RUN — plan only.** Execute later on **isolated temp SQLite + temp workspace + temp locks + mocked provider** (patch `complete_with_retry`/`get_provider_instance`/`get_agent_provider`; `appmod.DB`,`pm.DB`,`tr.DB`,`tr.RUNNER_*`,`appmod.ROOT`; never production `database.sqlite`).

---

## A. Task is persisted in SQLite
1. **`test_task_persisted_pending`.** `POST /api/task` (or `POST /api/live-workspace/task/...`) → task row `status='pending'`,`project`,`task`,`created`. `GET /api/tasks`. 
2. **`test_task_status_transitions`.** `pending→running→completed`, or `→failed`, or `→cancelled`. `task_executions`. `agent_events`. No fake. 
3. **`test_task_events_recorded`.** `agent_started`,`planning`,`file_*`,`agent_completed`,`agent_failed`,`task_*`. 

## B. Survives restart (server restart data safe)
4. **`test_task_survives_restart`.** create task + execution + `agent_events` + `file_changes` + `terminal_commands` + `cli_*` in isolated SQLite; **close; re-open app on same temp DB; assert rows intact; `init()` doesn't wipe; `CREATE TABLE IF NOT EXISTS`; no `DROP`.** `PRAGMA foreign_keys`. 
5. **`test_running_execution_recovered`.** on restart, a `task_executions.status='running'` not left as permanent; honest `unknown`/`stopped`/retry; not `completed`. 
6. **`test_db_persistence_no_reset`.** no production; no reset; WAL safe. 

## C. Task is NOT duplicated
7. **`test_no_duplicate_dispatch`.** `submit_task` twice same `task_id`. `status='pending'` gate (`if task["status"]!="pending": return False`) + `UPDATE status='running'`. **one execution.** Not double-run. 
8. **`test_idempotency_token`.** repeated `POST` same key → one task. (currently NOT verified; `POST /api/task` no idempotency.) 
9. **`test_no_duplicate_agent_work`.** no two workers same `task_id`. `acquire_runner_lock` single runner. **currently `acquire_runner_lock` atexit/restored-global bug (P0-11); `DATABASE_PATH` ignored; retest.** 
10. **`test_cancel_then_no_rerun`.** cancel resets `pending` but doesn't auto re-run; no `_complete_execution` overwrites `cancelled`. 

## D. Failed or stopped agent honest status
11. **`test_failed_task_status`.** provider `success=False` → `_complete_execution('failed')`,`tasks='failed'`,`agent_failed`, honest error; no `completed`. **`_execute_*` swallows some file errors!** 
12. **`test_stopped_cancel_status`.** `POST /api/live-workspace/task/<id>/cancel` → `task_executions='cancelled'`,`tasks='pending'`,`stop_flag`; **NOT then `completed`. currently `_complete_execution('completed')` race; retest.** `_execute_deploy_task` no `stop_flag`. 
13. **`test_cli_stopped_honest`.** `/api/workspace/cli-chat/run/<id>/stop` + `was_stopped` + `killpg`; `stopped`. `_cleanup_pty_process`. 
14. **`test_agent_liveness_honest`.** `/api/agents/status`,`/api/agents/liveness`. **configured≠online; not fake; `execution_available`.** `/api/agents/execution-status` currently mock. 
15. **`test_no_provider_honest`.** no provider → `agent_failed`,`NOT_CONFIGURED`, not fake. `submit_task` no `enabled` check; `/api/workspace/chat` no invitation. 

## E. No output is fabricated
16. **`test_no_fabricated_output`.** empty provider → `(Agent completed with no text output.)` honest not fake; `agent_reply=null` + `warning`. 
17. **`test_honest_not_dispatched`.** `POST /api/task` `"not connected"`,`pending`, no `task_executions`. `/api/chat`. `/api/agent/toggle ui_only`. `/api/agents/execution-status`. 
18. **`test_no_fake_verified`.** repository catalog verified=0; skills `verified=false`; **not hardcoded `verified=true`** (currently violated `get_skills_catalog` 8); `no fake installed`. 
19. **`test_output_redacted`.** `redact_secrets`. no secret in logs/events/`error_details`/`file_changes`. 
20. **`test_streaming_real`.** SSE `done/error`; CLI `_AdapterStreamParser` no hidden CoT; no fake stream; `terminal` real; **`_monitor_pty_process` no completed/redact currently.** 

## F. Workspace containment & permissions
21. `_safe_workspace_path`. **`task_runner` P0-7 no containment currently.** `.env`. `project=all`. `no auth`. `mcp`. `shell`. project isolation. 

## G. Restart/locks
22. `acquire_runner_lock`. `app.acquire_lock`. atexit. `.task_runner.*`. `.app.*`. `DATABASE_PATH`. single runner. no `os.unlink` production. (`test_runner.py` made safe.) 

---

**Safe commands (future, isolated):** `python3 -m pytest tests -q`, `python3 -m pytest tests/test_qa_regression_pinned.py -q`. **NOT** bare `pytest`, **NOT** `test_runner.py`. 
**Status:** `DOCUMENT ONLY; NOT VERIFIED; no fake PASS.` Currently **P0-1 (concurrently fixed?), `P0-7`,`P0-9`,`P0-11`,`submit_task enabled`,`cancellation`,`_cleanup_pty`,`_monitor_pty`,`hardcoded verified`,`/api/task`,`/api/chat`,`mock`,`providers.crypto`,`core/__init__ shadow`,`19/20→20/21`,`FTS`,`mcp`,`shell` still open/concurrent** → would **FAIL** until Claude fixes. 
