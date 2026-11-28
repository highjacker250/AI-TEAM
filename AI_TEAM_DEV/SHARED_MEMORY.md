# SHARED TEAM MEMORY

Project: AI-TEAM
Working directory: ~/AI-TEAM
Shared coordination: ~/AI-TEAM/AI_TEAM_DEV

## Current State (Updated: 2026-11-28)
- Five AI CLIs installed: Claude, Codex, Qwen, Gemini, Antigravity (agy).
- Shared workspace folders created.
- Project already exists; do not assume it is blank.
- **Architecture audit complete** — Backend (app.py, 1931 lines) and Frontend (base.html, 2003 lines + 11 templates) substantially built.
- **MASTER_PLAN.md created** — 4-phase roadmap (Foundation → Core Features → Agent Pipeline → Polish/Deploy).
- **TASK_BOARD.md updated** — 50+ granular tasks with owners, priorities, dependencies.
- **DECISIONS.md exists** — 3 design decisions documented (D001-D003).
- **Design system research complete** — Graphite/Lavender spec in research/design_system_research.md.
- **Frontend audit & repairs COMPLETE (Antigravity)** — All 12 templates modified, all pages return HTTP 200, navigation aligned to real backend routes, broken partials/icons.html replaced with inline SVGs, dark graphite/lavender design system implemented across all pages, mobile 360-390px fixes applied, fake data removed, API contracts wired to real endpoints.
- **Backend API gaps identified** — Documented in messages/gemini.md and QUESTIONS.md (Q001-Q008).
- **Verification complete** — Flask test_client() and live server: all 10 routes return 200, all internal links resolve to 200, all JS syntax passes node --check, all CSS variables defined in base.html.

## Design Direction
Premium dark UI, graphite surfaces, restrained violet/lavender accent, polished typography, mobile-first Android, smooth but subtle animations.
Design system: `--bg-canvas` `#0b0c10`, `--bg-surface` `#13151c`, `--accent-primary` `#8b5cf6`, `--accent-text` `#b8a4ff`.
Typography: Space Grotesk (display), DM Sans (body), JetBrains Mono (code).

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
- Antigravity: Frontend repairs COMPLETE (T1.1.1-T1.1.5, T1.3.1-T1.3.5) — awaiting design approval (T1.1.6)
- Gemini: Backend API audit & /env fix (T1.2.1-T1.2.6) — IN_PROGRESS
- Codex: Frontend page repairs (T1.3.1-T1.3.6) — COMPLETE (Antigravity handled)
- Architect: Coordination, file ownership, decisions (T1.4.1-T1.4.4) — IN_PROGRESS

## Blockers & Questions
- **D1:** Design system approval needed (Antigravity → Architect) — T1.1.6 pending
- **D2:** /api/env fix blocks Settings/Env pages (Gemini) — Q001
- **D3:** API contract definition needed for frontend/backend integration (Architect + Gemini) — Q004
- **D4:** SSE event schema for workspace real-time (Gemini + Codex) — Q003
- **D5:** Provider edit/toggle endpoints missing (Gemini) — Q001
- **D6:** Agent CRUD endpoints missing (Gemini) — Q001
- **D7:** Workspace file tree endpoint needed (Gemini) — Q003
- **D8:** /api/plan/preview endpoint needed for dashboard (Gemini) — Q001

See QUESTIONS.md for detailed blocking questions.