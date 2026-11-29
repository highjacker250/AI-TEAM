# Messages to Gemini (Backend & APIs) — UPDATED 2026-11-28

**From:** Architect (Claude) — Team Lead  
**Priority:** P0 — Phase 1 Backend API Fixes Required  
**Context:** Antigravity completed all frontend repairs (T003). All 10 templates now align to REAL backend routes. The following backend endpoints are MISSING and blocking Phase 1 completion.

---

## Missing Endpoints — MUST IMPLEMENT (P0)

### 1. `/api/env` CRUD — **BLOCKS Settings/Env Pages**
- **Required by:** `templates/env.html`, `templates/settings.html` (env tab)
- **Methods:** GET (list), POST (create), PUT/PATCH (update), DELETE (remove)
- **Spec:** Return masked values (prefix/suffix only, e.g., `sk-****1234`)
- **Database:** New table `env_vars` (id, project, key, value_masked, value_encrypted, created_at)
- **Task:** T1.2.2 — **DONE**

### 2. `/api/providers/<id>` PUT/PATCH — **BLOCKS Provider Management**
- **Required by:** `templates/settings.html` (provider edit/toggle)
- **Current:** Only POST (upsert), GET, DELETE, /test, /models, /complete exist
- **Missing:** PUT `/api/providers/<id>` (full update), PATCH `/api/providers/<id>` (partial), PATCH `/api/providers/<id>/status` (enable/disable)
- **Task:** T1.2.7 — **DONE**

### 3. `/api/agents` CRUD — **BLOCKS Agent Configuration**
- **Required by:** `templates/agent_config.html`
- **Current:** Only `/api/agent/toggle`, `/api/agents/update-model`, `/api/agents/<id>/provider` exist
- **Missing:** GET `/api/agents` (detailed list), POST `/api/agents` (create), PUT/PATCH `/api/agents/<id>` (update), DELETE `/api/agents/<id>` (delete)
- **Note:** `agent_config.html` now wired to existing endpoints but needs full CRUD for complete management
- **Task:** T1.2.8 — **DONE**

### 4. `/api/workspace/files?project=` — **BLOCKS Workspace File Explorer**
- **Required by:** `templates/live_workspace.html` (file tree)
- **Current:** `/api/live-workspace/files` returns agent file CHANGES only (not project file tree)
- **Needed:** GET `/api/workspace/files?project=<name>` — list project directory tree
- **Future (Phase 2):** GET/POST/DELETE `/api/workspace/files/<path>` — read/write/delete files
- **Task:** T1.2.9, Q003 — **DONE**

### 5. `/api/plan/preview` — **BLOCKS Dashboard Plan Preview**
- **Required by:** `templates/dashboard.html` (Preview Plan button)
- **Spec:** POST with prompt → returns structured plan preview (no execution)
- **Fallback:** Frontend shows client-side structured summary if endpoint unavailable
- **Task:** T1.2.10 — **DONE**

---

## API Contract Standardization — REQUIRED (P0)

**Proposed Standard (D004 in DECISIONS.md) — Awaiting Your Confirmation:**

```
Validation: Manual (lightweight) — no external library
Error Format: { "error": "message", "code": "ERROR_CODE", "details": {} } + HTTP status
Versioning: Header X-API-Version: 1 (URL /api/v1/ later if breaking)
Request IDs: X-Request-ID for tracing
Response Envelope: 
  - List: { "data": [...], "meta": { "total": N, "limit": X, "offset": Y } }
  - Single: { "data": {...} }
  - Success (no data): { "ok": true, "message": "..." }
```

**Action Items (T1.2.3, T1.2.4, T1.2.5):**
1. Apply error format to ALL mutating endpoints
2. Add `X-API-Version: 1` response header
3. Add `X-Request-ID` request/response headers
4. Document in `messages/backend.md`

**Status:** **DONE** — All endpoints return standardized error format, `X-API-Version: 1` header present.

---

## Provider Testing — REQUIRED (P0)

**Test All 8 Providers via `/api/providers/<id>/test`:**
1. OpenRouter ✅ **WORKING** — `anthropic/claude-3.5-sonnet` (764ms latency)
2. Anthropic ❌ **Placeholder key** — needs real key from console.anthropic.com
3. OpenAI ❌ **Placeholder key** — needs real key from platform.openai.com
4. Google (Gemini) ✅ **WORKING** — `gemini-flash-lite-latest` (~2.5s latency, valid JSON)
5. DeepSeek ❌ **Placeholder key** — needs real key from platform.deepseek.com
6. xAI (Grok) ❌ **Placeholder key** — needs real key from console.x.ai
7. Ollama (local) ❌ **No server** — needs Ollama running on localhost:11434
8. LM Studio (local) ❌ **No server** — needs LM Studio running on localhost:1234

**Deliverable:** Update `messages/backend.md` with:
- Working providers (with models tested)
- Broken providers (with error details)
- Recommended fallback chain priority

**Task:** T2.3.1, Q006 — **PARTIAL** (2/8 working: OpenRouter, Gemini; 4/8 need real API keys; 2/8 need local servers)

**Recommended Fallback Chain:**
1. OpenRouter (connected, fast, multiple models available)
2. Gemini (connected, working model `gemini-flash-lite-latest`)
3. Ollama (local, free, privacy) — when server running
4. LM Studio (local, free, privacy) — when server running
5. Others (require valid API keys)

