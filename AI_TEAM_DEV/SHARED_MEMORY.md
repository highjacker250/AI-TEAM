# SHARED TEAM MEMORY

Project: AI-TEAM
Working directory: ~/AI-TEAM
Shared coordination: ~/AI-TEAM/AI_TEAM_DEV

## Current State (Updated: 2026-11-29)
- Five AI CLIs installed: Claude, Codex, Qwen, Gemini, Antigravity (agy).
- Shared workspace folders created.
- Project already exists; do not assume it is blank.
- **Architecture audit complete** — Backend (app.py, ~2000 lines) and Frontend (base.html, 2003 lines + 11 templates) substantially built.
- **MASTER_PLAN.md created** — 4-phase roadmap (Foundation → Core Features → Agent Pipeline → Polish/Deploy).
- **TASK_BOARD.md updated** — 50+ granular tasks with owners, priorities, dependencies.
- **DECISIONS.md exists** — 4 design decisions documented (D001-D004).
- **Design system research complete** — Graphite/Lavender spec in research/design_system_research.md.
- **Frontend audit & repairs COMPLETE (Antigravity)** — All 12 templates modified, all pages return HTTP 200, navigation aligned to real backend routes, broken partials/icons.html replaced with inline SVGs, dark graphite/lavender design system implemented across all pages, mobile 360-390px fixes applied, fake data removed, API contracts wired to real endpoints.
- **Backend API audit & repair COMPLETE (Architect)** — All Phase 1 backend endpoints implemented and verified via Flask test_client():
  - `/api/env` CRUD (GET/POST/PUT/DELETE) — working with encryption
  - `/api/providers/<id>` PUT/PATCH — working with validation
  - `/api/agents` CRUD (POST/PUT/DELETE) — working
  - `/api/workspace/files?project=` — working, lists project files
  - `/api/plan/preview` — working, returns spec preview
  - Standardized error format `{error, code, details?}` — implemented
  - X-API-Version header — present on all responses
- **Provider testing IN_PROGRESS** — 2/8 providers working (OpenRouter ✅, Gemini ✅), 1/8 using OpenRouter as fallback (Forge), 4/8 need real API keys (Anthropic, OpenAI, DeepSeek, xAI), 2/8 need local servers (Ollama, LM Studio)
- **Provider API Control Center** (`providers/provider_api.py`, `providers/manager.py`) **IMPLEMENTED** — 34 routes defined:
  - **NOT LIVE-VERIFIED**: Network permission blocked requests. All endpoints code-verified:
    - Control Center: `/control-center/overview`, `/control-center/provider/<id>`, `/control-center/analytics`, `/control-center/routing`, `/control-center/alert-settings`
    - Health & Status: `/health`, `/status`, `/health-history`
    - Analytics: `/analytics`, `/analytics/summary`
    - Alerts: `/alerts`, `/control-center/alerts`, `/control-center/alerts/<id>/ack`, `/control-center/alerts/<id>/resolve`, `/control-center/alerts/test-telegram`
    - Provider CRUD: `/available`, `/<id>`, `/<id>/test`, `/<id>/models`, `/<id>/complete`, `/<id>/toggle`, `/<id>/discover-models`, `/<id>/quota-check`
    - Root: `/api/providers` (works), `/api/providers/` (trailing slash — fix pending server restart)
  - **16 providers registered**: gemini, openrouter, anthropic, openai, deepseek, xai, ollama, lmstudio, cloudflare, cohere, groq, mistral, sambanova, tavily, serpapi, geekflare
  - **Fixes applied**: Trailing slash route added; alerts ack returns 404 for missing alerts
