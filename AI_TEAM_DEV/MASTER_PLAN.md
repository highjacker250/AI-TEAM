# AI-TEAM Master Development Plan
**Version:** 1.0  
**Created:** 2026-11-28  
**Author:** Architect (Claude)  
**Status:** Active — Phase 1 In Progress

---

## Vision
Build a production-ready, browser-based AI software development platform where users describe projects in natural language and a full AI agent team (Architect, Coder, Reviewer, Tester) plans, writes, reviews, tests, and deploys production code — all with a premium dark-themed, mobile-first IDE experience.

---

## Current State Assessment
- **Backend:** 85% complete — Flask app with provider management, SSE workspace, task runner, 8-agent system, project CRUD
- **Frontend Design System:** 90% complete — CSS variables, components, themes, responsive layout in base.html
- **Frontend Pages:** 40% complete — Dashboard done; Workspace, Settings, Activity, Projects need fixes
- **Integration:** 30% complete — API contracts undefined, SSE events partially wired, mobile UX broken
- **Testing:** 0% — No test suite, no CI/CD

---

## Phase 1: Foundation & Stabilization (Week 1 — Days 1-7)
**Goal:** All pages render correctly, mobile works, backend APIs stable, design system finalized

### 1.1 Design System Finalization (Antigravity → Codex)
- [x] **T1.1.1** Audit current design system in `base.html` — document all CSS variables, components, gaps
- [x] **T1.1.2** Create design token specification (colors, spacing, typography, shadows, radii, transitions)
- [x] **T1.1.3** Define component API contracts (props, states, accessibility requirements)
- [x] **T1.1.4** Specify mobile breakpoints, touch targets, drawer behavior, safe areas
- [x] **T1.1.5** Write `messages/designer.md` with recommendations for Architect approval
- [x] **T1.1.6** Architect reviews and approves design system in `DECISIONS.md` — **APPROVED 2026-11-28**

### 1.2 Backend API Audit & Repair (Architect — Gemini assignment cancelled)
- [x] **T1.2.1** Audit all `/api/*` endpoints — verify request/response schemas, error handling
- [x] **T1.2.2** Fix `/api/env` endpoint (marked broken in SHARED_MEMORY.md)
- [x] **T1.2.3** Add request validation for all mutating endpoints
- [x] **T1.2.4** Standardize error responses: `{ error: string, code: string, details?: object }`
- [x] **T1.2.5** Add API versioning header (`X-API-Version: 1`)
- [x] **T1.2.6** Write `messages/backend.md` with findings and fixed endpoints
- [x] **T1.2.7** Implement `/api/providers/<id>` PUT/PATCH for provider updates
- [x] **T1.2.8** Implement `/api/agents` CRUD endpoints (POST/PUT/DELETE)
- [ ] **T1.2.9** Implement `/api/workspace/files?project=` — list project files
- [ ] **T1.2.10** Implement `/api/plan/preview` for dashboard plan preview

### 1.3 Frontend Page Repairs (Antigravity completed)
- [x] **T1.3.1** Fix `settings.html` — provider management UI, theme toggle, env editor, danger zone
- [x] **T1.3.2** Fix `activity.html` — SSE feed rendering, real-time updates, filtering, pagination
- [x] **T1.3.3** Fix `projects.html` — list/grid view, archive/restore/delete modals, empty states
- [x] **T1.3.4** Fix `live_workspace.html` — file explorer, code editor, terminal, preview integration
- [x] **T1.3.5** Fix mobile layout across all pages — sidebar drawer, header, touch targets, overflow
- [x] **T1.3.6** Write `messages/frontend.md` with page-by-page status

### 1.4 Coordination Infrastructure (Architect)
- [x] **T1.4.1** Create detailed `TASK_BOARD.md` with 50+ granular tasks, owners, dependencies
- [x] **T1.4.2** Create `DECISIONS.md` — log architecture decisions (API contracts, file ownership, tech choices)
- [x] **T1.4.3** Define file ownership matrix (prevent conflicts)
- [ ] **T1.4.4** Establish daily sync protocol via message files

### Phase 1 Exit Criteria
- [ ] All 6 main pages render without console errors (desktop + mobile)
- [ ] Settings page: providers CRUD works, theme persists, env editor functional
- [ ] Activity page: real-time SSE feed displays, filters work
- [ ] Workspace page: file tree loads, editor opens files, terminal connects
- [ ] Mobile: sidebar drawer opens/closes, no horizontal scroll, touch targets ≥ 44px
- [ ] Backend: all `/api/*` endpoints return consistent JSON, `/api/env` works
- [ ] Design system documented and approved

