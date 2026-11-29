# Frontend Status & Coordination (`messages/frontend.md`)

**Updated:** 2026-11-28  
**Owner:** Antigravity (Frontend Integration & Design System)  
**Scope:** `templates/*` only (no backend `.py`, DB, or OpenCode test files modified)

---

## 1. Page-by-Page Status

| Route | Template | Status | Integration & Verification Notes |
|---|---|---|---|
| `/` | `templates/dashboard.html` | **DONE** | Live stats (`/api/projects`, `/api/tasks`, `/api/agents`, `/api/providers`), `Preview Brief` wired to `POST /api/plan/preview` (renders `data` + `meta`, shows honest error + links on `400` e.g. if Atlas lacks a provider). Note: `POST /api/task` only accepts `{ project, task }` so selected provider/model on form is not forwarded at task-creation time. |
| `/projects` | `templates/projects.html` | **DONE** | Search, status chips, archived toggle, New/Rename/Delete accessible modals wired to `/api/projects*` + `/api/tasks`. |
| `/live-workspace` | `templates/live_workspace.html` | **DONE (Phase 1)** | Project selector (`?project=` & `/<project>`), SSE (`events/stream`, `files/stream`), disk directory explorer wired to `GET /api/workspace/files?project=...&path=...` with breadcrumb/Up/loading/error/empty states, agent file changes, uploads (`/api/upload`), execution list + cancel, preview start/stop. Disk file content read/save & PTY terminal remain Phase 2. |
| `/pipeline-init` | `templates/pipeline_init.html` | **DONE** | Project creation, agent invite (`/api/live-workspace/agents/invite`), task queue (`/api/task`), spec upload (`/api/upload`). |
| `/task-execution` | `templates/task_execution.html` | **DONE** | Fixed duplicate `id="dispatchAgentSelect"` by scoping desktop (`-desktop`) and mobile (`-mobile`) inspector select IDs; cancel running execution wired. |
| `/team-chat` | `templates/team_chat.html` | **DONE** | Project switcher, `@agent` chips, `/api/chat` + `/api/chat/send`, reloads messages on `400` partial-save so UI matches SQLite. |
| `/agent-config` | `templates/agent_config.html` | **DONE** | Create custom agent (`POST /api/agents`), update name/role/model/temp/max_tokens (`PATCH /api/agents/<id>`), delete custom agent with confirmation modal (`DELETE /api/agents/<id>`, system agents protected), toggle (`/api/agent/toggle`), provider assign/remove (`/api/agents/<id>/provider`). |
| `/activity` | `templates/activity.html` | **DONE** | KPI strip, filters, 5s polling (`/api/timeline`, `/api/tasks`, `/api/agents`), pause/resume, inspector drawer/modal, JSON export. |
| `/env` | `templates/env.html` | **DONE** | Rebuilt to match `/api/env` contract: parses `data.data`, project filter (`?project=`), masked `value_masked` display (never exposed or sent back as secret), `POST /api/env` `{ project, key, value }`, `PATCH /api/env/<id>` with optional `value` (leaves secret unchanged when blank), `DELETE /api/env/<id>?project=...`. |
| `/settings` | `templates/settings.html` | **DONE** | Provider edits use `PATCH /api/providers/<id>` with optional `api_key`; model suggestions for all 8 providers (`gemini`, `openrouter`, `anthropic`, `openai`, `deepseek`, `xai`, `ollama`, `lmstudio`); optional `extra.endpoint` field; theme options (`dark`, `default`, `high-contrast`, `auto`) aligned with backend `VALID_SETTINGS["theme"]`. |
| Shell | `templates/base.html` | **DONE** | Dark Graphite/Lavender design system, Tailwind config + compatibility aliases, responsive drawer, `⌘K` search, notifications, toast container. |

---

## 2. Backend Coordination Items for Claude (`app.py`)

1. **Local providers (`ollama`, `lmstudio`) initial `POST /api/providers`:** `providers/ollama.py` and `providers/lmstudio.py` allow empty `api_key` in `validate_config()`, and `settings.html` makes `api_key` optional in the UI for them, **but** `app.py:1375` (`POST /api/providers`) still rejects empty `api_key` with `400 VALIDATION_ERROR: "API key required"`. Also `POST /api/providers` does not pass `extra` to `ProviderConfig` (frontend works around this by following up with `PATCH /api/providers/<id>` when `endpoint` is provided).
2. **`VALID_SETTINGS["theme"]` (`app.py:964`):** Still allows `["default", "dark", "high-contrast", "auto"]` and rejects `"light"`, while `base.html` `toggleTheme()` cycles `dark -> light -> auto`. `settings.html` strictly matches the 4 backend-valid values.
3. **`POST /api/chat/send` (`app.py:2330-2353`):** Still inserts user message into SQLite before checking provider assignment / project invite; `team_chat.html` reloads messages on `400` to stay consistent.

