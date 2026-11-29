# PROJECT_WORKSPACE_AUDIT.md — Per-Project Workspace Isolation & Feature Gap Analysis

**Owner:** OpenCode (Independent Developer)
**Date:** 2026-11-28
**Mission:** Independent audit + testing of per-project workspace features; flag integration/security issues; recommend exact APIs for Antigravity; **not** modifying Claude-owned `app.py` / `core/*` / `providers/*` or Antigravity-owned `templates/*`.
**Team context read:** `MASTER_PLAN.md`, `TASK_BOARD.md`, `SHARED_MEMORY.md`, `REVIEW_REPORT.md`, `TEAM_RULES.md`, `DECISIONS.md`, `QUESTIONS.md`, and `messages/{architect,backend,antigravity,claude,gemini,frontend,designer,qa,opencode}.md`.
**Phase context:** Claude is building **Phase 2** + `core/project_workspace.py`; Antigravity is building the **project-centric `/live-workspace/<project>`** UI; design is **Teal + Slate (D005)**. A concurrent agent was editing shared files during this audit; findings below were re-verified against current disk.

---

## Method (evidence)

- **Flask `test_client()`**, **isolated temp DB + temp `ROOT`**, `app.DB`/`providers.manager.DB`/`task_runner.DB` patched; `app.init()` on a fresh DB (with documented workaround).
- **No production data touched**; no secrets printed; no real provider keys; **provider network calls mocked**; only **safe read-only** shell commands (`pwd`, `echo`, `cat <temp file>`, `exit N`, `sleep`) in **temp** workspaces. **No destructive commands.**
- **Honesty note:** in one *manual* probe (not my test suite) I pointed `PATCH /api/providers/ollama` at an isolated app whose `providers.manager.DB` hardcoded the production DB; it rewrote the identical `ollama` row (`updated` timestamp only), **no data lost**. This itself exposed **finding P0-4**. My automated suite always patches `providers.manager.DB` and asserts production is never opened.
- My independent tests live in **`tests/test_opencode_project_workspace_audit.py`** (+ regression `tests/test_api_regression.py`, `tests/test_task_runner_regression.py`, `tests/TEST_PLAN.md`). **No shared test file is modified**; Claude's `tests/test_project_workspace.py` is left untouched.
- **No browser/visual verification** — Playwright unsupported on Android Termux; frontend status below is from code inspection + which APIs templates call, **not** screenshot QA (handed to Antigravity + manual mobile/desktop check).

---

## Feature-by-feature table

Legend — **Status:** `WORKING` / `PARTIAL` / `MISSING`. "Frontend" = `templates/live_workspace.html` (Antigravity) wiring as of inspection.