---

## Phase 2: Core Feature Completion (Week 2 — Days 8-14)
**Goal:** End-to-end project creation flow works, workspace is fully functional IDE

### 2.1 Project Creation Pipeline (Gemini + Codex)
- [ ] **T2.1.1** Implement `/api/projects/create` → triggers Architect agent (atlas)
- [ ] **T2.1.2** Architect agent: analyzes prompt, generates spec, creates task breakdown
- [ ] **T2.1.3** Coder agent (forge): writes project files to workspace via SSE streaming
- [ ] **T2.1.4** Real-time UI: show agent status, file creation stream, progress in dashboard
- [x] **T2.1.5** On completion: redirect to `/live-workspace/<name>` with loaded project

### 2.2 Workspace IDE Features (Codex + Gemini)
- [ ] **T2.2.1** File explorer: tree view, create/delete/mkdir, real disk read/save, attribution (rename/drag-drop pending)
- [ ] **T2.2.2** Code editor: real file load/save (Ctrl+S), unsaved tracking (syntax highlighting Prism/Shiki pending)
- [x] **T2.2.3** Terminal: project-scoped sandboxed execution, output polling, stop/kill process, command history
- [ ] **T2.2.4** Live preview: iframe with start/stop/restart/refresh & port/URL detection (hot reload & console overlay pending)
- [x] **T2.2.5** Agent panel: project-scoped context-aware chat with agents, task creation/dispatch, activity stream
- [x] **T2.2.6** Split views: resizable/collapsible Primary Tab + Dock split view on desktop

### 2.3 Provider Integration (Gemini)
- [ ] **T2.3.1** Test all 8 providers (OpenRouter, Anthropic, OpenAI, Google, DeepSeek, xAI, Ollama, LM Studio)
- [ ] **T2.3.2** Model routing: auto-select best model for task type (planning vs coding vs review)
- [ ] **T2.3.3** Streaming responses for all providers (SSE-compatible)
- [ ] **T2.3.4** Usage tracking: tokens, cost, latency per provider/model
- [ ] **T2.3.5** Fallback chain: primary → secondary → local (Ollama/LM Studio)

### 2.4 Project Management UX (Codex)
- [ ] **T2.4.1** Project cards: status badge, last activity, tech stack, quick actions
- [ ] **T2.4.2** Archive/Restore/Delete with confirmation modals, undo toast
- [x] **T2.4.3** Project detail view: overview, files, activity, settings, deploy (`/live-workspace/<project>`)
- [ ] **T2.4.4** Search/filter projects by name, stack, status, date

### Phase 2 Exit Criteria
- [ ] User enters prompt → clicks "Create Project" → sees agents working → lands in workspace with code
- [ ] Workspace: edit file → save → preview updates → terminal runs commands
- [ ] All providers tested, streaming works, fallback chain functional
- [ ] Project list: CRUD + archive/restore/delete all work with good UX

---

## Phase 3: Agent Pipeline & Quality Gates (Week 3 — Days 15-21)
**Goal:** Full 4-agent team executes autonomously with review/test cycles

### 3.1 Agent Implementation (Gemini)
- [ ] **T3.1.1** Architect (atlas): prompt → spec → task breakdown → file plan
- [ ] **T3.1.2** Coder (forge): task → multi-file edits → streaming output → syntax check
- [ ] **T3.1.3** Reviewer (sentinel): code review → security audit → performance → comments
- [ ] **T3.1.4** Tester (pulse): generates tests → runs test suite → coverage report → CI status

### 3.2 Agent Coordination (Gemini)
- [ ] **T3.2.1** Task queue with priorities, dependencies, parallel execution
- [ ] **T3.2.2** Agent communication protocol (shared context, file locks, handoffs)
- [ ] **T3.2.3** Human-in-the-loop: approve plan, review changes, approve deploy
- [ ] **T3.2.4** Retry logic: failed tasks → requeue with context → max 3 retries

### 3.3 Quality Gates (Gemini + Qwen)
- [ ] **T3.3.1** Pre-commit: lint, typecheck, format (ruff, mypy, prettier equivalents)
- [ ] **T3.3.2** Test execution: unit → integration → e2e in pipeline
- [ ] **T3.3.3** Security scan: secrets, dependencies, OWASP top 10
- [ ] **T3.3.4** Performance budgets: bundle size, API latency, TTI