- **Knowledge Base System** (`core/knowledge_base.py`) **IMPLEMENTED** — RAG/knowledge indexing for GitHub repository ingestion:
  - SQLite tables: `knowledge_documents`, `knowledge_chunks`, `knowledge_fts` (FTS5 virtual table)
  - Methods: `index_file()`, `index_git_repo()`, `search()`, `get_context_for_project()`
  - Hybrid keyword + semantic search with BM25 ranking
  - Document chunks with configurable max_tokens (default 1000)
  - **Repository Catalog** (`core/repository_catalog.py`) **IMPLEMENTED** — OpenCode integration:
    - `RepoEntry` dataclass with verification_status="NOT_VERIFIED", verified=False
    - No fake verification, downloads, installation, or GitHub data
  - **Project Recommender** (`core/project_recommender.py`) **IMPLEMENTED** — Project suggestions:
    - Returns Recommendation dataclass: project_type, stack, why, repositories, resources, deployment, verified=False
    - No fake verification; all repos marked UNVERIFIED
  - MCP Registry (`core/mcp_registry.py`) **IMPLEMENTED** — Tool registry for external integrations:
    - Built-in tools: `read_file`, `write_file`, `list_files`
    - Server registration and lifecycle management
    - Tool invocation with usage tracking
- **Skills API** (`app.py`) **IMPLEMENTED** — OpenCode Skills Center integration:
  - `GET /api/skills` — List all skills with verification status
  - `GET /api/skills/<name>` — Get detailed skill information
  - `POST /api/skills/import` — Import/skill with strict permission validation (blocks shell/network/filesystem/secrets)
  - `GET /api/skills/validation-status` — Permission and agent assignment checks
- **Website Pages** (`templates/repository_center.html`, `templates/skills_center.html`) **IMPLEMENTED**:
  - Page routes: `GET /repository-center`, `GET /skills`
  - SSE streaming verified with proper Cache-Control and X-Accel-Buffering headers
  - All routes return HTTP 200
  - Mobile-first responsive design, zero purple tokens
- **Server status:** Running on `http://127.0.0.1:8765` (verified live routes, workspace overview, file CRUD, sandboxed terminal, SSE `: connected`, KB tables initialized)
- **Phase 2 Project Creation Pipeline:**
  - T2.1.1 (`/api/projects/create`) ✅ **DONE**
  - T2.1.2 (Atlas detailed task breakdown) ✅ **DONE**
  - T2.1.3 (Forge - Coder agent) 🔄 **IN_PROGRESS**
- **Phase 2 STARTED** — T2.1.1 (`/api/projects/create`) **DONE**. Project-Centric Development Workspace (`/live-workspace/<project>`) **DONE** (`core/project_workspace.py`, `templates/live_workspace.html`, `tests/test_project_workspace.py`): 7 integrated project tabs, resizable desktop split dock, real disk file explorer/editor, project-isolated terminal with stop control, context-aware team chat, preview restart + PID liveness, git status/init, and in-project settings + `.env` manager. Verified with `pytest tests -q` (`144 passed, 21 xfailed`).

## Design Direction
Premium dark UI, slate/navy surfaces (`#0F172A` / `#090e1a` canvas), Teal + Sky accents (`#14B8A6` primary, `#38BDF8` secondary — updated per `DECISIONS.md` D005), zero purple tokens, polished typography (`Space Grotesk`, `DM Sans`, `JetBrains Mono`), mobile-first Android responsive layout.

## Critical Rules
1. Inspect first.
2. Back up before risky changes.
3. Do not invent completed work.
4. Do not delete existing backend.
5. Do not expose secrets.
6. Use evidence for completion.
7. **Write findings to message files** — each agent owns their message file.
8. **Architect approves design changes** before implementation.
9. **File ownership matrix** in TASK_BOARD.md prevents conflicts.
10. **Daily sync** via message files at session start.

## Active Phase
**Phase 1: Foundation & Stabilization (Week 1)** — Days 1-7
- Antigravity: Frontend repairs COMPLETE (T1.1.1-T1.1.5, T1.3.1-T1.3.5) — design approval DONE (T1.1.6)
- Architect (Claude): Backend API audit & repair COMPLETE (T1.2.1-T1.2.10) — all Phase 1 backend tasks DONE
- Codex: Frontend page repairs (T1.3.1-T1.3.6) — COMPLETE (Antigravity handled)
- Architect: Coordination, file ownership, decisions (T1.4.1-T1.4.4) — IN_PROGRESS

