# API Regression Test Plan — AI-TEAM (OpenCode, Phase 3 / T3.4.1-style isolated task)

**Owner:** OpenCode (Independent Developer)
**Coordination:** addressed to Claude (Architect/backend) + Antigravity (frontend) via `AI_TEAM_DEV/messages/opencode.md`. Not overlapping active files; no backend/template edits.
**Qwen note:** QA (Qwen) is listed owner of `tests/`; this suite is a non-conflicting *new* isolated file set created on user instruction; Qwen can extend it. No existing test files are modified.

## Goal
Automated regression coverage for existing APIs across `app.py`, `providers/`, `core/library.py`, and `task_runner.py`, pinning current verified behavior and flagging known defects, without touching production data or making network calls.

## Safety / isolation
- Fresh **temporary SQLite DB per test**; `app.DB`, `providers.manager.DB`, `task_runner.DB` patched to it (`tests/conftest.py`).
- `DATABASE_PATH` set; **production `database.sqlite` never opened for writing** (conftest asserts).
- No real API keys; fake keys only; **provider network calls are monkeypatched** (`test_provider`, `get_available_models`, `complete_with_provider`, `provider.complete`).
- SSE infinite streams tested for `200` + `text/event-stream` without consuming body.
- Known defects are `pytest.mark.xfail(strict=False)` with `reason=`; nothing is silently skipped.

## How to run
```bash
python3 -m pytest tests -q
# full project suite (existing tests + new):
python3 -m pytest -q
```

## Coverage matrix

### Global API contract
| Area | Tests |
|------|-------|
| Page routes 200 (11) | `test_page_routes_render_200` |
| `X-API-Version: 1` on pages + errors | `test_page_routes_render_200`, `test_api_version_header_on_errors`, `test_unknown_api_route_json_404`, `test_method_not_allowed_json_405` |
| `/api/*` JSON 404 / 405 | `test_unknown_api_route_json_404`, `test_method_not_allowed_json_405` |
| non-API 404 stays HTML | `test_unknown_page_is_html_404` |
| standardized `{error, code, details?}` | `test_error_format_standardized` |
| malformed JSON → JSON 400 | `test_malformed_json_body_returns_json_400` **(xfail: HTML 400 today)** |
| `X-Request-ID` | `test_x_request_id_header` **(xfail: not implemented)** |
| `/health`, `/api/system/info`, `/api/system/vacuum` | `test_health`, `test_system_info`, `test_system_vacuum` |
| route inventory snapshot | `test_route_inventory_snapshot` |

### Agents (CRUD + toggle + provider assignment)
`GET/POST /api/agents`, `PUT/PATCH/DELETE /api/agents/<id>`, `POST /api/agent/toggle`, `POST /api/agents/update-model`, `GET/POST/DELETE /api/agents/<id>/provider`, `GET /api/agents/providers`, `GET /api/agents/execution-status`.
Validation: id format, lowercase, duplicate 409, temp 0–2, max_tokens 1–100000, PUT required fields, no-op 400, system-agent delete FORBIDDEN, 404s, `ui_only` pinned, `connected=false` pinned, disabled blocks dispatch. Empty-body toggle **(xfail)**.

### Projects
`GET/POST /api/projects`, rename, archive, restore, delete(+confirm), name validation, reserved names, duplicate 409, General protections, 404s. Orphan-cleanup on rename/delete **(xfail)**.

### Tasks + Chat
`POST /api/task`, `GET /api/tasks`, `POST /api/chat`, `GET /api/chat`, `POST /api/chat/send`. Validation, invalid project, agent disabled/unknown, provider required, invited required. **partial-commit (xfail)**. provider/model ignored on `/api/task` pinned.

### Timeline
`GET /api/timeline`, pagination, caps, project/type filters, validation. non-integer → 500 **(xfail)**; negative not clamped pinned. `POST /api/timeline/clear` confirm + backup.

