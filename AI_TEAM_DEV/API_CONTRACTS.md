# AI-TEAM Frontend-Backend API Contracts

**Status:** Proposed Frontend Integration Contracts (Claude Code owns backend implementation; Antigravity owns UI wiring once endpoints are live).

---

## Contract 1: Project-Isolated Council, Voting & Live War Room

### Architectural Invariants (Non-Negotiable)
1. **Strict `project_id` Isolation:** Every Council, Vote, Owner Approval, War Room Message, and SSE Stream call MUST validate and scope strictly to `project_id` (no cross-project leakage; return HTTP `400`/`404` on invalid/archived/mismatched `project_id`).
2. **Valid Vote Values:** `"YES" | "NO" | "ABSTAIN" | "BLOCK"` (case-normalized uppercase server-side; any other value -> HTTP `400 VALIDATION_ERROR`).
3. **Un-Overridable Security `BLOCK`:**
   - Any `"BLOCK"` vote (especially with `security_block: true`, or cast by an authorized reviewer/security/owner voter) MUST transition the council `status` to `"BLOCKED_SECURITY"`.
   - **Majority `YES` votes CANNOT override a `BLOCK` vote.** `POST .../resolve` MUST reject with HTTP `409 SECURITY_BLOCKED` even if `yes_count > no_count`, until the underlying security issue is resolved and the blocking voter explicitly withdraws/updates their vote (or an explicit owner-only security override endpoint with typed audit reason is invoked, if permitted by policy).
4. **Owner Approval Gate for Destructive or Costly Actions:**
   - Any council proposal with `action_class` in `("destructive", "costly")` or `requires_owner_approval: true` CANNOT execute or transition to `"APPROVED"` solely via agent votes.
   - After passing quorum with zero active `BLOCK`s, it MUST hold in `"AWAITING_OWNER_APPROVAL"` until `POST .../owner-approve` succeeds from the Owner actor.
5. **No Fake Agent Replies or Presence:** War Room messages and stream events MUST reflect only persisted records and genuine agent/user submissions.

---

### 1.1 Council Lifecycle Endpoints

#### `GET /api/projects/<project_id>/councils`
List councils scoped strictly to `<project_id>`.
- **Query Params:** `status` (optional: `open|blocked_security|awaiting_owner_approval|approved|rejected`), `limit` (default `50`).
- **Response `200 OK`:**
```json
{
  "project_id": "my-app",
  "councils": [
    {
      "council_id": "cnc_01J...",
      "project_id": "my-app",
      "title": "Deploy schema migration & drop legacy index",
      "description": "Migration script changes columns in prod SQLite.",
      "action_class": "destructive",
      "requires_owner_approval": true,
      "created_by": "claude",
      "status": "BLOCKED_SECURITY",
      "quorum": 2,
      "security_blocked": true,
      "owner_approved": false,
      "tally": { "YES": 2, "NO": 0, "ABSTAIN": 0, "BLOCK": 1 },
      "created_at": "2026-11-29T08:40:00Z",
      "updated_at": "2026-11-29T08:42:10Z"
    }
  ]
}
```

#### `POST /api/projects/<project_id>/councils`
Open a new project-scoped council proposal.
- **Request JSON:**
```json
{
  "project_id": "my-app",
  "title": "Enable remote VPS webhook deployment",
  "description": "Deploy staging build to Coolify endpoint.",
  "action_class": "costly",
  "requires_owner_approval": true,
  "proposed_by": "atlas",
  "quorum": 2,
  "eligible_voters": ["claude", "opencode", "agy", "owner"],
  "linked_task_id": 14,
  "metadata": { "estimated_cost_usd": 0.25 }
}
```
- **Validation:** If `project_id` in path != `body.project_id` (when provided) -> `400 PROJECT_MISMATCH`.
- **Response `201 Created`:**
```json
{
  "ok": true,
  "council": {
    "council_id": "cnc_01J...",
    "project_id": "my-app",
    "status": "OPEN",
    "requires_owner_approval": true,
    "security_blocked": false,
    "owner_approved": false,
    "tally": { "YES": 0, "NO": 0, "ABSTAIN": 0, "BLOCK": 0 }
  }
}
```