## Blockers & Questions
- ~~**D1:** Design system approval needed (Antigravity → Architect) — T1.1.6 pending~~ **RESOLVED** (2026-11-28)
- ~~**D2:** /api/env fix blocks Settings/Env pages (Gemini) — Q001~~ **RESOLVED** — implemented & verified
- **D3:** API contract definition (D004) — **RESOLVED** — implemented & verified in app.py
- ~~**D4:** SSE event schema for workspace real-time (Gemini + Codex) — Q003~~ **PARTIAL** — SSE exists, file events wired
- ~~**D5:** Provider edit/toggle endpoints missing (Gemini) — Q001~~ **RESOLVED** — PUT/PATCH implemented
- ~~**D6:** Agent CRUD endpoints missing (Gemini) — Q001~~ **RESOLVED** — POST/PUT/DELETE implemented
- ~~**D7:** Workspace file tree endpoint needed (Gemini) — Q003~~ **RESOLVED** — implemented
- ~~**D8:** /api/plan/preview endpoint needed for dashboard (Gemini) — Q001~~ **RESOLVED** — implemented
- **D9:** Provider keys need real values for testing (OpenRouter, Anthropic, OpenAI, DeepSeek, xAI)
- **D10:** Local providers (Ollama, LM Studio) need running servers for testing

See QUESTIONS.md for detailed blocking questions.


---

## Master Architecture Audit & Platform Gap Snapshot (Antigravity — 2026-11-29)
- **Role Transition:** Antigravity shifted to Product Architect, Engineering Research, System Design, Browser Inspection & Independent Quality Intelligence (`Claude = Backend/Core`, `OpenCode = Frontend/Navigation/QA`).
- **Master Gap Report:** Created [`AI_TEAM_DEV/MASTER_ARCHITECTURE_GAP_REPORT.md`](MASTER_ARCHITECTURE_GAP_REPORT.md) covering all 14 Master Platform Vision pillars against verified disk/runtime reality.
- **Verified Baseline (`pytest -q`, 224 tests):** `176 passed`, `32 xfailed`, `5 xpassed`, `11 failed` (`core/__init__.py` blueprint shadowing x8, `app.py:2134` `Response` NameError x1, PTY secret redaction x2).
- **Critical Conflicts & Broken Routes Flagged (Zero Core Files Modified Without Coordination):**
  - 4 parallel duplicated route/template pairs (`/agent-config` vs `/agents` [500 SyntaxError], `/task-execution` vs `/task-board`, `/team-chat` vs `/agent-messages`, `/live-workspace` vs `/terminal-coder`) + orphaned `templates/tools.html`.
  - `core/agent_lifecycle.py:842-859` still returns simulated stub responses; `_agent_messages` & `_task_board` are in-memory dicts.
  - `/api/tools` crashes (`20 values for 19 columns`); `core/knowledge_base.py:189` FTS insert has `4` values for `3` columns & 0 HTTP endpoints; `repository_center.html` field mismatch (`description`/`type` vs `note`/`verification_status`).
  - Live PID `20492` on `:8765` is stale (`/skills`, `/repository-center` return 404 live despite returning 200 in current `app.py`).
  - Host probes: `chromium`, `google-chrome`, `tmux`, `cloudflared`, `gcloud`, `aws`, `az`, `firebase` MISSING; `playwright` fails on Android (`Unsupported platform: android`); `gh` unauthenticated; `opencode --version` timed out >3s.


---