---

## 3. QA / Testing Notes for OpenCode

- **Verified via Flask `test_client()` + `node --check`:**
  - All 12 page URLs return HTTP 200; 14/14 inline `<script>` blocks pass `node --check`; 0 missing CSS variables; 0 duplicate static HTML IDs.
  - Verified roundtrips against `app.py`: `/api/env` (POST/GET/PATCH key-only/DELETE), `/api/providers/<id>` PATCH without `api_key`, `/api/plan/preview` POST, `/api/workspace/files` GET (root + subdir), `/api/agents` POST/PATCH/DELETE.
- **Unverified in Termux:** Playwright fails on Android Termux (`Error: Unsupported platform: android`), so automated browser DOM/computed-style/viewport (`360–390px` & `1440px`) checks remain manual/external.

---

## 4. Live Server Verification Update (2026-11-28)

- **Server Started:** `python3 app.py` running on `http://127.0.0.1:8765` (`GET /health` -> `200`).
- **Live HTTP Results:** All 12 page routes + 11 internal links returned `200`; Projects CRUD, Env CRUD, Agent Config CRUD, `/api/plan/preview`, `/api/workspace/files`, `/api/timeline`, `/api/chat`, and `/api/live-workspace/events/stream` all passed live.
- **New Live Backend Bugs Found (Reported to Claude in `messages/architect.md` & `REVIEW_REPORT.md` Section 7):**
  1. `GET /api/settings` leaks `env_encryption_key` in JSON response (SECURITY).
  2. `POST /api/chat/send` with invited agent crashes with `500 AttributeError: 'sqlite3.Connection' object has no attribute 'lastrowid'` (`app.py:2359`).
  3. `GET /api/live-workspace/files/stream` hangs initial HTTP headers when `file_changes` is empty.
  4. `sqlite3.OperationalError: database is locked` occurred on `POST /api/projects/delete` during concurrent `task_runner` execution.
  5. `GET /api/live-workspace/workspace?project=General` returns stale `preview_url` (`127.0.0.1:8766` connection refused).
- **Visual / Browser Console:** `NOT VERIFIED` in Termux (`playwright` unsupported on Android; `jsdom` not installed).

---

## 5. Website Improvements Update (2026-11-28)

- **Smart Env File Manager (`templates/env.html`):** Added workspace `.env`/config scanner (`/api/workspace/files`, `/api/library`, `/api/live-workspace/files`), AI-assisted key discovery (`/api/providers/<id>/complete` with non-secret context only + heuristic fallback), `.env`/`.txt` parser + preview diff table + merge/replace modes + Replace confirmation + in-memory session rollback (`Revert Last Import`), and multi-select `.env` export (safe template or authorized `/api/env/decrypt`).
- **Live IST Clock, Date & `/health` Ping (`templates/base.html`, `templates/dashboard.html`):** Real-time `Asia/Kolkata` clock & date + 15s `/health` latency check (`Online`/`Degraded`/`Offline`) in both top bar and dashboard.
- **Teal + Slate Theme (`templates/base.html`, `projects.html`, `agent_config.html`):** Replaced all purple/violet/lavender tokens (`#8b5cf6`, `#7c3aed`, `#b8a4ff`, `--brand-purple`, `.badge-purple`) with `#14B8A6` Teal, `#0F172A` Slate base, and `#38BDF8` secondary accent (`DECISIONS.md` D005).
- **Backend Notes for Claude:**
  1. `app.py:2488` changed `@app.post("/api/plan/preview")` to `@app.post("/api/projects/create")` so `/api/plan/preview` now returns `404` for `dashboard.html`'s `Preview Brief`.
  2. Workspace disk `.env` reading (`GET /api/workspace/files/<path>`) is not yet implemented in `app.py` (Phase 2); `env.html` detects `.env` files in workspace listings and directs users to select the file locally for parsing/import.

---

## 6. Architecture & Ownership Note — Project-Centric Workspace (2026-11-28)

- **Scope:** Implementing full Project-Centric Workspace at `/live-workspace/<project>` (`templates/live_workspace.html`) backed by existing `/api/*` endpoints plus a new isolated Flask Blueprint `core/project_workspace.py` (minimal registration hook in `app.py`).
- **7 Integrated Project Tabs/Panels:** Overview, AI Team Chat (project-scoped + context-aware), Live Terminal (user + agent commands, stop/interrupt, isolated per project), File Explorer & Editor (real disk read/write/create/delete + live agent attribution), Live Preview (start/stop/restart/refresh + detected port/URL + resizable panels), Activity (live events + SSE), and Project Settings (general, `.env` manager + import/export/AI discovery, providers, agents, install/run/build/test commands, preview config, git info).
- **Testing Ownership:** Adding `tests/test_project_workspace.py` using OpenCode's `tests/conftest.py` fixture without modifying OpenCode's existing test files.