#### `GET /api/projects/<project_id>/councils/<council_id>`
Retrieve full council state, individual votes, blocker details, and audit trail.
- **Response `200 OK`:**
```json
{
  "project_id": "my-app",
  "council": {
    "council_id": "cnc_01J...",
    "project_id": "my-app",
    "title": "...",
    "action_class": "destructive",
    "requires_owner_approval": true,
    "status": "BLOCKED_SECURITY",
    "security_blocked": true,
    "blocking_reasons": [
      {
        "voter_id": "opencode",
        "rationale": "Missing workspace containment check on target path",
        "evidence": "tests/test_task_runner_regression.py"
      }
    ],
    "owner_approval": { "approved": false, "approved_by": null, "approved_at": null, "note": null },
    "tally": { "YES": 2, "NO": 0, "ABSTAIN": 0, "BLOCK": 1 },
    "votes": [
      {
        "vote_id": "vt_1",
        "voter_id": "claude",
        "voter_type": "agent",
        "vote": "YES",
        "security_block": false,
        "rationale": "Code passes static checks",
        "evidence": "git diff",
        "voted_at": "2026-11-29T08:41:00Z"
      },
      {
        "vote_id": "vt_2",
        "voter_id": "opencode",
        "voter_type": "agent",
        "vote": "BLOCK",
        "security_block": true,
        "rationale": "Path traversal risk in file writer",
        "evidence": "QA_REPORT_OPENCODE.md#P0-7",
        "voted_at": "2026-11-29T08:42:10Z"
      }
    ]
  }
}
```

#### `POST /api/projects/<project_id>/councils/<council_id>/vote`
Cast or update a vote (`YES`, `NO`, `ABSTAIN`, or `BLOCK`).
- **Request JSON:**
```json
{
  "project_id": "my-app",
  "voter_id": "opencode",
  "voter_type": "agent",
  "vote": "BLOCK",
  "security_block": true,
  "rationale": "Secrets pattern detected in generated artifact",
  "evidence": "app.py:redact_secrets check"
}
```
- **Rules:**
  - `vote == "BLOCK"` ALWAYS sets `security_block = true` unless explicitly marked procedural; either way an active `"BLOCK"` forces `status = "BLOCKED_SECURITY"` and `security_blocked = true`.
  - When `rationale` is empty for `"BLOCK"` or `"NO"`, return `400 VALIDATION_ERROR` (`"Rationale required for NO/BLOCK votes"`).
- **Response `200 OK`:** Returns updated `council` summary + broadcasts `council.vote` (and `council.security_blocked` if `BLOCK`) to the project's War Room SSE stream.

#### `POST /api/projects/<project_id>/councils/<council_id>/owner-approve`
Explicit Owner decision required before destructive/costly actions can execute.
- **Request JSON:**
```json
{
  "project_id": "my-app",
  "actor": "owner",
  "decision": "APPROVE",
  "confirm_phrase": "APPROVE-DESTRUCTIVE",
  "note": "Verified backup snapshot exists"
}
```
- **Rules:**
  - Fails with `409 SECURITY_BLOCKED` if `security_blocked == true` (`decision == "APPROVE"` cannot bypass an active security `BLOCK`!).
  - Fails with `403 FORBIDDEN` if `actor != "owner"`.
- **Response `200 OK`:** `{ "ok": true, "council": { ... } }`

#### `POST /api/projects/<project_id>/councils/<council_id>/resolve`
Finalize council outcome.
- **Rules:**
  - If `security_blocked == true` -> **HTTP `409 Conflict`** (`{"error": "Security BLOCK cannot be overridden by vote tally", "code": "SECURITY_BLOCKED"}`).
  - If `(requires_owner_approval or action_class in ("destructive","costly")) and not owner_approved` -> **HTTP `409 Conflict`** (`{"error": "Explicit owner approval required", "code": "OWNER_APPROVAL_REQUIRED"}`).
  - Otherwise transitions to `"APPROVED"` or `"REJECTED"` based on `quorum` and `YES > NO`.

---

### 1.2 Project-Scoped War Room & Live Stream Endpoints