### Settings
`GET/POST /api/settings`, `POST /api/settings/reset`, allowed values, bool coercion, range checks, unknown key 400. `light` theme **(xfail)**; `env_encryption_key` leak **(xfail CRITICAL)**; reset wipes encryption key **(xfail data-loss)**.

### Env vars (`/api/env`)
GET/POST/PUT/PATCH/DELETE + `/api/env/decrypt`. key format, required value, duplicate 409, project scope, masked-only output, decrypt roundtrip, 404s, no plaintext leak.

### Providers (`/api/providers*`)
available=8, create, get, list, PUT/PATCH preserve key, DELETE, `/test`, `/models`, `/complete` (mocked), unknown 404, placeholder key rejected, **no raw key in any response**. keyless local create **(xfail)**; `extra` not forwarded on create **(xfail)**; `PUT` keyless local **(xfail)**; `PATCH .../status` **(xfail)**.

### Plan preview (`/api/plan/preview`)
atlas-provider required, JSON parse, fallback plan on provider-failure + invalid-JSON, validation. requested `provider_id` ignored **(xfail)**.

### Live workspace (`/api/live-workspace/*`)
agents, invite (idempotent, 404/400), events, SSE events+files streams, file-changes list, file-change validation + workspace boundary, workspace config validation, workspace file listing + traversal rejection, task start/cancel/complete validation, runner status, preview stop/start validation. sibling-escape **(xfail)**; `startswith` containment weakness documented.

### Library (`/api/library`, `/api/upload`, `DELETE /api/library/<path>`)
list, upload (multipart), allowed-extension enforcement, path-safety. (DELETE covered by code; add case in Qwen suite.)

### Task runner (`task_runner.py`)
`complete_with_retry` transient/non-retryable, `submit_task` pending+provider checks, `_execute_code_task` file creation + file_changes, event emission, file-change event mapping. workspace-escape **(xfail SECURITY)**; `submit_task` doesn't check `enabled` **(xfail)**; `deleted`→`file_read`(app.py) vs `file_deleted`(task_runner) inconsistency pinned.

### Known infrastructure bugs (documented, not fixed here)
- `app.init()` **`database is locked` on a fresh DB** (`test_app_init_on_fresh_db_known_lock_bug`); conftest uses documented pre-create workaround.
- `providers.manager` **hardcodes DB, ignores `DATABASE_PATH`** (`test_providers_manager_ignores_database_path`).
- `PRAGMA foreign_keys` **not enabled** (`test_foreign_keys_disabled`).

## Endpoints NOT yet covered (uncovered) — handoff to Qwen/QA
- `DELETE /api/library/<path:filename>` (implemented in `core/library.py`; safe-delete logic read; needs a runtime case).
- `POST /api/live-workspace/preview/start` success path (spawns a real subprocess — needs sandbox; currently only error paths tested) + `preview/stop` success kill.
- `POST /api/live-workspace/task/<id>/start` full async execution to `completed` (needs mocked provider worker run; runner-level tested in `test_task_runner_regression.py`).
- `POST /api/live-workspace/task/<id>/cancel` on a running execution (stop_flag) — needs live worker.
- `POST /api/live-workspace/file-change` language detection + secret redaction (`redact_secrets`) — partially tested; redaction unit tests belong in Qwen suite.
- SSE **body** content (we assert stream opens; not individual event frames).
- `POST /api/projects` archived→unarchive branch; `POST /api/projects` marker task.
- `GET /api/timeline?timeframe=` (accepted, currently ignored).
- 413 `PAYLOAD_TOO_LARGE`, `UNAUTHORIZED`, `CONFIRMATION_REQUIRED` variants; 415 malformed type matrix.
- Frontend rendering/mobile/Playwright — **NOT VERIFIED** (Playwright unsupported on Android Termux; handed to Antigravity + manual QA, per REVIEW_REPORT §4).
- No auth on any endpoint (no 401 testing possible — **no auth system exists**).

## Findings (evidence-backed; NOT fixed here — Claude owns app.py / providers backend; Antigravity owns templates)
See `AI_TEAM_DEV/messages/opencode.md` for full list + evidence + suggested fixes + which agent owns each.