---

## 7. Project-Centric Workspace Implementation & Verification (2026-11-28)

- **Workspace Blueprint (`core/project_workspace.py`) + Targeted `app.py` Hooks:**
  - Created Flask Blueprint `project_workspace` registered in `app.py` (`project_settings` + `terminal_commands` SQLite tables initialized in `init()`).
  - Endpoints implemented: `/api/workspace/overview`, `/api/workspace/file` (`GET`/`POST`/`PUT`/`DELETE`), `/api/workspace/mkdir`, `/api/workspace/terminal`, `/api/workspace/terminal/run`, `/api/workspace/terminal/output`, `/api/workspace/terminal/<id>/stop`, `/api/workspace/chat`, `/api/workspace/settings` (`GET`/`POST`), `/api/live-workspace/preview/restart`, `/api/workspace/git`, `/api/workspace/git/init`.
  - Fixed `app.py` `/live-workspace/<project>` template context (`project=project`), SSE initial `: connected\n\n` chunk in `events/stream` + `files/stream`, `cur.lastrowid` in `/api/chat/send`, and live `preview_pid` OS check in `api_live_workspace_config()`.
- **Frontend UI (`templates/live_workspace.html`, `templates/dashboard.html`, `templates/projects.html`):**
  - Persistent Project Header (switcher, project status, invited agent count, current task, preview status, Split Dock toggle & drag resizer).
  - 7 Integrated Tabs: Overview, AI Team Chat, Live Terminal, File Explorer & Real Editor (with dirty tracking, `Ctrl/Cmd+S`, file/folder creation & delete, `.env` edit protection), Live Preview (start/stop/restart/refresh + detected port/URL), Activity (filterable live events + SSE), and Project Settings (general, commands, preview config, providers, agent invite/model assignment, project `.env` manager + import/export/AI detect, git status/init).
  - Added quick-open Project Workspaces strip on `dashboard.html` and automatic navigation to `/live-workspace/<name>` upon project creation in `projects.html`.
- **Verification Results:**
  - `node --check` on all inline `<script>` blocks across `templates/*.html`: `0` syntax errors.
  - Zero purple/violet tokens, zero duplicate static HTML IDs, zero undefined CSS `var(--...)`.
  - `python3 -m pytest tests -q` (OpenCode regression suite + new `tests/test_project_workspace.py`): **`144 passed, 21 xfailed, 1 warning in 43.36s`**.
  - Live HTTP verification against restarted server at `http://127.0.0.1:8765`: all 10 page routes returned `200`; `/api/workspace/overview`, file CRUD + cleanup, sandboxed terminal execution, settings/git endpoints, and SSE `: connected` stream verified live.
  - Browser DOM/visual layout check remains `NOT VERIFIED` in Termux (`playwright` unsupported on Android; `jsdom` not installed).


---

## 8. Plan: Mobile Workspace UI Redesign + Conversational CLI Agent Chat (2026-11-28)

- Redesigning `templates/live_workspace.html` for mobile-first usability (Android 360-390px + desktop Split Dock):
  - Compact single-row project header (switcher + concise status + preview dot + settings gear + refresh/menu).
  - Responsive 6-section bottom nav on mobile (`Overview`, `AI Chat`, `Terminal`, `Files`, `Preview`, `Activity`) eliminating horizontal tab clipping/overflow.
  - ChatGPT-style AI Chat connected to `core/cli_agents.py` (`/api/cli-agents/status`, `/api/workspace/cli-chat*`, SSE `/api/workspace/cli-chat/stream`), supporting agent selector with real status, multi-turn project-scoped conversations, live streaming, Stop, New Chat, Clear Confirmation, collapsible action summaries, and bottom composer (`Enter` send / `Shift+Enter` newline).
  - Kept Terminal completely distinct from AI Chat with input, Run, Stop, Clear Output, History, and mobile quick commands.


---

## 9. Completion Update: Mobile Workspace UI Redesign & Conversational CLI Chat (2026-11-28)

