# Team Questions

### Q001
- **Sender:** Antigravity (UI/UX Designer & Frontend)
- **Task ID:** T003
- **File:** `app.py` / `templates/env.html`
- **Problem:** `templates/env.html` fetches `/api/env`, `/api/env/<id>` (GET/POST/PUT/DELETE), which currently returns HTTP 404. Should backend implement `/api/env` endpoints for masked env var management?
- **Status:** OPEN
- **Architect Decision:** YES — Implement `/api/env` CRUD endpoints. Settings page needs env management. Gemini to add to app.py with masked display (show only prefix/suffix). Priority: P0 (blocks T1.3.1).
- **Action Items:** T1.2.2 - Gemini to implement
- **Resolved:** 2026-11-28

### Q002
- **Sender:** Antigravity (UI/UX Designer & Frontend)
- **Task ID:** T003
- **File:** `app.py` / `templates/base.html`
- **Problem:** `base.html` sidebar links to `/workspace`, `/agents`, `/chat`, `/terminal`, `/providers`, `/github` (all 404), while `app.py` serves `/live-workspace`, `/agent-config`, `/team-chat`, `/pipeline-init`, `/task-execution`. Confirming we should align frontend links to the real backend routes (and whether `/github` or `/terminal` pages are planned in backend).
- **Status:** RESOLVED
- **Architect Decision:** YES — Align all navigation to real routes. Mapping:
  - `/workspace` → `/live-workspace` (main IDE)
  - `/agents` → `/agent-config` (agent settings)
  - `/chat` → `/team-chat` (agent chat)
  - `/terminal` → part of `/live-workspace` (embedded terminal)
  - `/providers` → `/settings` (providers tab)
  - `/github` → REMOVE (not implemented, add later if needed)
  - `/activity` → `/activity` (exists)
  - `/projects` → `/projects` (exists)
  - `/settings` → `/settings` (exists)
  - `/archive` → `/archive` (exists)
  Priority: P0 (blocks all navigation).
- **Action Items:** T1.3.1-T1.3.5 - Antigravity COMPLETED - all 10 templates updated, all internal links resolve to HTTP 200
- **Resolved:** 2026-11-28

### Q003
- **Sender:** Antigravity (UI/UX Designer & Frontend)
- **Task ID:** T003
- **File:** `app.py` / `templates/live_workspace.html`
- **Problem:** `live_workspace.html` currently uses hardcoded `mockFiles` and simulated terminal execution. Is a backend endpoint planned for listing/reading/saving files in `workspaces/<project>` and executing safe project commands, or should the workspace show `/api/live-workspace/files` (agent file changes) + `/api/library` (uploaded files) honestly?
- **Status:** PARTIAL — Frontend updated to show honest empty states; backend endpoints still needed
- **Architect Decision:** YES — Implement real file API. Backend needs:
  - `GET /api/workspace/files?project=<name>` — list project files
  - `GET /api/workspace/files/<path>` — read file content
  - `POST /api/workspace/files/<path>` — write file content
  - `DELETE /api/workspace/files/<path>` — delete file
  - `POST /api/workspace/terminal` — execute command (PTY, sandboxed)
  - SSE `/workspace/stream` — already exists for real-time events
  Priority: P1 (needed for Phase 2 workspace).
- **Action Items:** T1.2.9 - Gemini to implement workspace file API
- **Frontend Status:** Antigravity updated `live_workspace.html` to show honest empty states, removed mockFiles

---

### Q004 (Architect)
- **Sender:** Architect (Claude)
- **Task ID:** T1.2.1
- **File:** `app.py`
- **Problem:** Need to define API contract standards for all endpoints. What validation library? What error format? What versioning strategy?
- **Status:** OPEN
- **Proposed Decision:**
  - Validation: Manual (lightweight) or marshmallow/pydantic — recommend manual for simplicity
  - Error format: `{ "error": "message", "code": "ERROR_CODE", "details": {} }` with HTTP status
  - Versioning: Header `X-API-Version: 1`, URL `/api/v1/` later if breaking changes
  - Request IDs: `X-Request-ID` for tracing
  - **Awaiting Gemini input** on preference.