#### `GET /api/projects/<project_id>/war-room/messages`
- **Query Params:** `channel_id` (`all|general|council-<id>|task-<id>`), `since_id` (int), `limit` (default `100`, max `300`).
- **Response `200 OK`:**
```json
{
  "project_id": "my-app",
  "messages": [
    {
      "id": 101,
      "project_id": "my-app",
      "channel_id": "general",
      "council_id": null,
      "task_id": null,
      "sender": "claude",
      "sender_type": "agent",
      "message_type": "handoff",
      "mentions": ["agy", "opencode"],
      "content": "Backend /api/git/diff ready for UI integration and QA.",
      "reply_to_id": null,
      "delivery_status": "persisted",
      "created_at": "2026-11-29T08:45:00Z"
    }
  ]
}
```

#### `POST /api/projects/<project_id>/war-room/messages`
- **Request JSON:**
```json
{
  "project_id": "my-app",
  "channel_id": "council-cnc_01J",
  "sender": "owner",
  "sender_type": "owner",
  "message_type": "chat",
  "mentions": ["claude"],
  "reply_to_id": null,
  "client_msg_id": "uuid-v4-for-idempotency",
  "content": "@claude please attach diff evidence before we vote."
}
```
- **Response `201 Created`:** `{ "ok": true, "message": { ... } }` (deduplicates on `client_msg_id` within `project_id`).

#### `GET /api/projects/<project_id>/war-room/stream`
- **Protocol:** `text/event-stream` (`Cache-Control: no-cache`, `X-Accel-Buffering: no`), honors `?since_id=` / `Last-Event-ID`.
- **Events:**
  - Comment heartbeat: `: connected\n\n`, `: keep-alive\n\n`
  - `event: message` -> `data: {"project_id": "my-app", "message": {...}}`
  - `event: council_update` -> `data: {"project_id": "my-app", "council_id": "...", "status": "...", "tally": {...}, "security_blocked": true}`
  - `event: security_block` -> `data: {"project_id": "my-app", "council_id": "...", "voter_id": "...", "rationale": "..."}`


---

## Global Requirements for All Contracts Below (Contracts 2–6)
- **Authentication Required (`auth required`):** Every endpoint MUST verify authenticated session / API bearer token (`401 UNAUTHORIZED` when unauthenticated; `403 FORBIDDEN` when role lacks permission).
- **Strict `project_id` Scoping:** Every endpoint MUST validate `project_id` (existing, non-archived project) and isolate all DB rows, tokens, notes, policies, scans, and PTY streams by `project_id`.
- **Update to Contract 1 (Council + Voting + War Room):** All endpoints in Contract 1 also require `auth required` (`401`/`403`) + add `agent_id` field to `/api/workspace/pty/sessions` (or `GET /api/projects/<project_id>/pty/sessions?agent_id=`) so Live War Room can stream per-agent terminal output directly.

---

## Contract 2: Skills Center (`ON` / `OFF` / `AUTO` Per-Project Policy & Permission Gate)

#### `GET /api/projects/<project_id>/skills` *(auth required, `project_id` scoped)*
Returns all skills with per-project activation mode and inspect-before-enable risk summary.
- **Response `200 OK`:**
```json
{
  "project_id": "my-app",
  "skills": [
    {
      "name": "security-review",
      "description": "Checks code diffs for common security risks.",
      "category": "security",
      "source": "built-in",
      "verified": true,
      "trust_level": "verified",
      "project_mode": "AUTO",
      "auto_reason": "Selected automatically for review tasks in web/backend projects",
      "permissions": {
        "shell": false,
        "filesystem": "read_workspace",
        "network": false,
        "secrets": false
      },
      "risk_level": "low"
    },
    {
      "name": "custom-imported-skill",
      "description": "User imported skill.",
      "category": "dev",
      "source": "imported",
      "verified": false,
      "trust_level": "untrusted_imported",
      "project_mode": "OFF",
      "permissions": {
        "shell": false,
        "filesystem": false,
        "network": false,
        "secrets": false
      },
      "risk_level": "unverified"
    }
  ]
}
```

#### `GET /api/projects/<project_id>/skills/<skill_name>/inspect` *(auth required, `project_id` scoped)*
Must be called before enabling an unverified/imported skill so user inspects commands and permissions first.
- **Response `200 OK`:** `{ "project_id": "...", "skill": { ... }, "commands": [...], "permissions": { "shell": false, "filesystem": false, "network": false, "secrets": false }, "warnings": ["Imported skills are untrusted until manually verified"] }`