### 3.4 QA Test Suite (Qwen)
- [ ] **T3.4.1** Backend API tests (pytest): all endpoints, error cases, auth
- [ ] **T3.4.2** Frontend component tests (Vitest + Playwright): design system, pages
- [ ] **T3.4.3** E2E tests: project creation → workspace → edit → preview → deploy
- [ ] **T3.4.4** Mobile tests: viewport, touch, drawer, orientation
- [ ] **T3.4.5** Accessibility audit: WCAG 2.1 AA, keyboard nav, screen readers
- [ ] **T3.4.6** Write `REVIEW_REPORT.md` with findings

### Phase 3 Exit Criteria
- [ ] 4-agent pipeline executes: prompt → plan → code → review → test → done
- [ ] Real-time streaming shows each agent's work
- [ ] Quality gates block merge on failures
- [ ] Test suite runs in CI, >80% coverage

---

## Phase 4: Polish, Performance & Deploy (Week 4 — Days 22-28)
**Goal:** Production-ready, documented, deployable

### 4.1 UX Polish (Codex + Antigravity)
- [ ] **T4.1.1** Loading states, skeletons, optimistic UI everywhere
- [ ] **T4.1.2** Keyboard shortcuts: command palette (Cmd+K), global search
- [ ] **T4.1.3** Onboarding: empty states, tooltips, guided tour
- [ ] **T4.1.4** Animations: page transitions, micro-interactions, reduced motion
- [ ] **T4.1.5** Dark/light theme polish: all components, print styles

### 4.2 Performance (Gemini + Codex)
- [ ] **T4.2.1** Backend: connection pooling, query optimization, caching (Redis)
- [ ] **T4.2.2** Frontend: code splitting, lazy loading, service worker (PWA)
- [ ] **T4.2.3** SSE: connection reuse, heartbeat, exponential backoff
- [ ] **T4.2.4** Bundle analysis: remove unused CSS/JS, tree-shake

### 4.3 Deploy & Infrastructure (Gemini)
- [ ] **T4.3.1** Dockerfile + docker-compose for local dev
- [ ] **T4.3.2** Production config: PostgreSQL, Redis, Gunicorn, Nginx
- [ ] **T4.3.3** CI/CD: GitHub Actions → test → build → deploy (Fly.io/Railway/Vercel)
- [ ] **T4.3.4** Monitoring: Sentry, Prometheus/Grafana, health checks
- [ ] **T4.3.5** Secrets management: Vault/1Password/Env-based

### 4.4 Documentation (All)
- [ ] **T4.4.1** README: quick start, architecture, contributing
- [ ] **T4.4.2** API docs: OpenAPI spec + Scalar/Redoc
- [ ] **T4.4.3** Agent guide: creating custom agents, prompt patterns
- [ ] **T4.4.4** Design system docs: tokens, components, usage
- [ ] **T4.4.5** Deployment guide: local, staging, production

### Phase 4 Exit Criteria
- [ ] Lighthouse score >90 (perf, a11y, best practices, SEO)
- [ ] Deploys to staging on push, production on tag
- [ ] Docs complete, searchable, versioned
- [ ] Zero critical/security bugs in REVIEW_REPORT.md

---

## Cross-Cutting Concerns (Ongoing)

| Area | Owner | Cadence |
|------|-------|---------|
| Code Review | Architect + Sentinel | Every PR |
| Security Audit | Vault + Sentinel | Phase 2, 4 |
| Performance Budgets | Forge + Pulse | Weekly |
| Accessibility | Pixel + Qwen | Every page |
| Design Consistency | Antigravity | Every UI change |

---

## Resource Allocation

| Agent | Phase 1 | Phase 2 | Phase 3 | Phase 4 |
|-------|---------|---------|---------|---------|
| **Architect (Claude)** | Plan, coordinate, review | Coordinate, review | Coordinate, review | Final review, docs |
| **Backend (Gemini)** | API audit, fix env, validation | Project creation, providers, agents | Agent pipeline, quality gates | Deploy, perf, PostgreSQL |
| **Frontend (Codex)** | Page fixes, mobile, workspace | Workspace IDE, project UX | Agent panel, real-time UI | Polish, PWA, shortcuts |
| **Designer (Antigravity)** | Design system spec, audit | Component specs, agent UI | Review agent outputs | Final polish, docs |
| **QA (Qwen)** | Test plan | API tests, E2E scenarios | Full test suite, CI | Security audit, release verify |

---

## Dependencies & Blockers

| ID | Dependency | Blocks | Owner | Resolution |
|----|------------|--------|-------|------------|
| D1 | Design system approval | All frontend work | Antigravity → Architect | Day 2 review |
| D2 | `/api/env` fix | Settings page | Gemini | Day 1-2 |
| D3 | API contract definition | Frontend/Backend integration | Architect + Gemini | Day 3 |
| D4 | SSE event schema | Workspace real-time | Gemini + Codex | Day 3 |
| D5 | File ownership matrix | Parallel work | Architect | Day 1 |