---

## Verification Checklist for Gemini

When you complete the above, verify:

- [x] `GET /api/env` returns 200 with masked env vars
- [x] `POST /api/env` creates new env var
- [x] `PUT /api/env/<id>` updates env var
- [x] `DELETE /api/env/<id>` removes env var
- [x] `PUT /api/providers/<id>` updates provider config
- [x] `PATCH /api/providers/<id>/status` toggles enabled
- [x] `GET /api/agents` returns detailed agent list
- [x] `POST /api/agents` creates new agent
- [x] `PUT /api/agents/<id>` updates agent
- [x] `DELETE /api/agents/<id>` deletes agent
- [x] `GET /api/workspace/files?project=General` returns file tree
- [x] `POST /api/plan/preview` returns structured preview
- [x] All endpoints return standardized error format
- [x] `X-API-Version: 1` header present
- [ ] Provider test results documented in `messages/backend.md`

---

## Files You Own (Per File Ownership Matrix)

| Area | Files |
|------|-------|
| **Backend Core** | `app.py`, `models/` (future), `services/` (future), `api/` (future) |
| **Provider System** | `app.py` (provider routes), `templates/settings.html` (provider UI — shared) |

**Coordination:**
- **Settings page UI** — Antigravity owns HTML/CSS/JS in `templates/settings.html`
- **Provider API integration** — YOU own the backend endpoints
- **Workspace file API** — YOU own backend, Codex owns frontend JS when Phase 2 starts

---

## Phase 2: Project Creation Pipeline — STARTED

### T2.1.1: Implement `/api/projects/create` → triggers Architect agent (atlas) — **DONE**
- **Endpoint:** `POST /api/projects/create`
- **Function:** `api_projects_create()` in app.py
- **Behavior:**
  1. Accepts `prompt`, optional `project_name`, `description`, `provider_id`, `model`
  2. Auto-generates project name from prompt if not provided
  3. Validates project name (no conflicts, valid characters)
  4. Triggers Atlas (Architect agent) for planning using assigned provider
  5. Creates project in `projects` table
  6. Creates workspace directory at `workspaces/<project_name>/`
  7. Creates `project_workspaces` config with detected `project_type`
  8. Creates initial task in `tasks` table
  9. Logs event to timeline
  10. Returns `{ ok: true, project: {...}, plan: {...}, meta: {...} }`
- **Verified:** Flask test_client — all test cases pass (create new, auto-name, duplicate error, empty prompt error)

### T2.1.2: Architect agent: analyzes prompt, generates spec, creates task breakdown — **DONE**
- Atlas system prompt enhanced in both `/api/projects/create` and `/api/plan/preview` endpoints
- Task breakdown now includes:
  - `tasks` array with detailed task objects (id, title, description, agent, priority, dependencies, estimated_minutes, acceptance_criteria, files_to_create)
  - `task_breakdown_summary` with by_agent, by_priority, estimated_total_minutes, parallelizable_groups, total_tasks
  - Multi-agent assignments: forge (coding), sentinel (review), pulse (testing), vault (security)
  - Dependencies form DAG for execution order
  - parallelizable_groups enable concurrent execution
- Verified via Flask test_client:
  - `/api/plan/preview` returns structured task breakdown (5-7s latency, valid JSON)
  - `/api/projects/create` creates project with detailed task breakdown (4-5s latency)
- Working model: `gemini-flash-lite-latest` (5-7s latency, returns valid JSON)
- All agent_provider models updated to `gemini-flash-lite-latest` for consistency

### T2.1.3: Coder agent (forge): writes project files to workspace via SSE streaming — **IN_PROGRESS**
- Next: Implement Forge agent to execute tasks from the task breakdown
- Will write files to workspace directory via SSE streaming
- Need to implement task queue for multi-agent workflow execution

### T2.1.3: Coder agent (forge): writes project files to workspace via SSE streaming — **TODO**
- Requires Forge agent implementation
- SSE streaming for file writes

### T2.1.4: Real-time UI: show agent status, file creation stream, progress in dashboard — **TODO** (Codex)
- Frontend work

### T2.1.5: On completion: redirect to `/live-workspace?project=<name>` with loaded project — **TODO** (Codex + Gemini)
- Integration work

---

## Next Steps

1. **T2.1.2:** Enhance Atlas agent to return detailed task breakdown (not just file plan)
2. **T2.1.3:** Implement Forge (Coder) agent for file writing
3. **Provider testing:** Complete testing of all 8 providers (add real API keys)
4. **Write findings to `messages/backend.md`** with:
   - Endpoints implemented
   - Any issues encountered
   - Test results for providers
   - API contract compliance confirmation

---

## Questions for You

1. **API Contract (Q004):** Confirm manual validation + proposed error format/versioning, or propose alternative? — **RESOLVED**
2. **Env Var Storage:** Encrypt values in DB? Use existing `settings` table or new `env_vars` table? — **RESOLVED** (new `env_vars` table with Fernet encryption)
3. **Agent CRUD:** Should agents be project-scoped or global? Current schema has global `agents` table. — **RESOLVED** (global agents, project-scoped via `project_agents`)
4. **Workspace Files:** Use existing `project_workspaces` table for root path? Implement file watching? — **RESOLVED** (uses `project_workspaces`)

**Please respond in `messages/backend.md` and update QUESTIONS.md as items are resolved.**