#### `PUT /api/projects/<project_id>/skills/<skill_name>/policy` *(auth required, `project_id` scoped)*
- **Request JSON:**
```json
{
  "project_id": "my-app",
  "mode": "ON",
  "inspected_ack": true
}
```
- **Validation:** `mode` must be `"ON" | "OFF" | "AUTO"`. Enabling (`"ON"` or `"AUTO"`) an untrusted skill (`verified == false`) without `inspected_ack == true` returns `400 INSPECTION_REQUIRED`.

---

## Contract 3: Repository Library (Categories, Notes, Favorites, Risk, Explicit Clone Approval)

#### `GET /api/projects/<project_id>/repositories` *(auth required, `project_id` scoped)*
- **Query Params:** `q`, `category` (`website building|app building|vibe coding|backend|frontend|reverse engineering|developer|free tools|mcp|skills`), `status` (`RESEARCHED|INTEGRATED|PLANNED|REJECTED`), `favorites_only`, `attached_only`.
- **Response `200 OK`:**
```json
{
  "project_id": "my-app",
  "repositories": [
    {
      "repo_id": "nextjs",
      "name": "Next.js",
      "url": "https://github.com/vercel/next.js",
      "category": "website building",
      "license": "MIT",
      "risk_level": "low",
      "verified": false,
      "verification_status": "NOT_VERIFIED",
      "curation_status": "PLANNED",
      "favorite": true,
      "attached_to_project": true,
      "notes": "Evaluate for SSR storefront",
      "android_compatible": "UNKNOWN"
    }
  ]
}
```

#### `PATCH /api/projects/<project_id>/repositories/<repo_id>` *(auth required, `project_id` scoped)*
Updates `favorite` (`bool`), `notes` (`string`), `curation_status` (`RESEARCHED|INTEGRATED|PLANNED|REJECTED`), and `attached_to_project` (`bool`) **without** cloning or executing any repository code.

#### `POST /api/projects/<project_id>/repositories/<repo_id>/approve-install` *(auth required, `project_id` scoped)*
Explicit owner-approved clone/install gate ONLY (never invoked automatically).
- **Request JSON:** `{ "project_id": "my-app", "owner_confirmed": true, "license_acknowledged": true, "install_target": "sandbox_deps" }`

---

## Contract 4: Models Hub, Pricing Tier Metadata & Planned Gateways (FreeLLMAPI & LiteLLM)

#### Provider Tier Metadata Extension *(auth required)*
Extend `GET /api/providers/control-center/overview` and `GET /api/providers` provider items with:
- `"pricing_tier": "free" | "freemium" | "paid" | "local" | "unknown"`
- `"gateway_type": "direct" | "openai_compatible_gateway" | "litellm"`

#### `GET/PUT /api/projects/<project_id>/routing` *(auth required, `project_id` scoped)*
Per-project routing & fallback overrides (`strategy`, `allow_paid`, `approved_fallbacks[]`, `fallback_chain[]`).

#### `POST /api/providers/gateways/freellmapi/configure` *(auth required, optional `project_id`)*
Configure FreeLLMAPI (OpenAI-compatible free-tier gateway):
- **Request JSON:** `{ "project_id": "my-app", "base_url": "https://...", "api_key": "...", "default_model": "...", "enforce_free_only": true }`

#### `POST /api/providers/gateways/litellm/configure` *(auth required, optional `project_id`)*
Configure LiteLLM proxy gateway:
- **Request JSON:** `{ "project_id": "my-app", "proxy_url": "http://127.0.0.1:4000/v1", "api_key": "...", "virtual_key": "...", "model_aliases": ["gpt-4o", "claude-sonnet"], "fallback_chain": ["groq", "openrouter"] }`

---

## Contract 5: Git Center + GitHub + Mandatory Pre-Push Secret Scan

#### `GET /api/projects/<project_id>/git/status` *(auth required, `project_id` scoped)*
Returns `initialized`, `branch`, `remote_url`, `ahead`, `behind`, `staged[]`, `unstaged[]`, `untracked[]`, `recent_commits[]`.

#### `GET /api/projects/<project_id>/git/diff` *(auth required, `project_id` scoped)*
Query: `path`, `staged` (`true|false`). Returns `{ "project_id": "...", "diff": "..." }`.

#### `GET/POST /api/projects/<project_id>/git/branches` *(auth required, `project_id` scoped)*
List branches or create/checkout branch (`{ "action": "create|checkout", "branch": "feat/..." }`).