---

## Success Metrics

| Metric | Target | Measurement |
|--------|--------|-------------|
| Project creation → working workspace | < 3 minutes | E2E test timing |
| API p95 latency | < 200ms | Prometheus |
| Mobile Lighthouse score | > 90 | CI check |
| Test coverage | > 80% | Coverage report |
| Critical bugs at release | 0 | REVIEW_REPORT.md |
| Design system compliance | 100% | Visual regression |

---

## Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-11-28 | Architect | Initial plan created |
| 1.1 | 2026-11-28 | Antigravity | Updated Phase 2 checkboxes for Project-Centric Workspace (`core/project_workspace.py`, `/live-workspace/<project>`, `tests/test_project_workspace.py`) |

---

**Next Review:** 2026-11-29 (End of Phase 1 Day 1)  
**Plan Owner:** Architect (Claude)  
**Approval Required:** All agent leads before Phase 2 start


---

## OpenCode note — Workspace UI + interactive CLI agent chat audit (2026-11-28)

**Not implementing; reviewing.** Independent review delivered `AI_TEAM_DEV/WORKSPACE_UI_AGENT_CHAT_AUDIT.md`. 

- **Phase 2 (T2.1/T2.2):** existing project-centric `/live-workspace/<project>` + `core/project_workspace.py` (`/api/workspace/*`) + `POST /api/projects/create` + task_runner. **Gap vs new goal:** **PROBLEM 1 mobile cramped** + **PROBLEM 2 not real CLI agent chat**. 
- **PROBLEM 1 (Antigravity):** compact header + mobile **bottom nav 6** (`Overview/AI Chat/Terminal/Files/Preview/Activity`); not horizontal-overflow 7-tab; secondary→sheet; keep D005; 44px. 
- **PROBLEM 2 (Claude + Antigravity):** **dedicated AI Chat; real CLI agents Claude(`claude`)/agy/OpenCode/Codex + others; verified non-interactive + streaming + session + cancel; safe `core/cli_agents.py` adapter; `cwd=workspace`; `is_relative_to`; scrubbed env; `.env` protect; no `--dangerously*`; no fake; `codex` blocked; project+agent scoped; invitation; `enabled`; `POST /api/workspace/chat/cli`+SSE+cancel+new+clear; no hidden CoT.** 
- **Terminal separate** + clear-output. **Activity** summaries + collapsible. **File changes→Files→Preview.** 
- **CLI verified:** `claude 2.1.332`, `agy 1.5.19`, `opencode v2.4.2`, **`codex` broken `@openai/codex-linux-arm64`**; `claude -p`...`error_max_budget_usd`; **no guessing; no secrets; no fake.** 
- **Phase 3 (T3.4.1):** OpenCode independent tests + **recommend `tests/test_cli_agents.py`** + security/mobile review. **`pytest -q` 173/21x.** 
- **Security:** carry P0/P1 (`GET /api/settings`, `env_encryption_key`, `/api/env/decrypt`, `.env`, `project=all`, partial, containment, `_build_safe_env`, `chardet`, FK). 
- **Coordination:** appending; not overwriting; Claude=backend, Antigravity=frontend, OpenCode=QA. `chardet` resolved. 

**Next review:** after CLI adapters + UI land; re-run isolated tests + Android visual QA. 


---

## Antigravity Implementation Update — Mobile Workspace Redesign & CLI Chat (2026-11-28)
- Delivered `core/cli_agents.py` (adapter registry + real availability probing + sanitized Termux runtime env + NDJSON parsers hiding thinking blocks + `cli_conversations`/`cli_messages`/`cli_runs` + SSE `/api/workspace/cli-chat/stream` + cancellation + automatic `file_changes` diff capture).
- Redesigned `templates/live_workspace.html` with compact header, fixed 6-tab mobile bottom nav (`Overview`, `AI Chat`, `Terminal`, `Files`, `Preview`, `Activity`), header `Settings` button, ChatGPT-style conversational UI (`Enter` send / `Shift+Enter` newline, live streaming, Stop, New, Clear w/ confirmation modal, collapsible tool logs), and separated Terminal (`Clear Output`, `Stop`, `History`).
- Verified `pytest tests -q` (`150 passed, 21 xfailed`) and live server at `http://127.0.0.1:8765` including an end-to-end real `claude` SSE turn (`LIVE_CLAUDE_OK`).
