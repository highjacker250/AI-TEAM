# AI-TEAM — Master Platform Architecture Gap Report, Conflict Audit & Coordinated Roadmap

**Prepared by:** Antigravity (Product Architect, Engineering Research, System Design & Independent Quality Intelligence)  
**Date:** 2026-11-29  
**Workspace:** `/data/data/com.termux/files/home/AI-TEAM`  
**Methodology:** Direct source inspection, live host binary/resource probing, Flask `test_client()` verification, live HTTP check (`http://127.0.0.1:8765`), and full `pytest` run (`224` tests). Zero core code modified.

---

## 1. Verified Runtime, Host & Test Baseline

### 1.1 Host Environment (Termux / Android 16 aarch64)
| Capability | Observed Reality | Architectural Impact |
|---|---|---|
| OS / Runtime | `Android-16-aarch64-64bit-ELF aarch64`, Python `3.14.10`, Node `v26.13.1`, Git `2.56.1` | Standard Linux desktop binaries are mostly absent |
| Host RAM / Disk | `MemTotal: 7.6 GB` (`MemAvailable: ~1.89 GB`), Disk free `26.7 GB / 104.47 GB` | Lightweight processes only; avoid heavy concurrent Electron/Chromium containers natively |
| AI CLIs on PATH | `claude 2.1.332`, `agy`, `opencode` (`--version` timed out >3s), `gemini`, `codex`, `qwen`, `ollama` | Multi-CLI orchestration feasible if timeouts/availability guards are strict |
| GitHub CLI (`gh`) | `gh 2.106.0` installed, **NOT logged in** (`You are not logged into any GitHub hosts`) | GitHub repo inspection / PR flows cannot assume active `gh` auth yet |
| Browser Binaries | `chromium` **MISSING**, `google-chrome` **MISSING**, `playwright` binary present but fails natively (`Unsupported platform: android`) | **Native headless Browser Lab on Termux is BLOCKED** unless bridged to PRoot/Termux-X11 or remote CDP |
| Infra / Cloud CLIs | `tmux`, `cloudflared`, `gcloud`, `aws`, `az`, `firebase` all **MISSING** | Cloud/Infra Center & tunnel previews cannot run locally without installing/remote targets |

### 1.2 Live Server & `pytest` Verification Snapshot
- **Live Background Server (`PID 20492` -> `http://127.0.0.1:8765`):** Stale relative to current `app.py` on disk (`/health` `200`, `/api/system/info` `v2.4.0`, `/api/orchestrator/status` `200`, **but** `/skills`, `/repository-center`, `/api/skills`, `/api/repository-catalog` return `404` on the running port because PID 20492 predates latest `app.py` edits; `/agents` and `/api/tools` return `500`).
- **In-Process Current `app.py` (`test_client()`, `188` routes across `6` blueprints):**
  - `GET /repository-center` -> `200`
  - `GET /skills` -> `200`
  - `GET /api/repository-catalog` -> `200`
  - `GET /api/skills` -> `200`
  - `GET /agents` -> **CRASH (`TemplateSyntaxError: Encountered unknown tag 'endblock'`)**
  - `GET /api/tools` -> **CRASH (`sqlite3.OperationalError: 20 values for 19 columns`)**
  - `/tools`, `/api/mcp/*`, `/api/kb/*` -> **404 / Not Exposed**