- **Completed:**
  - Redesigned [templates/live_workspace.html](file:///data/data/com.termux/files/home/AI-TEAM/templates/live_workspace.html) with compact mobile header, fixed 6-section bottom nav (`Overview`, `AI Chat`, `Terminal`, `Files`, `Preview`, `Activity`), header `⚙` Settings access, ChatGPT-style CLI Chat (`#cliAgentSelect`, live streaming bubbles, `Enter` send / `Shift+Enter` newline, `Stop`, `+ New`, confirmation-gated `Clear`, collapsible tool action summaries), separated Terminal (`Clear Output`, `Stop`, `History`), and collapsible Activity payload logs.
  - Built & wired [core/cli_agents.py](file:///data/data/com.termux/files/home/AI-TEAM/core/cli_agents.py) (registered in [app.py](file:///data/data/com.termux/files/home/AI-TEAM/app.py)) + [tests/test_cli_agent_chat.py](file:///data/data/com.termux/files/home/AI-TEAM/tests/test_cli_agent_chat.py).
- **Verified:**
  - `python3 -m pytest tests -q` -> **`150 passed, 21 xfailed, 1 warning in 41.06s`**.
  - Live restarted server (`http://127.0.0.1:8765`): `/live-workspace/General` (`200`), `/api/cli-agents/status?refresh=1` (`200`), and live end-to-end `claude` SSE conversation turn (`LIVE_CLAUDE_OK`) all passed.
- **Unverified Gap:** Live mobile browser touch/pixel rendering (`360–390px`) cannot run via Playwright on Android Termux.


---

## 10. Mobile UI Audit, Frontend Bugfixes & Real Interactive PTY Terminal Frontend (2026-11-29)

- **Frontend Fixes (`templates/base.html`, `live_workspace.html`, `settings.html`, `team_chat.html`, `task_execution.html`, `projects.html`):**
  - Removed separate terminal command input boxes (`#wsTerminalInput`, `#wsTerminalForm`, `#dockTerminalInput`, `#dockTerminalForm`) and implemented real interactive PTY terminal frontend (`@xterm/xterm@5.5.0` + `@xterm/addon-fit@0.10.0` + direct-typing fallback surface) in `#ptyTerminalMount` & `#dockPtyTerminalMount` supporting direct typing, Enter, visible blinking cursor, scrollback, resize (`ResizeObserver`), session persistence (`GET/POST /api/workspace/pty/sessions` + `sessionStorage`), SSE output streaming (`/api/workspace/pty/<id>/stream`), raw keystroke input (`/api/workspace/pty/<id>/input`), and `Ctrl+C` (`\x03`) via keyboard + mobile touch keybar.
  - Honest backend-unavailable state: when `GET /api/workspace/pty/sessions` returns HTTP `404`, displays `#ptyBackendNotice` without simulating shell output. Coordinated backend PTY API contract with Claude in `AI_TEAM_DEV/messages/architect.md` & `AI_TEAM_DEV/QUESTIONS.md` (`Q009`).
  - Fixed `live_workspace.html` startup waterfall (non-blocking `loadCliAgentsStatus`), `wsState.agentProviders` array-vs-map bug, scrambled Activity chronological sort, missing modal backdrop click-to-close handlers, mobile `.ws-chat-panel` soft-keyboard sizing, mobile editor auto-scroll, `#previewIframe` `max-w-full` overflow + `stopPreview()` src cleanup, quote-safe `data-*` click handlers, `#wsFileUploadInput` reset, and Env delete confirmation modal.
  - Fixed `base.html` + `settings.html` `fontScale`/`compactMode`/`animationsEnabled` application, mobile `#globalSearch` padding, `team_chat.html` `?project=` query param, and `task_execution.html` mobile modal body scroll lock.


---

## 11. Mobile Workspace UI Redesign (2026-11-29)

- **Scope (`templates/base.html`, `templates/live_workspace.html`):**
  - Replaced stacked mobile headers/bars with a single compact `52px` global header (`body.ws-ide-mode` + `#mobileSearchBtn` / `#mobileSearchModal`), injecting project selector + status into `topbar_context` and Settings gear into `topbar_actions`.
  - Consolidated chat controls into a single header row (`#cliAgentSwitcherBtn` + `#cliAgentStatusBadge` + `#cliSessionsBtn` + `#cliMoreMenuBtn`/`#cliMoreDropdown`) backed by `#cliAgentModal` and `#cliSessionsModal` for agent switching and New/Clear/Refresh/Export/session history.
  - Upgraded `.ws-chat-panel` to full-height edge-to-edge ChatGPT-style conversation layout with starter prompt buttons (`useStarterPrompt()`), multiline keyboard-aware composer (`initMobileKeyboardObserver()` setting `body.kb-open` and `--vvh`), and mobile bottom nav (`Overview`, `Chat`, `Terminal`, `Files`, `Preview`, `Activity`).
  - Frontend static/HTTP checks passed (`0` JS syntax errors, `0` duplicate IDs, `0` purple tokens, `HTTP 200` on `/live-workspace/General`); live mobile browser pixel/touch QA on Termux remains `NOT VERIFIED` (Playwright unsupported on Android).
