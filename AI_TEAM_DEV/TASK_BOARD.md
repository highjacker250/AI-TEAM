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
| T1.1.6 | Architect reviews and approves design system in `DECISIONS.md` | Architect | P0 | T1.1.5 | IN_PROGRESS |

### Backend API Audit & Repair

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T1.2.1 | Audit all `/api/*` endpoints — verify request/response schemas, error handling | Gemini | P0 | — | IN_PROGRESS |
| T1.2.2 | Fix `/api/env` endpoint (marked broken in SHARED_MEMORY.md) | Gemini | P0 | — | TODO |
| T1.2.3 | Add request validation for all mutating endpoints | Gemini | P1 | T1.2.1 | TODO |
| T1.2.4 | Standardize error responses: `{ error, code, details? }` | Gemini | P1 | T1.2.1 | TODO |
| T1.2.5 | Add API versioning header (`X-API-Version: 1`) | Gemini | P2 | T1.2.1 | TODO |
| T1.2.6 | Write `messages/backend.md` with findings and fixed endpoints | Gemini | P0 | T1.2.2, T1.2.4 | TODO |
| T1.2.7 | Implement `/api/providers/<id>` PUT/PATCH for provider updates | Gemini | P0 | T1.2.1 | TODO |
| T1.2.8 | Implement `/api/agents` CRUD endpoints (POST/PUT/DELETE) | Gemini | P0 | T1.2.1 | TODO |
| T1.2.9 | Implement `/api/workspace/files?project=` — list project files | Gemini | P1 | T1.2.1 | TODO |
| T1.2.10 | Implement `/api/plan/preview` for dashboard plan preview | Gemini | P1 | T1.2.1 | TODO |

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
| T2.1.1 | Implement `/api/projects/create` → triggers Architect agent (atlas) | Gemini | P0 | T1.2.6 | TODO |
| T2.1.2 | Architect agent: analyzes prompt, generates spec, creates task breakdown | Gemini | P0 | T2.1.1 | TODO |
| T2.1.3 | Coder agent (forge): writes project files to workspace via SSE streaming | Gemini | P0 | T2.1.2 | TODO |
| T2.1.4 | Real-time UI: show agent status, file creation stream, progress in dashboard | Codex | P0 | T2.1.3, T1.3.4 | TODO |
| T2.1.5 | On completion: redirect to `/live-workspace?project=<name>` with loaded project | Codex + Gemini | P0 | T2.1.4 | TODO |

### Workspace IDE Features

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T2.2.1 | File explorer: tree view, create/delete/rename, drag-drop, context menu | Codex | P1 | T1.3.4 | TODO |
| T2.2.2 | Code editor: syntax highlighting (Prism/Shiki), tabs, unsaved indicators, save (Ctrl+S) | Codex | P1 | T1.3.4 | TODO |
| T2.2.3 | Terminal: PTY connection, resize, history, clear, kill process | Codex + Gemini | P1 | T1.3.4 | TODO |
| T2.2.4 | Live preview: iframe with hot reload, device toolbar, console overlay | Codex | P1 | T1.3.4 | TODO |
| T2.2.5 | Agent panel: chat with agents, view task queue, approve/reject changes | Codex | P1 | T2.1.4 | TODO |
| T2.2.6 | Split views: editor+terminal, editor+preview, 3-pane | Codex | P2 | T2.2.1–T2.2.4 | TODO |

### Provider Integration

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T2.3.1 | Test all 8 providers (OpenRouter, Anthropic, OpenAI, Google, DeepSeek, xAI, Ollama, LM Studio) | Gemini | P0 | T1.2.6 | TODO |
| T2.3.2 | Model routing: auto-select best model for task type (planning vs coding vs review) | Gemini | P1 | T2.3.1 | TODO |
| T2.3.3 | Streaming responses for all providers (SSE-compatible) | Gemini | P1 | T2.3.1 | TODO |
| T2.3.4 | Usage tracking: tokens, cost, latency per provider/model | Gemini | P2 | T2.3.1 | TODO |
| T2.3.5 | Fallback chain: primary → secondary → local (Ollama/LM Studio) | Gemini | P1 | T2.3.1 | TODO |

### Project Management UX

| ID | Task | Owner | Priority | Dependencies | Status |
|----|------|-------|----------|--------------|--------|
| T2.4.1 | Project cards: status badge, last activity, tech stack, quick actions | Codex | P1 | T1.3.3 | TODO |
| T2.4.2 | Archive/Restore/Delete with confirmation modals, undo toast | Codex | P1 | T1.3.3 | TODO |
| T2.4.3 | Project detail view: overview, files, activity, settings, deploy | Codex | P1 | T1.3.3, T1.3.2 | TODO |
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
| T3.4.6 | Write REVIEW_REPORT.md with findings | Qwen | P0 | T3.4.1–T3.4.5 | TODO |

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

- [ ] All 6 main pages render without console errors (desktop + mobile)
- [ ] Settings page: providers CRUD works, theme persists, env editor functional
- [ ] Activity page: real-time SSE feed displays, filters work
- [ ] Workspace page: file tree loads, editor opens files, terminal connects
- [ ] Mobile: sidebar drawer opens/closes, no horizontal scroll, touch targets ≥ 44px
- [ ] Backend: all `/api/*` endpoints return consistent JSON, `/api/env` works
- [ ] Design system documented and approved in `DECISIONS.md`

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