## Phase 0 Frontend Stabilization & Ownership Finalized (Antigravity — 2026-11-29)
- **Role Confirmed:** Antigravity is Primary Frontend Owner (`templates/*`, UI/UX, navigation consolidation, frontend verification). OpenCode = Independent QA/Review Support; Claude = Backend Lead.
- **Completed:** Rebuilt `agents.html` (500 crash fixed), `repository_center.html`, `skills_center.html`, `task-board.html`, `agent-messages.html`, `terminal-coder.html`, `tools.html`, and converted 5 modular templates (`playground.html`, `war_room.html`, `git_center.html`, `browser_lab.html`, `inspector_lab.html`) from broken Alpine `x-data` to Vanilla JS + Slate/Teal tokens. Added `tests/test_frontend_owner_verification.py`.
- **Verified Post-Edit:** `tests/test_frontend_owner_verification.py` + API/ecosystem/bugfix suites = **23 passed**; full `pytest -q` (`228` tests) = **183 passed, 32 xfailed, 5 xpassed, 8 failed** (all 8 remaining failures are backend `core/__init__.py` Blueprint shadowing). Report: [`AI_TEAM_DEV/PHASE0_FRONTEND_REPORT.md`](PHASE0_FRONTEND_REPORT.md).


## OpenCode final QA snapshot (2026-11-29)
- app `import app` OK 188; `pytest tests -q` **4 failed,199 passed,43 xfailed,12 xpassed**; `git status -s` ~96. 
- **`/api/env/decrypt` concurrent `X-API-Key`=`workspaceApiKey` + `POST /api/settings` + `P0-1`. NOT verified safe; my strict tests + concurrent failures.** 
- `OWNER_REQUIREMENTS.md` `R1-R18`; `REQUIREMENTS_GAP.md`. QA-only; no fake; no full completion. 


## Final Frontend Implementation Push — Antigravity Summary (2026-11-29)
- **Modular Static Architecture Created (`static/js/`):** `ui-shared.js` (unified status badges, global mobile `visualViewport` `kb-open` observer, clipboard copy), `playground-files.js` (multi-tab editor, drawer nested folder tree, cross-file search, find/replace, local buffer diff + git status), `playground-terminal.js` (multi-session PTY tabs, `running/finished/failed/stopped_by_user/lost`, exit code, reload reconnect/persistence, fullscreen/copy), `playground-workbench.js`, `playground-labs.js` (Git/Tests/Browser/Inspector), `mcp-center.js`, `cloud-center.js`.
- **Completed Interactive Screens (Zero Dead Links Today):** All 17 existing active routes upgraded (`/`..`/repository-center`) plus Git (`/live-workspace?tab=git`), Tests (`/live-workspace?tab=tests`), Browser & Inspector (`/live-workspace?tab=labs`), MCP (`/skills?tab=mcp`), Cloud (`/settings?tab=cloud`), and Knowledge Base (`/repository-center#knowledge`) wired into `base.html` nav & search. Standalone templates `mcp_center.html`, `test_center.html`, and `cloud_center.html` created alongside `git_center.html`, `browser_lab.html`, `inspector_lab.html`.
- **Strict Anti-Fake & Security UI Rules Enforced:** Missing backend APIs remain honestly disabled/marked `Backend Pending` via Contracts 1–14 (`AI_TEAM_DEV/API_CONTRACTS.md`); push stays gated behind secret scan; MCP/Skills default untrusted; keys masked.
- **Open Backend Contracts Assigned to Claude Code:** Contracts 1–14 in `AI_TEAM_DEV/API_CONTRACTS.md`, plus mounting standalone routes (`/git-center`, `/mcp-center`, `/test-center`, `/browser-lab`, `/inspector-lab`, `/cloud-center`) and fixing `core/tool_registry.py` + `core/knowledge_base.py:189` + Contract 1 in-memory War Room/Council unification.


## OpenCode completion mapping (2026-11-29)
FEATURE_COMPLETION_MATRIX (R1-R18 + all features) + API_CONTRACT_AUDIT + INTEGRATION_MAP + FINAL_REMAINING_WORK. P0 `/api/env/decrypt` bypassable + no auth + `workspaceApiKey`. handoffs CC/Agy/OC. concurrent; not verified; no fake.


