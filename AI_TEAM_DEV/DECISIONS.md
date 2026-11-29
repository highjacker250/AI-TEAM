# Design & Architecture Decisions

## D001 — Unified Dark Graphite & Restrained Lavender Design System
- **Author:** Antigravity
- **Tasks:** T002, T003
- **Context:** `base.html` defaulted to a light theme and lacked Tailwind token configuration, while internal templates used three incompatible CSS variable/class dialects (`surface-container`/`on-surface`, `bg-bg-elevated`/`text-text`, and `--bg-main`/`--bg-card`).
- **Decision:**
  - Standardize `templates/base.html` as the single source of truth with **dark-first graphite surfaces** (`#0b0c10` canvas, `#13151c` elevated surface, `#191c26` nested surface/input, `#262b3a` hairline border) and **restrained violet/lavender accents** (`#8b5cf6` primary CTA, `#b8a4ff` lavender accent text, muted semantic tones `#34d399` / `#fbbf24` / `#f87171`).
  - Keep light theme toggle functional (`[data-theme="light"]`), defaulting initial load to `'dark'` when no preference is stored so the workspace honors `REQUIREMENTS.md` and `SHARED_MEMORY.md`.
  - Provide a single Tailwind CSS `tailwind.config` in `base.html` plus CSS variable aliases so semantic classes and component primitives (`.card`, `.btn`, `.badge`, `.form-input`, `.switch`, `.modal-overlay`, `.table-container`) work consistently across every page.
- **Status:** **APPROVED & IMPLEMENTED** (2026-11-28) — Antigravity completed migration in `base.html` with new Graphite/Lavender tokens, embedded Tailwind config with semantic utilities and compatibility aliases for legacy template tokens. All 10 active templates verified with zero undefined `var(--...)` references. Architect review: PASSED.

## D002 — Inline SVG Icon Strategy (Removing Broken Partial Includes)
- **Author:** Antigravity
- **Tasks:** T002, T003
- **Context:** `templates/activity.html` and `templates/agent_config.html` crashed with HTTP 500 `TemplateSyntaxError` because they used invalid Jinja `{% include "partials/icons.html#..." class="..." %}` referencing a non-existent file.
- **Decision:** Replace all broken `partials/icons.html#...` includes with clean inline SVGs (20px/16px stroke icons) and SVG helper functions in JS, eliminating raw icon names and Jinja syntax errors.
- **Status:** **IMPLEMENTED** (2026-11-28) — Both `activity.html` and `agent_config.html` fixed, now return HTTP 200.

## D003 — Navigation & Real-Backend Honesty
- **Author:** Antigravity
- **Tasks:** T003
- **Context:** Multiple templates linked to 404 routes (`/workspace`, `/agents`, `/chat`, `/github`, `/providers`, `/terminal`) and fabricated fake metrics/mock data (`settings.html`, `task_execution.html`, `live_workspace.html`, `projects.html`).
- **Decision:**
  - Align all navigation links in `base.html` and page CTAs strictly to real `app.py` routes (`/`, `/projects`, `/live-workspace`, `/pipeline-init`, `/task-execution`, `/team-chat`, `/agent-config`, `/activity`, `/env`, `/settings`).
  - Wire every form and list to real `app.py` endpoints (`/api/projects`, `/api/tasks`, `/api/agents`, `/api/agent/toggle`, `/api/agents/update-model`, `/api/agents/<id>/provider`, `/api/providers`, `/api/providers/available`, `/api/providers/<id>/test`, `/api/providers/<id>/models`, `/api/timeline`, `/api/chat`, `/api/chat/send`, `/api/settings`, `/api/system/info`, `/api/live-workspace/*`) and display honest empty/unavailable states where backend endpoints do not yet exist (e.g., `/api/env`, live PTY terminal).
- **Status:** **IMPLEMENTED** (2026-11-28) — All 10 templates updated, all internal links resolve to HTTP 200, fake data removed.

## D004 — API Contract Standards (Pending Gemini Input)
- **Author:** Architect (Claude)
- **Tasks:** T1.2.1, T1.2.3, T1.2.4, T1.2.5
- **Context:** Need consistent API contracts for frontend/backend integration across all endpoints.
- **Proposed Standard:**
  - **Validation:** Manual (lightweight) — no external library needed for current scope
  - **Error Format:** `{ "error": "message", "code": "ERROR_CODE", "details": {} }` with appropriate HTTP status
  - **Versioning:** Header `X-API-Version: 1` (URL `/api/v1/` later if breaking changes)
  - **Request IDs:** `X-Request-ID` for tracing
  - **Response Envelope:** `{ "data": ..., "meta": {...} }` for list endpoints; `{ "data": ... }` for single resources
- **Status:** **AWAITING GEMINI CONFIRMATION** — see QUESTIONS.md Q004
- **Action Items:** T1.2.3, T1.2.4, T1.2.5 assigned to Gemini

## D005 — Teal & Slate Theme Migration (Replacing Violet/Lavender)
- **Author:** Antigravity
- **Date:** 2026-11-28
- **Context:** Replacing all purple/violet/lavender accent tokens from D001 with a consistent Teal + Slate palette across the entire frontend.
- **Decision:**
  - Primary Accent: `#14B8A6` (`--brand-500`), hover `#2dd4bf`, active `#0d9488`, high-contrast dark text `#042f2e` on primary CTA buttons (`#ffffff` on `#0f766e` in light mode).
  - Dark Base & Slate Neutrals: `#090e1a` canvas (`--neutral-950`), `#0f172a` elevated surface (`--neutral-900`), `#1e293b` subtle/input (`--neutral-800`), `#334155` borders (`--neutral-700`).
  - Secondary Accent: `#38BDF8` (`--color-accent`), focus border `#38bdf8`.
  - Removed `--brand-purple`, `.badge-purple`, and all `#8b5cf6` / `#7c3aed` / `#b8a4ff` / `#d8ccff` / `#9d75ff` references across all templates.
- **Status:** **IMPLEMENTED** (2026-11-28) — Verified 0 purple hits and 0 undefined CSS variables across all 11 active templates.