#### `POST /api/projects/<project_id>/git/stage` & `POST /api/projects/<project_id>/git/commit` *(auth required, `project_id` scoped)*
- Stage paths (`{ "paths": ["..."] }`) and commit (`{ "message": "...", "run_secret_scan": true }`). Commit blocks with `409 SECRET_DETECTED` if staged diff contains secrets.

#### `GET /api/projects/<project_id>/git/github-status` & `POST /api/projects/<project_id>/git/github-connect` *(auth required, `project_id` scoped)*
Reports real `gh auth status` or project-scoped encrypted GitHub PAT connection (token never returned in GET responses).

#### `POST /api/projects/<project_id>/git/secret-scan` *(auth required, `project_id` scoped)*
**MANDATORY before Push:** Scans outgoing commits & diff for secrets (API keys, `.env`, private keys, tokens) and returns exact push preview + short-lived `scan_token`.
- **Response `200 OK`:**
```json
{
  "project_id": "my-app",
  "clean": true,
  "findings_count": 0,
  "findings": [],
  "push_preview": {
    "remote": "origin",
    "branch": "main",
    "commits": ["abc1234 feat: update UI"],
    "files_changed": ["templates/base.html"]
  },
  "scan_token": "scn_01J..."
}
```

#### `POST /api/projects/<project_id>/git/push` *(auth required, `project_id` scoped)*
- **Request JSON:** `{ "project_id": "my-app", "remote": "origin", "branch": "main", "scan_token": "scn_01J...", "owner_confirmed": true }`
- **Invariant:** Rejects (`409 SECRET_SCAN_REQUIRED` or `409 SECRET_DETECTED`) unless `scan_token` is valid, unused, matches current HEAD, has `clean == true`, and `owner_confirmed == true`.


---

## Contract 7: Agent Control Center & Start-Everything Runtime Lifecycle *(auth required, `project_id` scoped)*

#### `GET /api/projects/<project_id>/cli-agents` *(auth required, `project_id` scoped)*
Unified view combining all built-in/custom agents and discovered CLI tools.
- **Response `200 OK`:** *(never contains API keys or tokens)*
```json
{
  "project_id": "my-app",
  "agents": [
    {
      "agent_id": "claude",
      "name": "Claude Code",
      "kind": "cli",
      "install_status": "installed",
      "auth_status": "authenticated",
      "health": "healthy",
      "version": "2.1.332",
      "model": "claude-sonnet-4",
      "current_task": "Implement /api/tasks",
      "current_project": "my-app",
      "last_activity": "2026-11-29T09:15:00Z",
      "running": true
    }
  ]
}
```
Allowed `install_status` / `auth_status` / `health` combined states mapped in UI: `"installed" | "not_installed" | "authenticated" | "unknown" | "broken"`.

#### `POST /api/projects/<project_id>/cli-agents/detect` *(auth required, `project_id` scoped)*
Triggers fresh non-blocking CLI discovery (`claude`, `opencode`, `agy`, `gemini`, `codex`, `qwen`, `ollama`, `gh`) with strict per-binary timeout (`<= 3s`) and returns updated list without exposing env secrets.

#### `POST /api/projects/<project_id>/cli-agents/register` *(auth required, `project_id` scoped)*
Register an additional safe CLI runtime definition (`key`, `name`, `binary_name`, `default_model`, `capabilities[]`). Validates binary allowlist / non-shell execution; never stores credentials in this payload.

#### `GET /api/projects/<project_id>/system/runtime-control` *(auth required, `project_id` scoped)*
Returns server `/health`, task runner status, and per-agent start/stop runtime controls for Dashboard Start-Everything Panel.

#### `POST /api/projects/<project_id>/system/agents/<agent_id>/start` & `.../stop` *(auth required, `project_id` scoped)*
#### `POST /api/projects/<project_id>/system/agents/start-all` & `.../stop-all` *(auth required, `project_id` scoped)*
Starts/stops project-scoped agent sessions safely with graceful SIGTERM -> SIGKILL process-group cleanup.

---

## Contract 8: Phase 1 10-Column Task Board & Execution Evidence *(auth required, `project_id` scoped)*

