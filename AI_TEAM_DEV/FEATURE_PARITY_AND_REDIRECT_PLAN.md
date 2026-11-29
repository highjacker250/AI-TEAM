# AI-TEAM — Feature Parity Checklist & Non-Applied Redirect Plan

> **Document Status:** Document-only planning deliverable (no routes redirected, no templates merged/archived/deleted).
> **Reference Policy:** Follows `AI_TEAM_DEV/CONSOLIDATION_PLAN.md` and owner conditions:
> 1. Redirects happen **only after** the backend moves off the old in-memory systems (`core/agent_lifecycle.py` `_agent_messages`, `_task_board`, stub orchestrator).
> 2. `templates/playground.html` and `templates/war_room.html` are removed **only after** a verified feature-parity check, and must be **archived**, not deleted.

---

## Part 1: Feature Parity Checklist (`playground.html` & `war_room.html`)

### 1A. `templates/playground.html` vs `templates/live_workspace.html`

Every UI control, data source, and action present in `templates/playground.html` is audited against `templates/live_workspace.html`:

| # | Control / Feature in `playground.html` | Element ID & Endpoint in `playground.html` | Exists in `live_workspace.html`? | Where / Parity Status & Gaps |
|---|---|---|---|---|
| 1 | Project selector dropdown | `#pg-project` (`GET /api/projects`) | **Yes (Full Parity + Better)** | Topbar `#projectSelect` + global `#globalProjectSelect`, loads `GET /api/projects`, syncs URL & `localStorage`. |
| 2 | Agent selector dropdown | `#pg-agent` (`GET /api/agents`) | **Yes (Split across Overview & Chat)** | Overview Coder panel `#coderAgentSelect` (`allAgents`) and AI Chat `#cliAgentSelect` / `#cliAgentSwitcherBtn`. **Minor Gap:** Overview `#coderAgentSelect` sends via Coder panel while Playground uses a single project+agent dispatcher cleanly; Playground's raw non-CLI agent list (`/api/agents`) in Coder panel must ensure `allAgents` populates reliably on load. |
| 3 | Manual reload button | `#pg-reload` (reloads projects + files + agents) | **Yes (Full Parity)** | Desktop header refresh button (`refreshAllWorkspace()`) + Files `#diskFileTree` Reload button (`fetchWorkspaceDiskFiles()`). |
| 4 | Workspace file listing | `#pg-files` (`GET /api/workspace/files?project=`) | **Yes (Full Parity + Exceeds)** | `#tabPanelFiles` -> `#diskFileTree` + folder navigation + multi-tab code editor, search across files, find/replace, save/create/upload/delete. |
| 5 | Engineering task prompt + status badge + execution output | `#pg-task`, `#pg-run`, `#pg-status`, `#pg-output` (`POST /api/workspace/chat`) | **Partial Parity (Endpoint Difference / Gap)** | `live_workspace.html` Overview `#coderPromptInput` + `#coderRunBtn` executes `POST /api/projects/<project>/execute` + SSE `/api/projects/<project>/execute/stream`, and AI Chat uses `POST /api/workspace/cli-chat/send`, whereas `playground.html` directly invokes `POST /api/workspace/chat` with single selected `agent_id`. **Gap:** Verify `live_workspace.html` supports quick single-shot agent task dispatch + execution cancellation seamlessly without requiring multi-step project blueprint creation. |
| 6 | Cancel active execution button | `#pg-cancel` (`POST /api/live-workspace/task/<execution_id>/cancel?project=`) | **GAP (Missing Direct Button in Coder Panel)** | `live_workspace.html` only stops **CLI runs** (`#cliChatStopBtn` -> `POST /api/workspace/cli-chat/run/<id>/stop`) and terminal commands (`#termStopBtn` -> `POST /api/workspace/terminal/<id>/stop`), and kills PTY sessions (`DELETE /api/workspace/pty/<id>`). There is **no exposed Cancel Execution button** wired to `POST /api/live-workspace/task/<execution_id>/cancel` inside `#coderAiWorkspaceCard` for task executions. **Action needed before archiving `playground.html`:** Add active `execution_id` tracking + Cancel button wired to `/api/live-workspace/task/<id>/cancel` inside `live_workspace.html` Coder/Overview card. |
| 7 | Runtime & PTY navigation / terminal host | Runtime & PTY card linking to `/live-workspace#terminal` / `/terminal-coder` | **Yes (Exceeds)** | Full `#tabPanelTerminal` interactive xterm.js PTY multi-session terminal, SSE output streaming, special keys, command audit log. |
| 8 | Failure / empty state honesty | Renders file load errors cleanly; no fake simulation | **Yes (Full Parity)** | Uses `AI_TEAM.renderStateBox()` and explicit PTY/backend notices. |