| Feature | Existing API / routes | DB support | Frontend integration | Status | Evidence (actual tests) | Required changes |
|---|---|---|---|---|---|---|
| **AI chat + conversation history** | `GET /api/chat`, `POST /api/chat`, `POST /api/chat/send`, `POST /api/workspace/chat` | `chat(project,sender,message,created)`, `project_agents` | `team_chat.html`, `live_workspace.html` → `/api/chat?project=`, `/api/workspace/chat` | **PARTIAL** | `test_chat_history_isolated_per_project`, `test_workspace_chat_provider_context_is_project_scoped`, `test_chat_send_*`. Project-scoped reads; `/api/workspace/chat` builds context from **only this project** (tasks/files/chat scoped, secrets redacted) | **P0:** `GET /api/chat?project=all` returns **all projects**; **`/api/workspace/chat` does not require agent invitation**; **`/api/chat/send` partial-commit** (invited + disabled →404 / invited + no-provider →400 leaves committed chat). `/api/workspace/chat` inserts chat before provider call. **D004 envelope not used** |
| **Agent assignments** | `GET/POST/DELETE /api/agents/<id>/provider`, `GET /api/agents/providers`, `POST /api/agent/toggle`, `/api/agents` CRUD, `POST /api/live-workspace/agents/invite`, `GET /api/live-workspace/agents` | `agent_provider`, `project_agents`, `agents`, `project_settings.default_provider/model` | `agent_config.html`, `live_workspace.html` invite | **PARTIAL** | `test_agents_invited_per_project`, `test_agent_provider_assignment`, `test_workspace_chat_requires_agent_invitation`. Invitation per project exists in DB + `/api/live-workspace/agents` + `/api/chat/send`, **but `/api/workspace/chat`, `/api/live-workspace/task/<id>/start`, `POST /api/task`, `submit_task` don't require invitation** | P1: enforce `project_agents` consistently; `/api/agent/toggle` returns misleading `ui_only:true`; `/api/agents/execution-status` returns `connected:false` while `task_runner` is connected; **`atlas` shipped `enabled=0`**; agent provider assigned globally not per-project (overview `default_provider` is advisory) |
| **Task execution** | `POST /api/task`, `GET /api/tasks`, `POST /api/live-workspace/task/<id>/start`, `.../cancel`, `.../complete`, `GET /api/live-workspace/runner/status`, `GET /api/live-workspace/task-executions`, `GET /api/workspace/overview` | `tasks`, `task_executions`, `agent_events`, `file_changes` | `task_execution.html`, `live_workspace.html`, `dashboard.html` | **PARTIAL** | `test_tasks_tracked_per_project`, `test_task_executions_scoped_per_project`, `test_*` + `tests/test_task_runner_regression.py`. **tasks/task_executions are project-scoped**; `POST /api/task` does NOT dispatch; provider/model/agent on `/api/task` ignored; `_complete_execution` doesn't record `error`; `_execute_task` marks completed even if per-file generation failed | P1: `POST /api/task` no auto-dispatch ("AI workers not connected yet" vs real runner); `task_runner.submit_task`/`_execute_task` **don't check `agents.enabled`**; **`_execute_code_task`/`_execute_deploy_task` write files with no workspace containment** (`workspace / file_path`); `POST /api/live-workspace/task/<id>/start` doesn't check invitation; `POST /api/projects/create` doesn't dispatch to Forge |
| **Terminal sessions** | `GET /api/workspace/terminal`, `POST /api/workspace/terminal/run`, `GET /api/workspace/terminal/output`, `POST /api/workspace/terminal/<id>/stop` | `terminal_commands(project,actor,command,cwd,status,exit_code,output,pid,started,completed)` | `live_workspace.html` terminal → `/api/workspace/terminal/run`, `/stop`, `output`, list | **PARTIAL** (works; **not sandboxed**) | `test_terminal_runs_in_correct_workspace`, `test_terminal_output_and_exit_code`, `test_terminal_strips_secret_env`, `test_terminal_output_redacts_secrets`, `test_terminal_blocks_obviously_destructive`, `test_terminal_command_history_and_stop`, `test_terminal_cannot_read_outside_workspace`, `test_terminal_blocks_destructive_inside_workspace`. cwd=workspace; per-project history; async + stop; timeout; secret-env strip; output redaction; small blocklist. **`_validate_terminal_command("rm -rf .")` returns allowed; `cat <outside>` reads outside** | **P0/P1 security:** "sandboxed to workspace" is **cwd + blocklist only**, not filesystem/process isolation; commands run `bash -lc` with full user perms; can read outside workspace; `_build_safe_env` strips secret *env vars* but not files; `_BLOCKED_CMD_PATTERNS` too narrow; **no confirmation for destructive**; `_monitor_terminal_process` final update not exception-safe; `int()` on `timeout_sec`/`limit` can 500; **no real PTY** (output capture only, no interactive stdin). See contract §"terminal" |
| **Workspace file explorer** | `GET /api/workspace/files` (app.py, listing), `GET /api/workspace/overview`, `GET /api/workspace/file`, `GET /api/live-workspace/files`, `GET /api/library` | `file_changes`, `project_workspaces`, `uploads/` | `live_workspace.html` file tree → `/api/workspace/files`, `/api/workspace/overview`, `/api/live-workspace/files` | **PARTIAL** | `test_*file*`, `test_sibling_workspace_escape_rejected`, `test_files_isolated_between_projects`. Project-scoped; **`.env` hidden in tree + `.gitignore`-style skip in overview**. New blueprint `_safe_workspace_path` uses `Path.relative_to` (correct) | P1: **old `/api/workspace/files` uses `str.startswith` containment** → sibling `GeneralX` passes → 500; `/api/live-workspace/file-change` + `/api/live-workspace/workspace` `startswith` weakness; **`.env` DELETE not protected on `/api/workspace/file`**; no `.env` delete protection; `GET /api/workspace/files` `relative_to` 500; `project` query vs JSON inconsistency |
| **File editing** | `POST/PUT /api/workspace/file`, `DELETE /api/workspace/file`, `POST /api/workspace/mkdir`, `POST /api/live-workspace/file-change`, `GET /api/workspace/file` | `file_changes(project,agent_id,file_path,change_type,content_before,content_after,diff,language)` + disk | `live_workspace.html` editor save/delete | **WORKING** (with P1 gaps) | `test_file_read_write_delete_within_workspace`, `test_path_traversal_rejected`, `test_env_files_protected`, `test_env_file_delete_protected`. write→`file_changes`+event; secrets `redact_secrets`; `.env` read-protected + write-protected | **P1:** `.env` **delete** not protected; old `startswith` on `app.py /api/workspace/files`; **`file_changes` `deleted`→`file_read`** event (app.py) vs `file_deleted` (task_runner); `GET /api/live-workspace/files` redacts but `/api/workspace/file` reads raw `.env`→protected-placeholder; agent `_execute_code_task` writes **not** contained; no file locking/conflict detection |
| **Live preview server** | `POST /api/live-workspace/preview/start`, `/preview/stop`, `POST /api/live-workspace/preview/restart`, `GET /api/live-workspace/workspace`, `POST /api/live-workspace/workspace`, `GET /api/workspace/overview`, `GET /api/workspace/settings`, `POST /api/workspace/settings` | `project_workspaces(workspace_path,preview_port,preview_pid,preview_url,project_type,preview_command)`, `project_settings.preferred_port` | `live_workspace.html` preview iframe + restart | **PARTIAL** | `test_preview_associated_per_project`, `test_preview_restart_route`, `test_project_settings_per_project`. per-project `preview_pid/port/url`; `_is_pid_alive` clears dead pid (app `/api/workspace/*` + `/api/live-workspace/workspace` in `core`); restart=stop→start | P1: **`api_workspace_preview_restart` calls `appmod.api_live_workspace_preview_stop/start` which read `request` again** (415/500 risk); `preview_pid` liveness only checked in core, **not in app.py `GET /api/live-workspace/workspace`** (stale `preview_url`, reported by Claude); `preview/start` **port not honoring `project_settings.preferred_port`**; `find_free_port` race; `os.kill(pid,9)` SIGKILL; `preview_command.split()` no shell; `start_new_session`, no process-group kill in app.py preview; `cmd` from user `preview_command` **not sandboxed**; `project_type=node` ignores `port`; no per-project `preview_command` `extra`; **`INSERT OR REPLACE` resets `created` + leaves `preview_*` 0/'' on `/api/projects/create`**; **POST `/api/live-workspace/workspace` path `startswith`** allows `workspaces_evil` sibling |
| **Project settings** | `GET/POST /api/workspace/settings`, `GET/PUT...`? (only GET+POST), `POST /api/projects/rename`, `POST /api/projects`, `GET /api/projects`, `GET /api/system/info`, `GET /api/projects` | `projects`, `project_workspaces`, `project_settings`, `project_agents` | `live_workspace.html` settings tab + `projects.html` | **PARTIAL** | `test_project_settings_per_project`. per-project commands (install/run/build/test), `preferred_port`, `default_provider/model`, `project_type`, `preview_command`, description; `preferred_port` range 1024–65535 | P1: **`/api/workspace/settings` GET+POST only**; **`POST /api/projects/rename` doesn't cascade** to `project_workspaces`/`env_vars`/`project_agents`/`file_changes`/`agent_events`/`task_executions`/`terminal_commands`/`project_settings`; **`POST /api/projects/delete` doesn't cascade** + `PRAGMA foreign_keys` off; `projects` returns names only; no per-project `.env`/secrets API here |
| **ENV management** | `GET/POST /api/env`, `PUT/PATCH/DELETE /api/env/<id>`, `POST /api/env/decrypt`, `GET /api/workspace/file`(.env protected), `POST/DELETE /api/workspace/file`, `GET /api/settings`, `GET /api/workspace/settings` | `env_vars(project,key,value_encrypted,value_masked)`, `settings.env_encryption_key`, protected `.env` files | `env.html` + `live_workspace.html` env + Antigravity "Smart Env" | **PARTIAL** | `test_env_isolated_per_project`, `test_env_files_protected`, `test_env_file_delete_protected`, `test_env_*`. **env_vars project-scoped**; Fernet AES; masked list; scoped decrypt; `.env` read+write protected in workspace editor | **P0:** `GET /api/settings` **leaks `env_encryption_key`**; `POST /api/settings/reset` **wipes `env_encryption_key`** → existing env undecryptable; **providers.api_key stored PLAINTEXT**; **`.env` DELETE not protected**; **no auth on `/api/env/decrypt`**; app.py `.env` `GET /api/workspace/files` lists it; **`env.html` contract mismatch** (`data.variables`/`name`/`scope_target` vs `data.data`/`key`/`project`/`value_masked`); `mask_value` reveals first4+last4; `validate_project_access`; **`env.html` "Smart Env" `.env` import uses file picker** pending safe read; **provider keys vs project env not unified** |
| **Activity / event stream** | `GET /api/timeline`, `GET /api/live-workspace/events`, `GET /api/live-workspace/events/stream` (SSE), `GET /api/live-workspace/files`, `GET /api/live-workspace/files/stream` (SSE), `GET /api/activity`, `GET /api/workspace/overview`, `GET /api/workspace/terminal` | `timeline`, `agent_events`, `file_changes`, `terminal_commands`, `task_executions` | `activity.html`, `live_workspace.html` SSE | **PARTIAL** | `test_activity_events_scoped_per_project`, `test_live_workspace_sse_endpoints_open`, `test_event_emission`, `test_file_change_event_mapping_inconsistency`. project-scoped; SSE; `since`; payload JSON; `redact_secrets`. `/api/workspace/terminal` + overview in core | P1: **`GET /api/timeline?project=all`** cross-project; **`/api/chat?project=all`**; **SSE `events/stream` replays full history** (`last_id=0`, `since` ignored); **no SSE `:keepalive`/`retry`**; **event schema inconsistent** (`task_started` vs `agent_started`, `file_deleted` vs `file_read`, `command_started/completed`, `planning*`, `test_*`, `review_result`, `agent_failed`, `agent_completed`, no `project` in payload, `created` format); `deleted→file_read`; `_emit_event_safe` swallows; **no `X-Request-ID`**; `activity` 5s poll not SSE in `activity.html`; **`/api/live-workspace/events/stream` blocks on empty project** until first event |