#### `GET /api/projects/<project_id>/tasks` *(auth required, `project_id` scoped)*
Returns full Phase 1 task records strictly scoped to `project_id`, using canonical 10-lane statuses:
`BACKLOG | READY | ASSIGNED | IN_PROGRESS | BLOCKED | REVIEW | QA | FAILED | VERIFIED | DONE`
- **Important Invariant:** `VERIFIED` (automated tests + independent QA checks passed) MUST remain distinct from `DONE` (accepted/merged by Owner).
- **Response `200 OK`:**
```json
{
  "project_id": "my-app",
  "tasks": [
    {
      "task_id": 42,
      "project_id": "my-app",
      "title": "Add auth middleware",
      "status": "VERIFIED",
      "assigned_agent": "claude",
      "files_changed": ["app.py", "tests/test_auth.py"],
      "tests_run": [{ "suite": "pytest tests/test_auth.py", "passed": 6, "failed": 0 }],
      "logs_excerpt": "6 passed in 1.4s",
      "verified_by": "opencode",
      "updated_at": "2026-11-29T09:18:00Z"
    }
  ]
}
```

#### `PATCH /api/projects/<project_id>/tasks/<task_id>/status` *(auth required, `project_id` scoped)*
- **Request JSON:** `{ "project_id": "my-app", "status": "VERIFIED", "assigned_agent": "opencode", "files_changed": [...], "tests_run": [...], "note": "..." }`
- **Rule:** Rejects transition to `VERIFIED` without `tests_run` / verification evidence unless explicitly flagged `owner_override: true`.


---

## Contract 9: MCP Servers & Sandboxed Tools Center *(auth required, `project_id` scoped)*

> **Frontend Already Wired:** `templates/mcp_center.html` & `templates/skills_center.html?tab=mcp` via `static/js/mcp-center.js`.

- **Prerequisite Bugfix:** Fix `core/tool_registry.py` column mismatch on `GET /api/tools` (`19/20` SQL column error) and mount `/mcp-center` route cleanly in `app.py`.
- **`GET /api/mcp/servers?project=<project_id>`:** Returns registered MCP servers `{ servers: [{ server_id, name, description, command, args, enabled, status, health, last_error, port }] }` (redact env secrets).
- **`POST /api/mcp/servers`:** Register/configure MCP server after explicit owner approval (`server_id`, `name`, `command`, `args`, `permissions`, `project_id`).
- **`GET /api/mcp/tools?project=<project_id>`:** Returns `{ tools: [{ tool_id, name, server, description, risk, input_schema, output_schema, enabled, agent_permissions }] }`.
- **`POST /api/mcp/tools/<tool_id>/invoke`:** Execute tool strictly inside workspace containment (`_safe_workspace_path`) + `.env` block + per-agent ACL validation.

---

## Contract 10: Test Center & Observability *(auth required, `project_id` scoped)*

> **Frontend Already Wired:** `templates/test_center.html` & `live_workspace.html?tab=tests` via `static/js/playground-labs.js`.

- **`GET /api/projects/<project_id>/tests/suites`:** Returns discovered test suites (`{ suites: [{ suite_id, path, runner, test_count }] }`).
- **`POST /api/projects/<project_id>/tests/run`:** Launches real test run via PTY/command runner, returning `{ run_id, status: "running", command }`.
- **`GET /api/projects/<project_id>/tests/runs`:** Returns test history (`passed`, `failed`, `errors`, `skipped`, `xfail`, `xpass`, `duration_sec`, `coverage_pct`, `logs`, `exit_code`). Never masks failures.

---

## Contract 11: Cloud & Deployment Center *(auth required, `project_id` scoped)*

> **Frontend Already Wired:** `templates/cloud_center.html` & `settings.html?tab=cloud` via `static/js/cloud-center.js`.

- **`GET /api/projects/<project_id>/cloud/status`:** Returns connected cloud targets (Google Cloud Storage/Run per R15, Cloudflare Workers per `providers/cloudflare.py`) with all credentials strictly masked.
- **`POST /api/projects/<project_id>/cloud/deployments`:** Requests deploy workflow (`owner_confirmed: true` required for paid, production, or public exposure targets; runs pre-deploy secret scan first).

---

## Contract 12: Knowledge Base RAG & Context *(auth required, `project_id` scoped)*

> **Frontend Already Wired:** `templates/repository_center.html#knowledge`.