- **`pytest -q` Baseline (`224` collected tests):**
  - `176 passed` (`.`)
  - `32 xfailed` (`x`)
  - `5 xpassed` (`X`)
  - **`11 failed` (`F`):**
    1. `tests/test_api_regression.py::test_live_workspace_sse_endpoints_open` — `NameError: name 'Response' is not defined` at `app.py:2134` (`Response` is imported later at `app.py:3576`).
    2–7. `tests/test_cli_agent_chat.py` (6 failures) — `AttributeError: 'Blueprint' object has no attribute ...` (`_build_cli_safe_env`, `_find_binary`, `_AdapterStreamParser`, `get_all_cli_agents_status`).
    8–9. `tests/test_ecosystem_integration.py` (2 failures) — `AttributeError: 'Blueprint' object has no attribute '_safe_workspace_path'` / `'get_all_cli_agents_status'`.
       - **Root Cause (#2–#9):** `core/__init__.py` lines `15–18` execute `from .project_workspace import project_workspace` and `from .cli_agents import cli_agents`, shadowing submodule names `core.project_workspace` and `core.cli_agents` with Flask `Blueprint` objects!
    10–11. `tests/test_opencode_project_workspace_audit.py::test_terminal_output_redacts_secrets` and `tests/test_project_workspace.py::test_workspace_terminal_sandbox_isolation_and_stop` — PTY terminal output leaks unredacted `api_key=...` and `sk-...` tokens.

---

## 2. 14-Pillar Master Vision Gap Matrix

| # | Vision Pillar | Status | What Actually Exists | Honest Gaps, Conflicts & Constraints |
|---|---|---|---|---|
| 1 | **Full Engineering Playground** (editor, explorer, split panels, search, preview, test runner, debugger, diffs) | **Partial + Duplicated UI** | `templates/live_workspace.html` (185KB), `core/project_workspace.py` (61KB) with workspace files CRUD, terminal, preview process, SSE events, CLI chat; parallel `templates/terminal-coder.html` (`/terminal-coder`) | Two competing Coder workspaces (`/live-workspace` vs `/terminal-coder`). No multi-tab code editor/split pane UX, no unified project-wide grep/search panel, no debugger integration, no dedicated Test Runner UI, weak file diff viewer (only CLI-chat git diff snapshot), mobile IDE clutter. |
| 2 | **AI Agent Team** (detection, capability, auth, messaging, handoffs, dependencies, file locks, real status) | **Partial + Conflicting Pairs** | `core/cli_agents.py` (57KB CLI adapters), `core/agent_lifecycle.py` (45KB status/liveness + in-memory orchestrator/board/messages), `/agent-config` + `/task-execution` vs `/agents` + `/task-board` | **Two parallel agent systems** (`agents` DB table + `tasks` vs `custom_agents` + in-memory `_task_board`). `agents.html` crashes (`TemplateSyntaxError`). `core/agent_lifecycle.py:_execute_task_with_agent` returns **simulated stub text**, NOT real CLI/LLM work. No dependency DAG scheduler, no per-file lock registry, no truthful auth/quota probing across all CLIs. |
| 3 | **Live War Room** (shared project chat, owner+agents, @mentions, threads, task channels, persistent history, delivery/retry, zero fake chat) | **Partial + Split** | `/team-chat` (`team_chat.html`, `/api/chat`, workspace chat) AND `/agent-messages` (`agent-messages.html`, `/api/agent-messages` + SSE `/api/agent-messages/stream`) | Split into 2 separate pages with different schemas! `core/agent_lifecycle.py` `_agent_messages` is **in-memory dict only** (lost on server restart), lacks delivery receipts/retries, lacks project task-scoped channels, `/team-chat` lacks structured handoff/mention state. |
| 4 | **Git Center** (GitHub connect, repos/branches/diffs/commits/pushes/PRs, local/GitHub/Gitea) | **Minimal Stub** | `GET /api/workspace/git`, `POST /api/workspace/git/init` in `core/project_workspace.py` | Only shows basic status + `git init`. **Missing:** diff viewer, stage/unstage, commit, branch create/switch/merge, remote management, push/pull, GitHub/Gitea OAuth/PAT integration (`gh` is unauthenticated), PR/issue workflows, secret pre-commit scanning. |
| 5 | **GitHub Engineering Discovery** (architecture ingestion, license check, safe pattern learning + Knowledge Base + Tool/Repo Catalog) | **Partial + Disconnected / Buggy** | `core/knowledge_base.py` (SQLite+FTS5 RAG), `core/repository_catalog.py` (honest unverified seed catalog), `core/project_recommender.py`, `core/tool_registry.py`, `templates/repository_center.html` | **Critical wiring/SQL bugs:** (a) `/api/tools` (`core/tool_registry.py`) crashes `20 values for 19 columns`; (b) `core/knowledge_base.py:189` inserts `4` values into `3`-col `knowledge_fts`; (c) Knowledge Base has **0 HTTP routes/UI**; (d) `repository_center.html` reads `repo.description`/`repo.type` which don't exist in `RepoEntry`, and fails to wire `/api/project-recommender`; (e) Not linked in `base.html` nav! |
| 6 | **Personal Skills Center** (custom skills/workflows, MCP tools, permission boundaries, agent bindings) | **Partial + Hidden + Incomplete** | `GET/POST /api/skills*` (`app.py:3471-3611`), `core/mcp_registry.py`, `templates/skills_center.html` (`/skills`) | Not linked in `base.html` nav; live server returns 404 until restart. `app.py:3439` accesses nonexistent `tool.verified`/`tool.installed` on `MCPTool` (silently ignored). Missing: MCP server start/stop/health UI & endpoints (`/api/mcp/*`), per-agent/per-project skill binding enforcement, real skill edit/enable/disable/delete endpoints. |
| 7 | **Website/App Inspector** (crawl structure, routes, tech stack, UI patterns, components, APIs, mobile/perf/accessibility checks + requirement delta) | **Missing** | Web search/scrape helpers exist only as provider tools (`providers/web_tools.py` for Tavily/SerpAPI/Geekflare), no inspector service or UI | Zero routes, zero workspace analyzer, zero URL crawler/DOM/CSS/JS/stack inspector, zero reference-vs-requirement comparison builder (`Blueprint Delta`). |
| 8 | **Browser Lab** (live rendering, screenshots, DOM inspection, console/network errors, responsive mobile/desktop viewports, real verification) | **Missing + Blocked Natively on Termux** | No routes, no templates | **Hard Platform Truth:** Host has NO `chromium`/`google-chrome`, and `playwright` throws `Unsupported platform: android`. Real rendering requires either **Tier 1 (HTTP/DOM/Link/Header static probe)** locally OR **Tier 2 (Remote CDP / Termux-X11 PRoot Chromium bridge)** — must never fabricate screenshots. |
| 9 | **CLI Discovery & Registry** (detect installed CLIs, versions, auth, capabilities, health, sandbox flags) | **Partial** | `core/cli_agents.py` (`GET /api/cli-agents/status`, `POST/GET/DELETE /api/workspace/cli-chat*`), `core/agent_lifecycle.py` (`/api/agents/liveness`) | `cli_agents` covers core CLIs (`claude`, `codex`, `gemini`, `qwen`, `agy`), while `opencode` timed out `--version` >3s and `ollama` / `gh` / node / python toolchains aren't unified in one truthful Registry with auth verification, capability matrix, sandbox-mode tracking, and runtime timeouts. Namespace collision in `core/__init__.py` currently breaks `core.cli_agents` tests! |
| 10 | **Models & Provider Hub** (keys encrypted, routing, fallback, token/cost telemetry, rate limits, alerts, model discovery) | **Strong (Core Complete)** | `providers/*` (`manager.py`, `provider_api.py`, `crypto.py`, `telemetry.py`, `openai_compat.py`, `cloudflare.py`, `cohere.py`, `web_tools.py`), `templates/api_center.html`, `templates/provider_detail.html`, `tests/test_api_control_center.py` | Best pillar so far (`enc:v1:` Fernet encryption, 16 providers, routing, alerts, quotas, usage telemetry). Remaining gaps: connect orchestrator/CLI runner budgets to telemetry alerts cleanly, resolve P0-1/P0-2 legacy `app.py` settings/env encryption issues noted by OpenCode QA. |
| 11 | **Cloud & Infrastructure Center** (VPS SSH, Docker/Compose, Coolify/Dokploy, Caddy/Nginx, tunnels, SSL/DNS, backup/rollback) | **Missing + CLIs Absent** | None (`cloudflared`, `gcloud`, `aws`, `az`, `firebase`, `tmux` absent on Termux) | Zero backend modules, zero UI. Realistic design on Termux Android: treat as **Remote SSH / Webhook / API Client** to external VPS / Coolify / Dokploy / GitHub Actions rather than pretending local Docker/systemd runs inside Android Termux. |
| 12 | **Terminal & Runtime** (real interactive PTY, session persistence, resize, Ctrl+C, process supervisor, preview port management) | **Partial + Broken Regressions** | `core/project_workspace.py` (`/api/workspace/pty/sessions`, `/api/workspace/terminal*`, `/api/live-workspace/preview/*`) + xterm/PTY UI in `live_workspace.html` | OpenCode QA + our `pytest` verified: (a) PTY redaction fails 2 tests (`api_key=`, `sk-`); (b) `_cleanup_pty_process` tuple unpacking mismatch & duplicate definition; (c) missing `terminal_commands` row/status alignment; (d) weak terminal sandboxing (`bash -lc`) & `task_runner` `atexit` lockfile cleanup hazard; (e) no unified Runtime Process Supervisor UI across preview servers, PTYs, and MCP servers. |
| 13 | **Professional Engineering** (requirements -> spec -> plan -> code -> tests -> debug -> review -> refactor -> security scan -> deploy readiness) | **Partial (Fragile)** | `task_runner.py`, `/api/plan/preview`, `/api/projects/create`, `tests/*` (`224` tests) | No automated pre-completion quality gate (`pytest` + secret scan + diff check) triggered automatically after agent runs; `app.py` lacks `.gitignore` and has uncontained execution risks (P0s in `QA_REPORT_OPENCODE.md`). |
| 14 | **Live Activity & Control Room** (real-time actions, streams, files modified, tasks, errors, audit trail) | **Partial** | `templates/activity.html`, `/api/timeline`, `/api/live-workspace/events`, `/api/live-workspace/task-executions` | `SSE /api/live-workspace/events/stream` currently crashes `500` (`Response` NameError at `app.py:2134`)! Activity logs pull from multiple endpoints without unified correlation IDs (`X-Request-ID`) or agent-turn cost/diff drilldown. |

---

## 3. Critical Conflicts, Duplications & Blockers Requiring Immediate Team Alignment

### 3.1 Duplicate Feature Sets (Stop Creating Parallel UIs)
Right now **two parallel UI/API stacks** exist side by side:
1. **Agents:** `/agent-config` (`agent_config.html`, `agents` table, linked in `base.html`) vs `/agents` (`agents.html` — broken `endblock` Jinja crash, `custom_agents` table).
2. **Task Execution / Board:** `/task-execution` (`task_execution.html`, linked in `base.html`, `tasks`/`task_executions` tables) vs `/task-board` (`task-board.html`, in-memory `_task_board` in `core/agent_lifecycle.py`).
3. **War Room / Agent Messages:** `/team-chat` (`team_chat.html`, linked in `base.html`, SQLite `chat_messages`) vs `/agent-messages` (`agent-messages.html`, in-memory `_agent_messages` + SSE `/api/agent-messages/stream`).
4. **Coder Workspace:** `/live-workspace` (`live_workspace.html`, Terminal Coder + PTY + Files + Preview + CLI chat) vs `/terminal-coder` (`terminal-coder.html`, stub orchestrator).
5. **Orphaned / Broken Templates & Artifacts:** `templates/tools.html` (no route -> 404; backend `/api/tools` 500), `templates/new_base.html` (legacy), root `app.py.backup*`, `design_1..7.html`, empty `ai_team.db` (`0` bytes).

### 3.2 Concrete Runtime & Security Bugs Observed
1. **Namespace Shadowing (`core/__init__.py:15–18`):** Importing `cli_agents` / `project_workspace` Blueprint objects inside `core/__init__.py` breaks `import core.cli_agents` & `import core.project_workspace` (`8` pytest failures).
2. **Import-Order Crash (`app.py:2134` vs `3576`):** `Response` used in `api_live_workspace_events_stream` before `from flask import Response` -> breaks SSE events stream (`1` pytest failure).
3. **Simulated Orchestrator (`core/agent_lifecycle.py:842–859`):** `_execute_task_with_agent` returns synthetic `"Code implementation for: ... Generated by ..."` strings — **violates project rule against fake execution**.
4. **SQL Schema Bugs (`core/tool_registry.py` + `core/knowledge_base.py:189`):** `/api/tools` raises `OperationalError: 20 values for 19 columns`; `KnowledgeBase.index_file()` inserts 4 placeholders into a 3-column FTS5 table.
5. **PTY & Secret Redaction Regressions (`core/project_workspace.py`):** 2 terminal tests fail redacting `api_key=` / `sk-`; duplicate `_cleanup_pty_process` tuple bug logged by OpenCode.
6. **Repository Hygiene & Security P0s (per `QA_REPORT_OPENCODE.md` + verified `ls -la`):** Missing `.gitignore` (risk of committing `.env`, `database.sqlite`, `.pid`/`.lock` files), `task_runner.acquire_runner_lock` `atexit` race, unauthenticated destructive endpoints (`/api/env`, terminal `bash -lc`), legacy `/api/settings` encryption edge cases.
7. **Frontend/Backend Contract Drift (`templates/repository_center.html` + `app.py:3439`):**
   - `repository_center.html` reads `repo.description` and `repo.type` (`RepoEntry` exposes `note`, `url`, `verification_status`, `android_compatible`, etc.) and doesn't render `/api/project-recommender`.
   - `app.py:3439` `get_skills_catalog()` accesses `tool.verified` / `tool.installed` on `MCPTool` which lacks those fields.

---

## 4. Target Modular Architecture & Deep Feature Designs

### 4.1 Clean Backend Module Graph (No Circular / Shadowed Blueprints)
- **Rule:** Never export Blueprint objects from `core/__init__.py` under the exact filename of their module (`core.cli_agents` must stay the module; register blueprints explicitly via `from core.cli_agents import cli_agents_bp` or inside `create_app()`).
- **Unified Persistence Layer (`core/db.py`):** Single SQLite helper honoring `DATABASE_PATH` env var dynamically (fixes `pm.DB`/`tr.DB`/`kb.DB` split-brain in tests!), WAL mode, `PRAGMA foreign_keys=ON`, schema migrations.
- **Core Domain Subsystems:**
  1. `core/orchestrator.py` + `core/task_runner` (single persistent task queue + dependency DAG + file-lock leases + real provider/CLI dispatch; deprecate in-memory `_task_board` and stub `_execute_task_with_agent`).
  2. `core/cli_agents.py` (CLI discovery, version, auth check, capability matrix, sandboxed PTY/subprocess CLI runner).
  3. `core/project_workspace.py` (workspace containment, files CRUD, unified PTY session manager, process supervisor, Git Center endpoints).
  4. `core/war_room.py` (persisted multi-agent + owner War Room in SQLite with `@mentions`, project/task channels, delivery states, SSE stream).
  5. `providers/*` (existing Control Center, crypto, telemetry, model routing, budgets).
  6. `core/knowledge_base.py` + `core/repository_catalog.py` + `core/project_recommender.py` + `core/mcp_registry.py` + `core/tool_registry.py` + `core/skills.py` (Unified Ecosystem Hub).
  7. `core/inspector.py` + `core/browser_lab.py` (Website/App Analyzer + Tiered Local/Remote Browser Bridge).
  8. `core/infra_center.py` (Remote SSH / Coolify / Dokploy / Webhook adapters — explicitly gated when remote targets unavailable).

### 4.2 Playground UX & Navigation Consolidation Plan
**Consolidate down to 8 crisp top-level destinations in `base.html` (mobile drawer + compact bottom bar <=5 primary items + "More" sheet):**
1. **`/` — Command Center (Overview):** Project brief intake, Stack Recommender (`/api/project-recommender`), Active Plan preview, Quick Telemetry & Health.
2. **`/live-workspace` — Engineering Playground (replaces `/terminal-coder`):** Resizable IDE panels: File Explorer + Multi-tab Code/Diff Viewer | Terminal Coder Prompt & Plan | Live PTY & Process Supervisor | Live Preview / Inspector Split.
3. **`/team-chat` — Live War Room (absorbs `/agent-messages`):** Project-scoped & `#general` / `#task-*` channels, `@claude` / `@opencode` / `@agy` / `@forge` mentions, real execution handoff cards, SQLite history + SSE stream.
4. **`/task-execution` — Task Board & DAG (absorbs `/task-board`):** Queued -> Assigned -> Running -> Review -> Completed -> Failed, file-ownership badges, dependency blockers, test gate status.
5. **`/agent-config` — Agent Fleet & CLI Registry (absorbs crashed `/agents`):** Built-in CLI readiness/auth + Custom Agent Builder + Live Logs + Tool/Skill permissions.
6. **`/inspector` — Website Inspector & Browser Lab (new):** Reference URL analyzer, requirement-delta blueprint builder, Tier 1 static DOM/Perf/A11y check, Tier 2 Remote CDP / PRoot Chromium bridge.
7. **`/ecosystem` (or tabbed `/skills`, `/repository-center`, `/tools`) — Ecosystem Hub:** Tabs for **Skills & Workflows**, **MCP & Tools**, **GitHub Discovery & Repo Catalog**, **Knowledge Base (RAG)**, **Git & Cloud Center**.
8. **`/api-center` + `/settings` + `/activity`:** Keep Control Center subtabs cleanly grouped under collapsible "API Hub" section + Activity Audit Room + Settings/Env.

### 4.3 Honest Termux-Ready Architecture for Vision #7 (Inspector) & #8 (Browser Lab)
Because Termux Android lacks `chromium` and native `playwright` (`Unsupported platform: android`), split Inspector + Browser Lab cleanly into **two truthful tiers**:
- **Tier 1 — Native Termux HTTP/Static Inspector (Works 100% offline/online without Chromium):**
  - Fetch target URL (explicit SSRF protection: block private/link-local unless user explicitly toggles local workspace preview `127.0.0.1:<preview_port>`).
  - Parse HTML/DOM tree (`html.parser` / BeautifulSoup if installed), extract `<meta>`, OpenGraph, semantic landmarks, heading hierarchy, forms/inputs, scripts/stylesheets, API endpoints referenced in JS bundles, detect framework fingerprints (Next.js, Vite, React, Vue, Tailwind, etc.), check broken internal links, response headers, CSP, asset weights, and basic WCAG static checks (missing `alt`, missing form labels, viewport `<meta>`).
  - Output structured **Reference Architecture Card + Custom Requirement Delta Form** so agents build what the user wants instead of blindly cloning.
- **Tier 2 — Real Browser Rendering Lab (Strict Capability-Gated Bridge):**
  - Check capability at runtime: `(a)` Remote Playwright/Chrome CDP WebSocket URL configured by user (e.g., laptop/VPS headless Chrome `--remote-debugging-port=9222`), OR `(b)` PRoot Ubuntu/Debian Chromium inside Termux if user installed it.
  - When available: real desktop (`1440x900`) & mobile (`390x844`) PNG screenshots, live `console.error`, `pageerror`, failed XHR/fetch network log, computed layout overflow detection (`scrollWidth > innerWidth`).
  - When unavailable on Termux: display explicit `BLOCKED / REMOTE CDP REQUIRED` state with setup instructions — **never mock screenshots or fake console logs**.

### 4.4 Architecture for War Room (#3), Git Center (#4) & Cloud Center (#11)
- **War Room:** Single SQLite `war_room_messages` + `agent_handoffs` tables (`thread_id`, `project`, `task_id`, `sender`, `recipients_json`, `msg_type`, `status`, `payload_json`, `created_at`). Every agent execution run posts real start/diff/test-pass/fail/blocker events only after backend step completes.
- **Git Center (`core/git_center.py`):** Wrap local `git` CLI (`status --porcelain`, `diff`, `branch`, `log -n 30`, `add`, `commit` with pre-commit secret-pattern scan via `redact_secrets` detector). Remote push/PR actions check `gh auth status` or encrypted Gitea/GitHub PAT in provider/credential vault before enabling UI buttons.
- **Cloud & Infra Center (`core/infra_center.py`):** Since `docker`, `gcloud`, `aws`, `az`, `cloudflared` are absent locally, design around **Remote Target Profiles** (SSH key alias/host test, Coolify/Dokploy REST API token integration, GitHub Actions dispatch, pre-deploy checklist generator: `.gitignore`, `.env.example`, health endpoint, port binding).

---

## 5. Coordinated Team Roadmap & Ownership Matrix

### Ownership Rules
- **Claude Code (Backend, Runtime & Core Lead):** `app.py`, `task_runner.py`, `core/*` (`core/__init__.py`, `db.py`, `project_workspace.py`, `cli_agents.py`, `agent_lifecycle.py`, `knowledge_base.py`, `mcp_registry.py`, `tool_registry.py`, `git_center.py`, `inspector.py`, `infra_center.py`), `providers/*` integration fixes.
- **OpenCode (Frontend Consolidation, UI & Regression QA Lead):** `templates/*`, `tests/*` (`pytest` suite expansion, mobile viewport/accessibility/no-broken-link checks, regression verification).
- **Antigravity (Product Architect, System Design, Research & Independent Quality Intelligence):** System specs, API/DB schema contracts, Inspector/Playground UX blueprints, cross-layer audit, independent live verification, Hinglish owner communication.

### Phased Execution Plan

| Phase | Goal | Claude (Backend) | OpenCode (Frontend + QA) | Antigravity (Architect + Research) |
|---|---|---|---|---|
| **Phase 0: Emergency Stabilization (Now — Priority P0)** | Zero `pytest` failures, zero 500s, clean repo hygiene, restart server cleanly | 1. Fix `core/__init__.py` blueprint shadowing.<br>2. Move `Response` import to top of `app.py`.<br>3. Fix PTY `redact_secrets` + `_cleanup_pty_process` + `terminal_commands` row.<br>4. Fix `tool_registry.py` 20/19 SQL bug & `knowledge_base.py` 4/3 FTS bug.<br>5. Add `.gitignore`, fix `task_runner` `atexit` lockfile & P0 security items (`AI_TEAM_DEV/QA_REPORT_OPENCODE.md`).<br>6. Cleanly restart live server after fixes. | 1. Fix `templates/agents.html` duplicate `endblock` (or deprecate `/agents` redirect cleanly).<br>2. Align `repository_center.html` fields (`note`/`url`/`verification_status`) + wire `/api/project-recommender`.<br>3. Re-run full `pytest` to confirm `224` baseline green (except intentional xfails). | Coordinate P0 contracts (`AI_TEAM_DEV/DECISIONS.md`), verify zero remaining duplicate-route collisions, audit fixed endpoints live. |
| **Phase 1: Unification & Core Plumbing** | One canonical system per domain (no duplicate pages or fake orchestrator) | 1. Deprecate/redirect `/agents`, `/task-board`, `/agent-messages`, `/terminal-coder` APIs into unified SQLite-backed Orchestrator, Task DAG & War Room.<br>2. Replace stub `_execute_task_with_agent` with real `cli_agents`/provider runner.<br>3. Expose `/api/kb/*` & `/api/mcp/*` & `/tools` route.<br>4. Enforce `DATABASE_PATH` across all modules. | 1. Consolidate navigation in `templates/base.html` (8 core hubs, add Ecosystem/Skills/Repo links).<br>2. Merge best parts of `task-board`/`agent-messages`/`terminal-coder` into canonical templates & remove dead templates.<br>3. Verify zero broken links & zero 404/500 pages on desktop + mobile. | Define `D005` Consolidation & DB Schema Contract (`war_room_messages`, `task_dependencies`, `file_locks`), design unified Ecosystem UI & Playground layout spec. |
| **Phase 2: Engineering Playground, Git Center & CLI Registry** | Real multi-agent coding workflow with diffs, git commits & test gates | 1. Build `core/git_center.py` (`status`, `diff`, `stage`, `commit` w/ secret scan, `branch`, `gh` auth status).<br>2. Add file-lock lease API + CLI auth/capability matrix (`opencode` timeout guard, `ollama`, `gh`).<br>3. Add automated post-task test runner & process supervisor endpoint. | 1. Upgrade `/live-workspace` with multi-tab editor/diff drawer, Git Center drawer, Test Runner pane & Process Supervisor.<br>2. Upgrade War Room UI with `@mentions`, channels & real handoff cards.<br>3. Add Playwright/HTTP integration tests for Git & War Room. | Research mobile-friendly code diff UX, define Git/PR safety rails & file-ownership protocol, independently audit completed coding flow E2E. |
| **Phase 3: Website Inspector, Browser Lab, Knowledge RAG & Cloud Bridge** | Complete Vision #5, #7, #8, #11 truthfully on Termux + Remote Bridge | 1. Build `core/inspector.py` (SSRF-safe Tier 1 HTML/DOM/Stack/Perf analyzer + Requirement Delta storage).<br>2. Build `core/browser_lab.py` (Remote CDP / PRoot Chromium capability check + screenshot/console/network relay).<br>3. Wire Knowledge Base RAG ingestion into Planner context.<br>4. Build `core/infra_center.py` (VPS SSH / Coolify / Dokploy API clients). | 1. Build `/inspector` (Inspector + Requirement Delta + Tiered Browser Lab UI).<br>2. Add Knowledge Base tab + MCP Server lifecycle panel + Infrastructure Center UI.<br>3. Verify honest `BLOCKED` UX when remote CDP/Docker/cloud absent. | Author Inspector/Browser Lab technical spec, validate target architecture deltas, run full independent audit across all 14 Vision Pillars. |