---

## Addendum (OpenCode) — Workspace UI + CLI agent chat audit

**Report:** `AI_TEAM_DEV/WORKSPACE_UI_AGENT_CHAT_AUDIT.md`. **No CLI agent adapter exists yet**, so no fake CLI tests; recommendation for Claude + Qwen:

### Recommended isolated `tests/test_cli_agents.py` (mocked subprocess; no network; no secrets; no production writes; NOT overwriting my files)
**Availability/version/auth:** binary found in PATH; `--version` parse; `claude auth status` JSON; `opencode auth list`; `agy`; **`codex` blocked honestly** (`@openai/codex-linux-arm64`); **no hardcoded online; no fake.** 
**Verified argv (regression-lock per version):**
- claude `-p`, `--output-format stream-json`, `--include-partial-messages`, `--permission-mode dontAsk`, `--permission-prompts none`, `--append-system-prompt`, `--add-dir`, `--model`, `--max-budget-usd`, `--continue`, `--resume`, `--fork-session`, `--no-session-persistence`; **NO `--dangerously-skip-permissions`**; `--bare` needs ANTHROPIC_API_KEY. 
- agy `--print`, `--print-timeout`, `--output-format`, `--input-format`, `--mode`, `--sandbox`, `--project`, `--add-dir`, `--model`, `--conversation`, `--continue`, `--resume`, `--log-file`, `--settings`; **NO `--prompt-interactive`/`acp` default**. 
- opencode `opencode run`, `--format json`, `--session`, `--continue`, `--fork`, `--model`, `--agent`, `--file`, `--title`, `--archived`, `--standalone`, `--server`; **`opencode run` not `-p`**. 
- codex `exec`, `exec resume`, `--json`, `--output-last-message`, `--sandbox`, `--skip-git-repo-check` **only after reinstall + verify**. 
**Safety:** `cwd=workspace`; `Path.resolve()+relative_to`; reject `..`/absolute/sibling; `.env` read+write+**delete** protect; `redact_secrets`; **scrubbed env allowlist** (not blanket-strip `GEMINI_API_KEY`; don't pass host secrets); no secrets in output/logs (`--log-file`+redact); `.env`...; no hidden CoT; cancel kills **process group**; timeout; `stop_flag`. 
**Sessions:** `session_id` capture (claude `system init`/`result`, agy, opencode `--session`, codex); project+agent scoped history; `new`/`clear {confirm}`; **`GET /api/chat?project=all` rejected.** 
**Streaming:** parse stream-json/NDJSON; map to `agent_started`,`assistant_delta`,`assistant_message`,`command_started`,`command_completed`,`file_created`,`file_modified`,`file_deleted`,`test_*`,`agent_completed`,`agent_failed`,`cancelled`; SSE relay; `:connected`; `since`; keepalive. 
**Errors:** not-installed/auth/failed-exit; friendly; `is_error`,`subtype`,`terminal_reason`,`exit_code`,`stderr` (redacted); `unrecognized_model`. 
**Isolation + activity:** project+agent scoped; invitation; `enabled`; `/api/workspace/chat` no `project=all`; no CoT; collapsible tool logs. 
**File→preview:** after run, `file_changes` + `file_*` + `_list_workspace_files`; refresh Files; preview. 
**`providers/forge.py`:** containment + redact + `.env` + import safety (`chardet`). 

### Recommended mobile QA (manual; can't verify Termux Playwright)
360/390/1440; compact header; bottom nav 6; tap 44; no horizontal overflow; chat fixed input; safe-area; reduced-motion; screen reader; theme D005; `node --check`. 

### Current verified
`pytest -q` **173 passed, 21 xfailed**; `claude -p` real structured output + `session_id` + honest `error_max_budget_usd`; `claude auth status` logged in; `opencode auth list`; `--version`/`--help`; **Codex broken; agy/opencode/codex real model calls not claimed.**