- **Prerequisite Bugfix:** Fix `core/knowledge_base.py:189` (`knowledge_fts` insert parameter count mismatch: `3` vs `4` columns).
- **`GET /api/kb/search?project=<project_id>&q=<query>`:** Hybrid BM25 + semantic search returning `{ results: [{ document_id, title, chunk_id, snippet, score, source_repo }] }`.
- **`POST /api/projects/<project_id>/kb/index-repo`:** Indexes an approved repository or project workspace files into `knowledge_documents` / `knowledge_fts` strictly as read-only context.

---

## Contract 13: Browser Lab Remote CDP Worker *(auth required, `project_id` scoped)*

> **Frontend Already Wired:** `templates/browser_lab.html` & `live_workspace.html?tab=labs` via `static/js/playground-labs.js`.

- **`GET /api/browser-lab/capabilities`:** Reports honest host status (`local_chromium_available: false` on Termux Android; `remote_cdp_configured: bool`).
- **`POST /api/browser-lab/sessions`:** Launches remote CDP session (`url`, `viewport`, `project_id`); streams real console logs & verified screenshots (`404/503` if unconfigured; never fakes screenshots).

---

## Contract 14: Website & App Inspector *(auth required, `project_id` scoped)*

> **Frontend Already Wired:** `templates/inspector_lab.html` & `live_workspace.html?tab=labs`.

- **`POST /api/inspector/analyze`:** Accepts `{ project, url, reference_product, custom_requirements, tier: "tier1"|"tier2" }`; enforces SSRF/private-IP & public/authorized URL checks; returns `{ observed: {...}, inferences: [...], unknowns: [...], custom_delta: {...} }`.

---

## Standalone Page Routes Needed in `app.py` (Claude Code Ownership)

Until Claude mounts standalone routes, all 6 screens below are already mounted live (`HTTP 200`, zero 404s) inside existing hubs:
- `/git-center` -> `templates/git_center.html` *(live today via `/live-workspace?tab=git`)*
- `/test-center` -> `templates/test_center.html` *(live today via `/live-workspace?tab=tests`)*
- `/mcp-center` -> `templates/mcp_center.html` *(live today via `/skills?tab=mcp`)*
- `/browser-lab` -> `templates/browser_lab.html` *(live today via `/live-workspace?tab=labs`)*
- `/inspector-lab` -> `templates/inspector_lab.html` *(live today via `/live-workspace?tab=labs`)*
- `/cloud-center` -> `templates/cloud_center.html` *(live today via `/settings?tab=cloud`)*


---

## Contract Addendum & Verification Notes (Antigravity Audit 2026-11-29)

1. **`POST /api/live-workspace/task/<task_id>/start` (`app.py:2533`):** Currently returns `{ ok: true, message }` without `execution_id`. Frontend `live_workspace.html` queries `/api/live-workspace/task-executions?project=&limit=10` as a fallback to enable `#coderCancelBtn`; returning `"execution_id"` directly in `/start` response is recommended for Claude Code.
2. **`POST /api/env/decrypt` (`app.py:1735`):** Strictly requires `X-API-Key` header. `templates/env.html` now prompts in-memory for `X-API-Key` during decrypted `.env` export without storing it or reading `/api/settings` (`P0-1`/`P0-9` remain with Claude).
3. **`templates/browser_lab.html`:** Fixed broken `/api/live-workspace/preview/config` reference to real `GET /api/live-workspace/workspace?project=`.
4. **All Remaining Unmatched Frontend `/api/*` Calls (Verified Contract-Pending):**
   - Contract 1: `/api/projects/<id>/councils`, `/api/councils/global`, `.../vote`, `.../owner-approve`
   - Contract 2: `/api/projects/<id>/skills/<name>/policy`
   - Contract 3: `/api/projects/<id>/repositories/<name>`
   - Contract 5: `/api/projects/<id>/git/{diff,secret-scan,push,github-status,stage,commit,branches}`
   - Contract 7: `/api/projects/<id>/cli-agents/register`, `/api/projects/<id>/system/{runtime-control,agents/<action>}`
   - Contract 9: `/api/mcp/servers`, `/api/mcp/tools` (+ `GET /api/tools` SQL column fix in `core/tool_registry.py`)
   - Contract 11: `/api/projects/<id>/cloud/status`
   - Contract 12: `/api/kb/search` (+ `core/knowledge_base.py:189` `knowledge_fts` fix)
   - Contract 14: `/api/inspector/analyze`