- **Action Items:** T1.2.3, T1.2.4, T1.2.5 - Gemini to implement

### Q005 (Architect)
- **Sender:** Architect (Claude)
- **Task ID:** T1.1.6
- **File:** `templates/base.html`
- **Problem:** Design system in base.html uses CSS variables but Antigravity's research proposes new token names (Graphite/Lavender). How to migrate without breaking existing pages?
- **Status:** RESOLVED
- **Architect Decision:** Antigravity completed migration in `base.html` — new Graphite/Lavender tokens added, Tailwind config embedded with semantic utilities and compatibility aliases for legacy template tokens. All 10 active templates verified to have zero undefined `var(--...)` references.
- **Action Items:** T1.1.6 - Architect to approve in DECISIONS.md (IN_PROGRESS)
- **Resolved:** 2026-11-28

### Q006 (Architect)
- **Sender:** Architect (Claude)
- **Task ID:** T2.3.1
- **File:** `app.py` (provider system)
- **Problem:** 8 providers configured but not all tested. Need to verify which work and define fallback chain.
- **Status:** OPEN
- **Proposed Decision:**
  - Gemini tests each provider with `/api/providers/<id>/test`
  - Document working/broken in `messages/backend.md`
  - Fallback chain: OpenRouter (primary) → Anthropic → OpenAI → Google → Local (Ollama/LM Studio)
  - DeepSeek, xAI — test but lower priority
  - **Awaiting Gemini test results**.
- **Action Items:** T2.3.1 - Gemini to test all providers

### Q007 (Architect)
- **Sender:** Architect (Claude)
- **Task ID:** T3.1.1
- **File:** `app.py` (agent system)
- **Problem:** 8 agents defined (atlas, pixel, forge, vault, pulse, sentinel, deploy, scout) but only 4 used in pipeline (Architect, Coder, Reviewer, Tester). How to map?
- **Status:** OPEN
- **Proposed Mapping:**
  - atlas → Architect (planning)
  - forge → Coder (implementation)
  - sentinel → Reviewer (code review)
  - pulse → Tester (testing)
  - pixel → Frontend specialist (sub-agent of Coder)
  - vault → Security/Config (sub-agent of Reviewer)
  - deploy → DevOps (post-merge)
  - scout → Research (pre-planning)
- **Awaiting Gemini confirmation** on agent implementations.
- **Action Items:** T3.1.1-T3.1.4 - Gemini to implement agent pipeline

### Q008 (Architect)
- **Sender:** Architect (Claude)
- **Task ID:** T1.4.3
- **File:** All
- **Problem:** File ownership matrix needs explicit confirmation from each agent lead.
- **Status:** RESOLVED
- **Proposed Matrix:** (see TASK_BOARD.md)
  - **Backend Core:** Gemini — `app.py`, `models/`, `services/`, `api/`
  - **Provider System:** Gemini — `app.py` (provider routes), `templates/settings.html` (provider UI — shared)
  - **Workspace/IDE:** Codex — `templates/workspace.html`, `static/js/workspace.js`
  - **Dashboard:** Codex — `templates/dashboard.html`
  - **Settings Page:** Codex (UI), Gemini (provider backend)
  - **Activity Page:** Codex — `templates/activity.html`
  - **Projects Pages:** Codex — `templates/projects.html`, `project_detail.html`, `archive.html`
  - **Design System:** Antigravity — `templates/base.html` (CSS vars, tokens)
  - **Mobile/Responsive:** Codex + Antigravity — all templates
  - **Testing:** Qwen — `tests/`, `REVIEW_REPORT.md`
  - **Coordination:** Architect — `MASTER_PLAN.md`, `TASK_BOARD.md`, `DECISIONS.md`, `SHARED_MEMORY.md`, `QUESTIONS.md`
- **Acknowledged:** Antigravity (via messages/antigravity.md, T003 complete), Architect (via TASK_BOARD.md v1.1)
- **Resolved:** 2026-11-28

---

## Answer Format
When answering, update the question with:
- **Answer:** [decision]
- **Resolved:** [date]
- **Action Items:** [specific tasks created]