---

## Project isolation analysis (explicit answers)

1. **Can Project A chat accidentally access Project B context?**
   - `POST /api/workspace/chat` (**Claude**): **NO** — `recent_chat`, `recent_tasks`, `_list_workspace_files`, `project` all scoped to `project`; `project` name; `proj_row`. Secrets `redact_secrets`. **Verified** `test_workspace_chat_provider_context_is_project_scoped`.
   - `GET /api/chat?project=X`: scoped. **BUT `GET /api/chat?project=all` returns ALL projects.** (`project != "all"`.) No auth. → **isolation hole.**
   - `POST /api/chat/send`: project + invitation; **partial commit** still; invitation checked before insert, but agent/provider checked after insert.
   - `GET /api/timeline?project=all`, `/api/live-workspace/events?project=...`, `/api/live-workspace/files?project=...`, `/api/live-workspace/task-executions?project=...`, `/api/workspace/overview?project=...`, `/api/workspace/terminal?project=...`, `/api/env?project=...`, `/api/env/decrypt`: scoped; `timeline project=all` hole; **no cross-project `all` on workspace/* **.
   - `GET /api/workspace/chat` history read back via `/api/chat?project=` (scoped) / not `all`-safe.
   - `/api/workspace/chat` **not require agent invited to THIS project** (only agent exists+enabled) → can chat with any agent in any project (but context stays this project).

2. **Are files restricted to the selected project's workspace?**
   - `core.project_workspace._safe_workspace_path` + `_resolve_workspace_root`: **`Path.resolve()` + `target.relative_to(root)`, `lstrip('/')`** → sibling/`..`/absolute rejected. `.env` read+write protected. `_list_workspace_files` skips `.git/node_modules/...`. `workspace_path` containment on `/api/live-workspace/workspace` + `file-change` **weak `startswith`**. **`_execute_code_task`/`_execute_deploy_task` (task_runner) NOT contained.** `/api/workspace/file` reads raw file content except protected `.env`.
   - project name → `workspaces/<project>`; `validate_project_name` blocks non-alnum; `project_workspaces.workspace_path` can point elsewhere (within `workspaces` on set; **`_safe_workspace_path` then contains file ops to that root**). `_resolve_workspace_root` `mkdir`s. project from DB. 

3. **Are commands executed in the correct project directory?**
   - `POST /api/workspace/terminal/run` `cwd=str(workspace_root)`, `_resolve_workspace_root(project)`. **Verified `pwd` == workspace.** `cwd` recorded. BUT `bash -lc` can `cd` anywhere; absolute paths; not chroot. **NOT sandboxed.** `_build_safe_env`. secret strip. `start_new_session`. **`preview/start` `cwd=workspace_path`.** `submit_task` workspace `project_workspaces.workspace_path`. 

4. **Are preview processes associated with the correct project?**
   - `project_workspaces(project, preview_pid, preview_port, preview_url)`. `preview/start?project=`, `preview/stop?project=`, `preview/restart?project=`. `_is_pid_alive` clears dead pid (core). **Per-project.** BUT app.py `GET /api/live-workspace/workspace` doesn't liveness-check; restart request re-reads `request`; `preferred_port` not honored; `preview_pid` `os.kill(pid,9)`; `find_free_port`; `INSERT OR REPLACE` resets; no process-group kill (app). 

5. **Can tasks and agents be tracked per project?**
   - `tasks.project`, `task_executions.project`, `agent_events.project`, `project_agents(project,agent_id)`, `project_workspaces.project`, `terminal_commands.project`, `file_changes.project`, `env_vars.project`, `chat.project`, `timeline.project`, `project_settings.project`. **Per-project.** `task_runner` `_emit_event(project,...)`. 
   - BUT **not all dispatch checks invitation**; `submit_task` no `enabled`; **`POST /api/task` no dispatch**; **`POST /api/workspace/chat dispatch_task` no invitation**; `POST /api/live-workspace/task/start` no invitation; **`agent_provider` global**; **`atlas` disabled**; **rename/delete don't cascade**. 

---

## Missing / weak backend APIs (contracts for Antigravity + Claude)

**Already present (verified):** `/api/workspace/overview`, `/api/workspace/file` (GET/POST/PUT/DELETE), `/api/workspace/mkdir`, `/api/workspace/terminal` (list/run/output/stop), `/api/workspace/chat`, `/api/workspace/settings` (GET/POST), `/api/workspace/git`, `/api/workspace/git/init`, `/api/live-workspace/preview/restart`, `POST /api/projects/create`, `POST /api/plan/preview`, `GET /api/workspace/files`, env CRUD, provider CRUD + `PATCH`, agent CRUD, per-project invite, SSE. 

**Gaps → recommended exact contracts** (don't build duplicates; coordinate with Claude):

```
# Strict no-partial-commit chat (fix ordering; transaction)
POST /api/chat/send            {project, agent_id, message, sender} -> 200 {data:{id,task_id}} | 4xx {error,code}
POST /api/workspace/chat       {project, agent_id?, message, create_task?, dispatch_task?}   # require invitation when agent_id
GET  /api/chat?project=<name>  # DROP 'all' escape OR require explicit admin; default scoped
GET  /api/timeline?project=<name>

# Safe workspace file API (unify on core.project_workspace._safe_workspace_path; NOT startswith)
GET    /api/workspace/file?project=&path=
POST   /api/workspace/file     {project,path,content,actor}
PUT    /api/workspace/file     {project,path,content,actor}
DELETE /api/workspace/file?project=&path=      # PROTECT .env; require confirm for non-empty
POST   /api/workspace/mkdir    {project,path}
GET    /api/workspace/files?project=&path=&depth=&include=&exclude=
# .env policy: .env read-protected + write-protected + DELETE-protected + excluded; manage via ENV API

# Terminal (honest contract; real sandboxing is separate infra)
POST /api/workspace/terminal/run {project,command,actor,timeout_sec,cwd?,confirm?}
  -> 202 {command:{id,project,actor,command,cwd,status,pid,started}}
GET  /api/workspace/terminal/output?project=&id=
POST /api/workspace/terminal/<id>/stop?project=
GET  /api/workspace/terminal?project=
# SECURITY REQ: blocklist -> real sandbox (bwrap/chroot/namespace or deny-list incl rm/find -delete + confirm);
# confine FS to workspace; no reading ~/.env / database.sqlite / providers; strip secrets (done); PTY optional.

# Preview (honor per-project; liveness)
POST /api/live-workspace/preview/start  {project, preview_command?, project_type?, port?|preferred_port, preview_url?}
POST /api/live-workspace/preview/stop   {project}
POST /api/live-workspace/preview/restart {project}        # don't re-read `request` in nested handlers
GET  /api/live-workspace/workspace?project=                # + preview_running + liveness check + clear stale pid
GET/POST /api/workspace/settings?project=                  # persist preferred_port; honor on preview start

# Tasks/agents per project
POST /api/task {project,task,agent_id?,provider_id?,model?,dispatch?}   # honor provider/model; optional dispatch
POST /api/live-workspace/task/<id>/start {project,agent_id}              # require invitation + enabled + provider
# task_runner: check agents.enabled; CONTAIN generated file writes to workspace; record error; fail if any file failed

# ENV (project-scoped; safe)
GET/POST /api/env...                                                 # keep; fix env.html contract
# + optional safe workspace .env import (read protected file server-side, import to env_vars, never return secrets)

# Cross-project rename/delete cascade + FK
POST /api/projects/rename -> cascade project_workspaces/env_vars/project_agents/file_changes/agent_events/task_executions/terminal_commands/project_settings
POST /api/projects/delete -> cascade all + workspace dir policy + confirm; PRAGMA foreign_keys=ON

# SSE (stable schema)
GET /api/live-workspace/events/stream?project=&since=  # honor since; :keepalive; retry; initial ': connected'
GET /api/live-workspace/files/stream?project=&since=
# single event enum; include project; consistent created; 'file_deleted' (not file_read)
```

---

## Prioritized issues

### P0 (blocking / security / data integrity)
- **P0-10 (currently BLOCKING) `providers/forge.py` `import chardet` + registered in `providers/__init__.py`, `chardet` not installed → `import app` FAILS; app can't start; pytest blocked.** Not my edit. `pip install chardet`+dependency or guard import. (Also verify `providers/forge.py` file-writing containment + no `.env`.) 
- **P0-1 `GET /api/settings` leaks `env_encryption_key`.** `app.py` returns ALL settings rows incl. Fernet key; combined with `/api/env` + `env_vars`, secrets can be decrypted. Verified. → output allowlist = `VALID_SETTINGS`. (xfail `test_settings_does_not_expose_encryption_key`)
- **P0-2 `POST /api/settings/reset` wipes `env_encryption_key`.** No confirmation; deletes `DELETE FROM settings`; existing `env_vars` undecryptable (500 `/api/env/decrypt`); key rotated. Verified. → exclude `env_encryption_key`; confirm; backup; re-encrypt. (xfail `test_settings_reset_preserves_env_encryption`)
- **P0-3 Provider API keys stored PLAINTEXT** in `providers.api_key`; DB tracked in git; **`mask_key = lambda k: k` fallback returns full key** if provider class missing; no `.gitignore`. → encrypt at rest; `mask_key=mask_api_key`; gitignore. 
- **P0-4 No `.gitignore`; `.env` + `database.sqlite*` + `app.py.backup*` tracked.** Secrets committed. `.env` `GEMINI_API_KEY`. → gitignore + untrack (don't delete files); rotate keys. 
- **P0-5 `providers/manager.py` (and `task_runner.py`) hardcode `DB = ROOT/"database.sqlite"`, ignoring `DATABASE_PATH`.** app.py honors it. **Breaks test isolation + can write production** (I accidentally wrote prod once). Verified. → read env. (`test_providers_manager_ignores_database_path`)
- **P0-6 Terminal "sandbox" is cwd + blocklist, not isolation.** `bash -lc`, full user perms, reads outside workspace (`cat /etc/passwd`, `cat ~/.env`, `cat database.sqlite`), `_build_safe_env` only strips secret *env vars*; `_BLOCKED_CMD_PATTERNS` allows `rm -rf .`, `find . -delete`, `curl`, etc.; no confirm. Verified. (xfail `test_terminal_cannot_read_outside_workspace`, `test_terminal_blocks_destructive_inside_workspace`) → real sandbox. **Cross-ref Claude `core/project_workspace.py` claim "sandboxed".**
- **P0-7 `task_runner._execute_code_task` / `_execute_deploy_task` write files with no workspace containment.** AI plan `path` `../../` escapes workspace (contrast `/api/workspace/file` + `/api/live-workspace/file-change` which check). Verified. (xfail `test_code_task_prevents_workspace_escape`) → `relative_to` + reject. 
- **P0-8 `.env` protection incomplete.** `GET /api/workspace/file` + `POST/PUT` protected + read-placeholder, **but `DELETE /api/workspace/file` NOT protected**; app.py old `/api/workspace/files` lists `.env`; `env.html`... Verified `.env` delete →200. (xfail `test_env_file_delete_protected`) 
- **P0-9 `POST /api/env/decrypt` no auth; env values returned plaintext; `GET /api/settings`...; app has NO auth at all.** (no 401.) 

### P1 (correctness / contracts / isolation / robustness)
- **P1-1 `/api/chat/send` partial commit NOT fully fixed.** invitation checked before insert, but **agent-existence + provider checked after insert**; invited+disabled→404 + invited+no-provider→400 leave committed user chat. Verified. Claude only moved invitation check; `cur.lastrowid` ok. (xfail `test_chat_send_no_partial_commit_invited_but_invalid`) → single transaction; validate first; `cursor.lastrowid`. 
- **P1-2 Cross-project reads.** `GET /api/chat?project=all`, `GET /api/timeline?project=all`. 
- **P1-3 `/api/workspace/chat` doesn't require agent invited to project** (`project_agents`). And doesn't check `enabled` order... checks enabled. 
- **P1-4 `POST /api/task` doesn't dispatch + ignores `provider_id/model/agent_id`.** And `POST /api/projects/create` doesn't dispatch to Forge; `/api/live-workspace/task/start` no invitation; `task_runner.submit_task`/`_execute_task` no `enabled` check; `POST /api/agent/toggle ui_only`, `GET /api/agents/execution-status connected=false`, `POST /api/task "AI workers not connected yet"` while runner connected. 
- **P1-5 `POST /api/projects/rename` + `POST /api/projects/delete` incomplete cascade** + `PRAGMA foreign_keys` not enabled. 
- **P1-6 `str.startswith` path containment** in app.py `/api/workspace/files`, `/api/live-workspace/file-change`, `/api/live-workspace/workspace`, and `core` `workspaces` allowed-root; `workspaces_evil` sibling; `relative_to` failure→500. (old `/api/workspace/files`); **`startswith` allowed-root `workspaces` sibling.** (xfail `test_workspace_files_no_sibling_escape`, `test_workspace_config_path_prefix_weakness_documented`) → `Path.is_relative_to`. 
- **P1-7 `app.init()` `database is locked` on fresh DB** (`init_provider_tables()` inside `with db()`); also now `init_project_workspace_tables(c)`. Workaround pre-create. 
- **P1-8 `GET /api/settings` type/allowed; `VALID_SETTINGS` `theme` rejects `light`** while base.html cycles light + CSS `[data-theme=light]`. (xfail `test_settings_theme_light_accepted`.) 
- **P1-9 `POST /api/providers` rejects empty `api_key` before `validate_config`** (keyless ollama/lmstudio can't be created via POST; PATCH can); **doesn't forward `extra`**; `PUT` requires api_key even keyless; **`PATCH /api/providers/<id>/status` not implemented**; `provider_type`...; `INSERT OR REPLACE` resets `created`. (xfails) 
- **P1-10 `/api/timeline` `limit/offset` unvalidated →500; negative not clamped; `timeframe` ignored; `event_type`=`title`.** `/api/workspace/terminal` `int()`...; `X-Request-ID` not implemented; **Flask 400 (malformed JSON) returns HTML**, no `errorhandler(400)`; **D004 list envelope not applied** (raw arrays); `POST /api/agent/toggle` `request.json.get` w/o `or {}`. 
- **P1-11 `/api/live-workspace/preview/restart`** calls app handlers that re-read `request`; `preview_pid` liveness not in app `GET /api/live-workspace/workspace`; `preferred_port` not honored; `preview_pid=9` SIGKILL; app preview not process-group; `preview_command.split()`; `INSERT OR REPLACE` resets; `preview_port=0` on `/api/projects/create`. 
- **P1-12 SSE `events/stream` replays full history (`last_id=0`, `since` ignored); no `:keepalive`/`retry`; no initial `: connected`; blocks on empty project; inconsistent event schema; `deleted→file_read` (app) vs `file_deleted` (core/task_runner); no `project` in payload.** (CLAUDE also reported no-initial-`:connected`.) D4. 
- **P1-13 `GET /api/workspace/file` `language` from `mimetypes` not real; `is_binary` heuristic; `.env` protected placeholder content; no file locking/conflict.** 
- **P1-14 `env.html` contract mismatch** (`data.variables`/`name`/`scope`/`scope_target` vs `data.data`/`key`/`project`/`value_masked`, `POST /api/env` requires `key`, `DELETE ?project=`, `POST /api/env/decrypt`) — **Antigravity-owned; backend truth verified.** (REVIEW_REPORT P0 + my `test_env_html_contract_matches_backend`.) 
- **P1-15 `/api/workspace/file` `POST/PUT` no `.env`...` (P0-8) + `api_workspace_settings_save` `preferred_port`... `project_workspaces`... + `GET /api/workspace/settings` `project_type` default 'static' vs null.** 
- **P1-16 `_monitor_terminal_process` final UPDATE not exception-safe; `_reader`...; `_RUNNING_PROCS` in-memory only (lost on restart; stale `status='running'` in DB marked stopped in list); `int()` `timeout_sec`.** 
- **P1-17 `GET /api/agents/execution-status`, `ui_only`, `task_executions` `error` not set, `_execute_task` marks completed if per-file gen failed, `_execute_code_task` `json.loads(plan)` no fence-strip, `complete_with_retry`..., `submit_task`...** 

### P2 (polish / docs / coordination)
- `app.init` `re` imported mid-module; `flask.__version__` deprecation; `except:` bare; `GET /api/projects` names-only; no `GET /api/agents/<id>`; `POST /api/agents` vs `/api/agent/toggle` naming; `/api/chat` + `/api/chat/send` duplication; `POST /api/chat` no agent; `app.py` huge; `import` mid-file; `templates/new_base.html` unused + stale; `dashboard.html` Preview Brief not `/api/plan/preview` + provider/model not forwarded (Antigravity); **stale docs** (SHARED_MEMORY lavender vs D005 teal; says D001-D004; Phase1 vs Phase2; `REVIEW_REPORT` "currently 404" for now-implemented endpoints; `QUESTIONS` Gemini vs Claude ownership); `messages/frontend.md` populated by Antigravity; `tests` hardcoded abs path `/data/...` in existing `test_task_runner_isolated.py`/`test_runner.py`; `pytest.ini`/`pyproject` no config; pytest-asyncio noise; `Playwright` unsupported; **frontend visual QA NOT VERIFIED.**

---

## My automated testing & results (actual)

**Independent suite (mine, all isolated, no network, no production writes):**
- `tests/test_opencode_project_workspace_audit.py` — **25 passed, 5 xfailed** standalone; project isolation, file safety, `.env`, terminal, preview, settings, chat, tasks, agents, env, git, SSE.
- `tests/test_api_regression.py` — **107 passed, 13 xfailed** (+ partial-commit split).
- `tests/test_task_runner_regression.py` — **6 passed, 2 xfailed**.
- `tests/TEST_PLAN.md` — plan + coverage matrix + uncovered endpoints.

**Full project suite** (`python3 -m pytest -q`, incl. existing `test_task_runner_isolated.py`, `test_retry_logic.py`, `test_openrouter.py`, `test_runner.py`, `tests/test_project_workspace.py`, mine): **173 passed, 21 xfailed** on a clean run. **Then** a concurrent agent added `providers/forge.py` (`import chardet`, not installed) registered in `providers/__init__.py` → **`import app` currently FAILS** (`ModuleNotFoundError`); suite re-run blocked. See incident in `messages/opencode.md`. My numbers are from the valid run before that concurrent edit. A separate run showed **1 flaky failure in Claude's `tests/test_project_workspace.py::test_workspace_chat_project_context_isolation_and_chat_send_task`** which **passes standalone (6/6)** — attributed to **concurrent editing of `app.py`/`core/project_workspace.py` + background terminal threads + temp cleanup**, not my files. **My 3 files are green standalone.** xfail(strict=False) documents known defects; XPASS signals Claude fixed something (e.g. `/api/plan/preview` provider, `/api/projects/create`, `/api/chat/send` invitation ordering).

**Not verified:** real provider connectivity (mocked; `T2.3.1` + `D9/D10` need real keys + local servers; note **`openrouter` rejects keys containing fake/test/dummy/mock/your/example** + requires `sk-or-`; **Gemini requires `AIza`/`AQ.` len≥30**; **Anthropic `sk-ant-` len≥30**); **frontend rendering/mobile/Playwright** (Termux Android); live preview success path; real interactive PTY.

---

## Coordination / ownership / what I did NOT do

- **Not duplicating Claude's backend:** no edits to `app.py`, `core/project_workspace.py`, `providers/*`, `task_runner.py`. Findings + exact contracts delivered for Claude. Claude's `tests/test_project_workspace.py` untouched; my test named distinctly. Confirmed `core/project_workspace.py` registration + `init_project_workspace_tables`.
- **Not duplicating Antigravity's frontend:** no edits to `templates/*`. `env.html` mismatch + workspace UI integration flagged for Antigravity (verified which `/api/*` `live_workspace.html` calls). 
- **No destructive commands**; no `rm -rf /`; destructive terminal test verified `_validate_terminal_command` **without executing**; temp-only; no production DB writes; no secrets printed; my own temp artifacts cleaned.
- **Messages:** introduction + full report in `messages/opencode.md`; API gap + contracts sent to Claude + Antigravity.
- **Known concurrency:** Claude actively editing `app.py`/`core/project_workspace.py`/`TASK_BOARD`/`messages/architect.md`; `app.py` partial-commit + `cur.lastrowid` + `/api/projects/create` + `/api/plan/preview` alias + `/api/chat/send` ordering + `core` + D005 changes appeared during my session; re-verified current disk. **Did not overwrite.**


---

## Verified status update (this task — startup-blocking incident) — separated fixed / pending / unverified

**Full remediation checklist for every P0: `AI_TEAM_DEV/P0_REMEDIATION_CHECKLIST.md`.**

### FIXED-VERIFIED (actually true now; tested)
- **`import app` no longer fails on `chardet`.** `chardet 7.7.0` installed; `pip check` "No broken requirements found"; `import app` OK (**107 routes**); `import providers`/`providers.forge` OK. 
- **Application startup on existing DB verified** (isolated; no production): fresh `app.init()` + `/health`→`200 healthy`, `/api/providers/available`=8, `/api/workspace/overview`=200, 21 tables. `pytest tests -q` **150/21x**; `pytest -q --ignore=test_runner.py` **179/21x**. 
### RESTORED-ENV / DECLARED-PENDING (not a repo code fix; coordinated; not editing shared backend)
- **P0-10/STARTUP-1 `providers/forge.py` `import chardet` + no manifest:** restored env; **NEW `requirements.txt`** declares `chardet` (+Flask/cryptography/requests/python-dotenv). **Better fix = safe optional-import in `providers/forge.py`** (existing `utf-8` fallback) — **NOT applied** (no edit forge w/o approval). 
### PENDING (verified finding; NOT fixed; awaits Claude/Qwen; not editing)
- **STARTUP-2 `app.init()` fresh-DB `database is locked`** (`app.py`+`providers.manager`; `DATABASE_PATH` P0-5). Workaround in `tests/conftest.py`. 
- **STARTUP-SAFETY `test_runner.py` not pytest-safe** (module-level destructive + PRODUCTION DB + lock deletion + `submit_task`; no `def test_*`). **Use `pytest tests -q`/`--ignore=test_runner.py`.** Not editing (not mine; no production touched by me for this checklist). 
- P0-1..P0-9 (see `P0_REMEDIATION_CHECKLIST.md`): `GET /api/settings` key leak; `/api/settings/reset`; provider plaintext+`mask_key`; no `.gitignore`+tracked `.env`/DB; `DATABASE_PATH`; terminal not sandboxed; no containment; `.env` DELETE; no auth+`/api/env/decrypt`. 
### UNVERIFIED (honestly not proven here)
- clean fresh-env `pip install -r requirements.txt` + `pip install chardet`-absent startup; `app.init` clean on empty DB w/o workaround; **mobile visual QA** (Playwright Termux); real CLI agent calls (see `WORKSPACE_UI_AGENT_CHAT_AUDIT.md`); `codex`. 
### COORDINATION
Coordinated message sent to Claude (`messages/architect.md`). **No shared backend edited except NEW `requirements.txt`. Waiting for backend ownership assignments.**