**`playground.html` Parity Verdict:** 6/7 real features present or exceeded in `live_workspace.html`; **1 clear functional gap** (`#pg-cancel` active task-execution cancellation + direct `/api/workspace/chat` single-task dispatch fallback if `/api/projects/<p>/execute` isn't initialized). Do **not** archive `playground.html` until that cancel control and parity verification pass.

---

### 1B. `templates/war_room.html` vs `templates/team_chat.html`

Every UI control, data source, and action present in `templates/war_room.html` is audited against `templates/team_chat.html`:

| # | Control / Feature in `war_room.html` | Element ID & Endpoint in `war_room.html` | Exists in `team_chat.html`? | Where / Parity Status & Gaps |
|---|---|---|---|---|
| 1 | Refresh all panels | `#wr-refresh` | **Yes (Full Parity)** | Header `Refresh` button (`refreshCollaborationAll(true)`). |
| 2 | Agents status list + click-to-target | `#wr-agents` (`GET /api/agents/status`, click sets `#wr-to`) | **Partial Parity (Different API / Gap)** | `team_chat.html` shows `#agentChips` (`GET /api/agents`) and `#crewContainer` (`GET /api/live-workspace/agents`), and clicking agent chips targets `#chatInput`. **Gap 1:** `team_chat.html` does **not** poll `GET /api/agents/status` (lifecycle `READY`/`BUSY`/`STOPPED` state from `core/agent_lifecycle.py`), so CLI runtime readiness per agent is less visible in the War Room roster. **Gap 2:** In-memory `/api/agent-messages` threads (with `from`/`to` direct routing) live on `/agent-messages` (`agent_messages.html`), NOT inside `team_chat.html`. |
| 3 | Agent message feed | `#wr-feed` (`GET /api/agent-messages`) | **GAP (Backend Split — In-Memory vs SQLite Chat)** | `team_chat.html` reads SQLite `GET /api/chat?project=` (`chat_messages`) + `GET /api/live-workspace/events`, whereas `war_room.html` reads in-memory `GET /api/agent-messages` (global, non-project-isolated). Until Claude merges agent-to-agent messages into a `project_id`-scoped persistent table/API, `team_chat.html` cannot drop `/agent-messages` or `war_room.html`. |
| 4 | Direct message / `@mention` composer (`to` + `content`) | `#wr-form`, `#wr-to`, `#wr-content` (`POST /api/agent-messages`) | **Partial Parity (Different Backend)** | `team_chat.html` has `#chatForm` with agent target chips + `#handoffModeCheckbox` + `#handoffFromSelect` (`POST /api/chat/send` or `POST /api/chat`), which handles `@mention` and agent handoffs, **except** it writes to SQLite `/api/chat*`, not `/api/agent-messages`. |
| 5 | Task Board summary list | `#wr-tasks` (`GET /api/task-board`) | **GAP (Missing In-Page Summary + Backend Split)** | `war_room.html` renders `#wr-tasks` (`GET /api/task-board` with status + assignee + title) right inside the War Room sidebar. `team_chat.html` shows `#wrAgentCodingSummary` (active `task-executions`) and Councils/PTY/Crew/Handoffs, **but does not show the project's Task Board summary list** inline, and in-memory `/api/task-board` is only on `task-board.html` / `war_room.html`. |
| 6 | Quick Orchestrator Plan generator inside War Room | `#wr-plan-req`, `#wr-plan-btn`, `#wr-plan-out` (`POST /api/orchestrator/plan`) | **GAP (Missing in `team_chat.html`)** | `team_chat.html` has **no** inline Orchestrator Plan trigger (`POST /api/orchestrator/plan`). That exists in `task-board.html` / `war_room.html` (though note backend R1 orchestrator is currently stubbed per `OWNER_REQUIREMENTS.md`). |
| 7 | Project isolation + Council + PTY tail | Absent in `war_room.html` | **Yes (Only in `team_chat.html`)** | `team_chat.html` adds `#chatProjectSelect`, `#collabCouncilsPanel` (honest `backend pending` for `/api/projects/<id>/councils`), `#collabTerminalPanel` (PTY + command audit tail). |

**`war_room.html` Parity Verdict:** **4 significant gaps** remain (`GET /api/agents/status` readiness display, inline project task summary panel, unified project-scoped agent-message bus replacing in-memory `/api/agent-messages`, and non-stub orchestrator plan trigger). Most depend on backend unification of in-memory `_agent_messages` & `_task_board` into durable `project_id`-scoped APIs first.

---

## Part 2: Prepared Redirect Plan (DO NOT APPLY YET)

No Flask redirects, route changes, or template deletions/moves are applied now. Each redirect below is gated on explicit backend + QA prerequisites.

| Source Route / File | Target Route / Hub | Intended HTTP Mechanism (Future) | Backend & QA Prerequisites Required **Before** Applying Redirect | Post-Redirect Template Action (Future) |
|---|---|---|---|---|
| `/agents` (`templates/agents.html`) | `/agent-config` (`templates/agent_config.html`) | Flask `302` redirect (preserving query string) | 1. Verify `agent_config.html` supports full `/api/custom-agents` CRUD & `/api/agents/<key>/start\|stop\|liveness` controls (parity check complete).<br>2. Claude unifies `/api/custom-agents` + `/api/agents` or keeps compatibility routes alive.<br>3. OpenCode updates `tests/test_frontend_owner_verification.py` (currently asserts `resp.status_code == 200` directly on `/agents`). | Archive `templates/agents.html` to `AI_TEAM_DEV/archive/templates/` |
| `/agent-messages` (`templates/agent-messages.html`) | `/team-chat` (`templates/team_chat.html`) | Flask `302` redirect (`?project=` preserved if provided) | 1. **Critical Backend Blocker:** Claude removes in-memory `_agent_messages` store in `core/agent_lifecycle.py` and replaces it with SQLite `project_id`-scoped unified War Room / agent-to-agent thread API (per R5 & R7).<br>2. Wire unified feed into `team_chat.html`.<br>3. Update tests expecting `200` on `/agent-messages`. | Archive `templates/agent-messages.html` to `AI_TEAM_DEV/archive/templates/` |
| `/task-board` (`templates/task-board.html`) | `/task-execution` (`templates/task_execution.html`) | Flask `302` redirect (`?project=` preserved) | 1. **Critical Backend Blocker:** Claude replaces in-memory `_task_board` & stub orchestrator in `core/agent_lifecycle.py` with durable SQLite DAG queue + real `/api/orchestrator/plan` (per R1 & STATUS).<br>2. Confirm task-creation, status columns, dependencies, and plan dispatch parity in `task_execution.html`.<br>3. Update tests expecting `200` on `/task-board`. | Archive `templates/task-board.html` to `AI_TEAM_DEV/archive/templates/` |
| `/terminal-coder` (`templates/terminal-coder.html`) | `/live-workspace?tab=overview#coderAiWorkspaceCard` | Flask `302` redirect | 1. Add missing active execution cancel button (`POST /api/live-workspace/task/<id>/cancel`) in `live_workspace.html`.<br>2. Confirm `live_workspace.html` exposes full plan + dispatch + logs parity.<br>3. Update tests expecting `200` on `/terminal-coder`. | Archive `templates/terminal-coder.html` to `AI_TEAM_DEV/archive/templates/` |
| `templates/playground.html` *(unrouted)* | `/live-workspace` (`templates/live_workspace.html`) | N/A (not mounted in `app.py`) | 1. Close Gap #6 above (`#pg-cancel` task execution cancellation parity in `live_workspace.html`).<br>2. Owner + OpenCode sign off Feature Parity Checklist in Part 1A.<br>3. Remove `playground.html` entry from `MODULAR_UNROUTED_TEMPLATES` in `tests/test_frontend_owner_verification.py`. | Move (archive) to `AI_TEAM_DEV/archive/templates/playground.html` (**never delete**) |
| `templates/war_room.html` *(unrouted)* | `/team-chat` (`templates/team_chat.html`) | N/A (not mounted in `app.py`) | 1. Backend migrates `/api/agent-messages` & `/api/task-board` off in-memory state + ships real R1 orchestrator.<br>2. Close Part 1B gaps in `team_chat.html` (`GET /api/agents/status`, inline task summary, plan trigger).<br>3. Owner + OpenCode sign off Feature Parity Checklist in Part 1B + update `MODULAR_UNROUTED_TEMPLATES`. | Move (archive) to `AI_TEAM_DEV/archive/templates/war_room.html` (**never delete**) |
| `templates/tools.html` *(unrouted)* | `/skills` (`templates/skills_center.html`) or mounted `/tools` | Keep route or redirect to `/skills?tab=tools` | 1. Fix `core/tool_registry.py` SQL column-count bug (`20 values for 19 columns` on `/api/tools`).<br>2. Owner decides whether Tools Registry becomes a tab in Hub #8 (`/skills`) or stays standalone `/tools`. | Archive only if merged into `/skills` |
| `templates/new_base.html` *(unrouted)* | Superseded by `templates/base.html` | N/A (not mounted) | Owner sign-off confirming zero remaining templates extend `new_base.html`. | Move (archive) to `AI_TEAM_DEV/archive/templates/new_base.html` |

---

## Verification Notes (Pre-Redirect Guard)
Per `tests/test_frontend_owner_verification.py`, `/agents`, `/terminal-coder`, `/task-board`, and `/agent-messages` are currently asserted to return HTTP `200`, and `playground.html` / `war_room.html` / `tools.html` are asserted to render via `render_template(...)`. Any future redirect PR must coordinate with OpenCode so QA test expectations and archival happen in the same synchronized batch.
