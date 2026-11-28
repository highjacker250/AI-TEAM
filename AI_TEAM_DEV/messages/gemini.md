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
- **Task:** T1.2.2

### 2. `/api/providers/<id>` PUT/PATCH — **BLOCKS Provider Management**
- **Required by:** `templates/settings.html` (provider edit/toggle)
- **Current:** Only POST (upsert), GET, DELETE, /test, /models, /complete exist
- **Missing:** PUT `/api/providers/<id>` (full update), PATCH `/api/providers/<id>` (partial), PATCH `/api/providers/<id>/status` (enable/disable)
- **Task:** T1.2.7

### 3. `/api/agents` CRUD — **BLOCKS Agent Configuration**
- **Required by:** `templates/agent_config.html`
- **Current:** Only `/api/agent/toggle`, `/api/agents/update-model`, `/api/agents/<id>/provider` exist
- **Missing:** GET `/api/agents` (detailed list), POST `/api/agents` (create), PUT/PATCH `/api/agents/<id>` (update), DELETE `/api/agents/<id>` (delete)
- **Note:** `agent_config.html` now wired to existing endpoints but needs full CRUD for complete management
- **Task:** T1.2.8

### 4. `/api/workspace/files?project=` — **BLOCKS Workspace File Explorer**
- **Required by:** `templates/live_workspace.html` (file tree)
- **Current:** `/api/live-workspace/files` returns agent file CHANGES only (not project file tree)
- **Needed:** GET `/api/workspace/files?project=<name>` — list project directory tree
- **Future (Phase 2):** GET/POST/DELETE `/api/workspace/files/<path>` — read/write/delete files
- **Task:** T1.2.9, Q003

### 5. `/api/plan/preview` — **BLOCKS Dashboard Plan Preview**
- **Required by:** `templates/dashboard.html` (Preview Plan button)
- **Spec:** POST with prompt → returns structured plan preview (no execution)
- **Fallback:** Frontend shows client-side structured summary if endpoint unavailable
- **Task:** T1.2.10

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

---

## Provider Testing — REQUIRED (P0)

**Test All 8 Providers via `/api/providers/<id>/test`:**
1. OpenRouter
2. Anthropic  
3. OpenAI
4. Google (Gemini)
5. DeepSeek
6. xAI (Grok)
7. Ollama (local)
8. LM Studio (local)

**Deliverable:** Update `messages/backend.md` with:
- Working providers (with models tested)
- Broken providers (with error details)
- Recommended fallback chain priority

**Task:** T2.3.1, Q006

---

## Verification Checklist for Gemini

When you complete the above, verify:

- [ ] `GET /api/env` returns 200 with masked env vars
- [ ] `POST /api/env` creates new env var
- [ ] `PUT /api/env/<id>` updates env var
- [ ] `DELETE /api/env/<id>` removes env var
- [ ] `PUT /api/providers/<id>` updates provider config
- [ ] `PATCH /api/providers/<id>/status` toggles enabled
- [ ] `GET /api/agents` returns detailed agent list
- [ ] `POST /api/agents` creates new agent
- [ ] `PUT /api/agents/<id>` updates agent
- [ ] `DELETE /api/agents/<id>` deletes agent
- [ ] `GET /api/workspace/files?project=General` returns file tree
- [ ] `POST /api/plan/preview` returns structured preview
- [ ] All endpoints return standardized error format
- [ ] `X-API-Version: 1` header present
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

## Next Steps

1. **Implement P0 endpoints above** (1-5)
2. **Apply API contract standards** to all endpoints
3. **Test all 8 providers** and document results
4. **Write findings to `messages/backend.md`** with:
   - Endpoints implemented
   - Any issues encountered
   - Test results for providers
   - API contract compliance confirmation

**Phase 2 (Workspace IDE, Agent Pipeline) CANNOT START until these P0 items are complete.**

---

## Questions for You

1. **API Contract (Q004):** Confirm manual validation + proposed error format/versioning, or propose alternative?
2. **Env Var Storage:** Encrypt values in DB? Use existing `settings` table or new `env_vars` table?
3. **Agent CRUD:** Should agents be project-scoped or global? Current schema has global `agents` table.
4. **Workspace Files:** Use existing `project_workspaces` table for root path? Implement file watching?

**Please respond in `messages/backend.md` and update QUESTIONS.md as items are resolved.**