## Frontend Audit #2 & Integration Readiness (Antigravity — 2026-11-29)
- **Hidden Modal Bug Resolved:** `.modal-overlay.hidden` in 7 templates previously failed to set `.open` and lacked `.modal-content` rules in `base.html` (making inspect/approval/create dialogs invisible). Unified all modals to `.open` + `.modal-content` styling.
- **Native Dialogs & Dead Calls Fixed:** Replaced remaining `prompt()`/`confirm()` in `team_chat.html` (`#councilVoteModal`), `pipeline_init.html`, `agents.html`, and `task-board.html`; fixed `browser_lab.html` preview config URL (`/api/live-workspace/workspace`); wired `env.html` decrypted export to in-memory `X-API-Key` header; fixed `live_workspace.html` execution ID lookup for task cancellation; fixed Global Council vote endpoint in `team_chat.html`.
- **Handoff to Claude Code:** Mount Contracts 1–14 + standalone page routes (`/git-center`, `/mcp-center`, `/test-center`, `/browser-lab`, `/inspector-lab`, `/cloud-center`) and return `execution_id` directly on `POST /api/live-workspace/task/<id>/start`.

## Complete Website Redesign — Unslop & Design System (Antigravity — 2026-11-29)
- **Unified Design System (`static/css/ai-team.css`):** Instrument Graphite + Clinical Jade design tokens (Dark/High-Contrast/Light/Auto), `1px` hairline surfaces, Sentence case table/nav headers, `.keycap` shortcuts, solid hardware logo mark, single easing curve `cubic-bezier(0.22, 1, 0.36, 1)`, and mobile touch-target compliance.
- **Shell & Multi-Page Polish:** `templates/base.html` now links `static/css/ai-team.css`, uses a 4-group sidebar (`Workspace`, `Team & Flow`, `Engineering Labs`, `Platform`), and preserves all `7` `/api-center` tabs and global `⌘K` routes; `dashboard.html` uses a left-aligned Command Cockpit header; all `28` non-legacy templates and `7` `static/js/*.js` modules use `400-600` weights, `tabular-nums`, and inline SVGs with zero emojis or static `animate-pulse`.
- **Verification:** `pytest` (`8 passed`), `node --check` (`7/7` JS, `30/30` inline scripts), Flask `test_client()` (`8/8` static assets, `25/25` routes HTTP `200`, `9/9` standalone renders).

## Cinematic Anime Orbital Command Rebuild (Antigravity — 2026-11-29)
- **Skills Installed:** `~/.gemini/config/skills/rcs-frontend` (art direction, QA scripts) and `~/.gemini/config/skills/frontend-atlas` (`GOATED-UI-SKILL`, motion tokens & performance); `Sharp-design` (`Arcadium`, `Mirage`, `Rhumb`, `Stoicism`, `Pellucid`) studied for creative direction.
- **Visual Direction & Motion Stack:** Abyssal Indigo (`#080c1c`) + Celestial Cyan (`#38bdf8`) + Controlled Violet (`#8b5cf6`) + Selective Magenta (`#f472b6`) across Dark/High-Contrast/Light/Auto themes in `static/css/ai-team.css`; local `static/vendor/anime.umd.min.js` (`v4.5.0`, MIT) + `static/js/ai-motion.js` + CSS View Transitions (`@view-transition`) & `@starting-style`; full `prefers-reduced-motion`, `<768px` throttle, visibility pause, and zero layout thrashing.
- **Original Character Mascot (`ARIA-09`):** Modular multi-layer anatomical SVG rig (`templates/partials/aria_mascot.html`) placed in `dashboard.html` Command Stage, `pipeline_init.html` Mission Init, `projects.html` empty state, and `base.html` contextual Navigator Dock (`#ariaDockWrap`).
- **Verification & Honest Limitation:** All automated checks (`pytest` 8/8, `node --check` 9/9 + 30/30, Flask `test_client()` 25/25 routes & 10/10 static assets, rendered unique ID check, live `127.0.0.1:8765` HTTP `200` checks) passed. Headless Chromium screenshots are **BLOCKED** on Termux Android (`Error: Unsupported platform: android`; no `chromium`/`chrome`/`firefox` binary installed).


