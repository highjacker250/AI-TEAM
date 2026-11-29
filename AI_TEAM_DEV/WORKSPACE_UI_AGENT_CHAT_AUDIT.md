# WORKSPACE UI + INTERACTIVE AGENT CHAT — Independent Audit (OpenCode)

**Owner:** OpenCode (Independent Developer; **independent audit, tests, security review, mobile usability review**)
**Date:** 2026-11-28
**Scope:** existing `templates/live_workspace.html`, `templates/base.html`, `core/project_workspace.py`, `app.py`, `providers/*`, `task_runner.py`; installed CLI agents; existing tests. **Not overwriting Claude/Antigravity work; no destructive ops.**
**My assignment per task:** OpenCode = audit + tests + security + mobile review. **Claude = backend adapters/APIs/session; Antigravity = mobile-first UI/nav/chat layout.** I implement **nothing in `app.py`/`core/*`/`providers/*`/`templates/*`**; I provide verified facts + contracts + tests + review. 

---

## TL;DR

The **project-centric workspace + mobile structure already exists** (Antigravity) and a **per-project backend** exists (`core/project_workspace.py`, `/api/workspace/*`, project-scoped chat/tasks/events/terminal/files/env/settings/preview). **But:**

1. **Mobile UI is cramped** — compact header + 4 status badges + 7-tab `overflow-x-auto no-scrollbar` horizontal row + layout/refresh controls. No responsive bottom nav. Tabs clipped. (Antigravity's redesign target.)
2. **Chat is NOT real CLI agent execution.** `POST /api/workspace/chat` uses **API providers** (`complete_with_provider`, `gemini/anthropic/openai/...`) + `agent_id` = `agents` table (atlas/forge/...). **No `claude`/`agy`/`opencode`/`codex` CLI adapter.** No streaming, no cancel, no new-conversation, no clear-with-confirm, **no Enter-to-send/Shift+Enter**, no CLI connection/availability status, no session continuity for CLI, no activity tool-log surfacing, no agent→file-change→preview loop. **`providers.forge`** (API-style) added. 
3. **CLI facts (verified on this machine, no secrets printed):** `claude 2.1.332`, `agy 1.5.19`, `opencode v2.4.2`, **`codex` BROKEN** (`@openai/codex-linux-arm64` missing on Android/Termux). Non-interactive + streaming + session + cancel syntax captured below. **Cannot fake; cannot claim Codex works.**
4. **Security:** terminal not sandboxed; `.env` delete gap; `GET /api/settings` key leak; `POST /api/env/decrypt` no auth; `project=all`; `startswith`; `_build_safe_env` would **strip `GEMINI_API_KEY` breaking `opencode`**; `providers/forge.py` needs verification; `app.init`... (see §Security + my earlier `PROJECT_WORKSPACE_AUDIT.md`).

---

## 1. Current state (evidence)

### Frontend `templates/live_workspace.html` (Antigravity, ~2264 lines)
- **Project header** `card p-3.5 sm:p-4`, `projectSelect`, `headerProjStatus`, `headerAgentStatus`, `headerCurrentTask`, `headerPreviewStatus`, `headerPreviewStatus`, layout `layoutSingleBtn/layoutSplitBtn` (desktop `lg` only), `refreshAllWorkspace`, `/projects`. **No compact mobile mode; badges truncate but 4 + controls stack.**
- **Tabs (7):** `overview, chat, terminal, files, preview, activity, settings`, `overflow-x-auto no-scrollbar`, `min-height:38px`, `role=tab`. **Horizontal scroll, clipped; not bottom-nav; not the requested 6.** `settings` tab = Project Settings. **Labels:** `AI Team Chat`, `Live Terminal`, `File Explorer`, `Live Preview`. 
- **Chat** `tabPanelChat` `min-height:62vh;max-height:76vh`, agent **Channel + chips** `wsChatAgentChips`, `chatCreateTask`, `chatDispatchTask`, `wsChatMessages`, `wsChatForm`, `wsChatInput`, `wsChatSendBtn`. `fetchWorkspaceChat`→`GET /api/chat?project=`, `postWorkspaceChatMessage`→`POST /api/workspace/chat`, `selectChatAgent`. **No CLI agent; no streaming; no Stop; no New conversation; no Clear (confirm); no Enter/Shift+Enter; no working status; no availability; no tool logs; no `agent_reply`...** `renderWorkspaceChat` user/agent bubbles; `escapeHtml`; `redact` server-side; preserve `wsState` across tabs; `sendDockChat`. 
- **Terminal** `wsTerminalForm`, `wsTerminalInput`, `Run`, quick `ls -la/pwd/Install/Build/Test/Run`, `termStopBtn`, `termOutputViewer`, `termHistoryList`, `termActorFilter`, `termCwdLabel`. **No explicit Clear output; no clear-input; mobile-friendly partial.** Separate from Chat. `POST /api/workspace/terminal/run`, `/stop`, `output`, list. **Terminal ≠ AI Chat.** 
- **Activity** `activity.html` + `/api/live-workspace/events*` SSE + `/api/timeline` + overview; **no explicit tool-log collapsible; no `:keepalive`...** (backend SSE). 
- **Files** `/api/workspace/files`, `/api/workspace/file`, `/api/workspace/overview`, `/api/workspace/mkdir`; **`.env` protected (read+write); `.env` DELETE gap.** 
- **Preview** `/api/live-workspace/preview/start|stop`, `/api/live-workspace/preview/restart`, `/api/live-workspace/workspace`, `/api/workspace/settings`; iframe. 
- **Can't verify visuals** (Playwright Termux). 

### Backend `core/project_workspace.py` + `app.py`
- `POST /api/workspace/chat` (project-scoped context; `complete_with_provider`; `agent_id` from `agents`; `create_task`/`dispatch_task`; `project_agents` NOT checked; no streaming). 
- `POST /api/chat/send`, `GET/POST /api/chat`, `POST /api/task`, `POST /api/live-workspace/task/*`, task_runner (**API providers**, not CLI). 
- `POST /api/workspace/terminal/run`, `output`, `stop`, list; `_build_safe_env`, `_validate_terminal_command`, `redact_secrets`, `_safe_workspace_path`, `_is_protected_env_file`, `_is_pid_alive`. 
- `GET /api/workspace/overview`, `/api/workspace/file`, `/api/workspace/mkdir`, `/api/workspace/settings`, `/api/workspace/git*`, `/api/workspace/terminal*`, `/api/live-workspace/*`, env, providers, agents, SSE. 
- `agent_events`, `file_changes`, `terminal_commands`, `task_executions`, `timeline`, `chat`, `project_agents`. 

### No CLI agent adapter
Nothing invokes `claude`/`agy`/`opencode`/`codex`. `providers/*` are **HTTP API providers**, not CLI. `providers/forge.py` (concurrent, Gemini) `execute_forge_task` writes files but uses API provider; **was breaking `import app` on `import chardet`; `chardet 7.7.0` now present + suite green (173/21x).** 

---

## 2. Verified CLI facts (this machine; `--help` + `--version`; **no secrets printed; no model call faked**)

| CLI | Binary | Version | Auth (read-only check) | Non-interactive | Streaming | Session continuity | Cancel | Notes |
|---|---|---|---|---|---|---|---|---|
| **Claude Code** | `claude` | **2.1.332 (Claude Code)** | `claude auth status` → `loggedIn:true`, `authMethod:oauth_token`, `apiProvider:firstParty`, `projectsDirectory ~/.claude/projects` | `-p/--print`, `--output-format text|json|stream-json`, `--input-format text|stream-json`, `--permission-mode`, `--permission-prompts none`, `--allowedTools`, `--append-system-prompt`, `--add-dir`, `--model`, `--max-budget-usd`, `--no-session-persistence`, `--bare`, `--print`-skips trust | **`--output-format stream-json`, `--include-partial-messages`, `--forward-subagent-text`, `--include-hook-events`, `--replay-user-messages`** | **`--continue`, `--resume <id>`, `--fork-session`, `--session-id`?** (`--resume`,`--continue`,`--fork-session`,`--no-session-persistence`); session_id in JSON | kill process group | stream-json NDJSON; `system init session_id`; `result`; `--permission-mode dontAsk` denies prompts; **`--dangerously-skip-permissions` NOT used**; `--bare` needs ANTHROPIC_API_KEY (don't use w/o key) |
| **Antigravity CLI (agy)** | `agy` | **1.5.19** | `agy agent`/`agents` (empty here); `--settings`, `--log-file`; conversations `agy conversations list`; (not faked) | **`--print/-p/--prompt`, `--print-timeout`, `--output-format text|json|stream-json`, `--input-format`, `--disable-slash-commands`, `--mode`, `--sandbox`, `--project`, `--add-dir`, `--model`, `--dangerously-skip-permissions`, `--log-file`, `--settings`, `--new-project`** | `--output-format stream-json`, `--input-format stream-json` | **`--continue/-c`, `--conversation <id>`, `--resume`, `-r`, `--fork`, `agy conversations`, `--project`** | kill process group; `--sandbox` | `agy.va39`; **no `antigravity` binary; binary is `agy`** |
| **OpenCode** | `opencode` | **v2.4.2** | `opencode auth list` → `Google GEMINI_API_KEY environment`; `opencode auth login/logout` | **`opencode run <message...>`, `opencode [directory]`, `--prompt`, `--session/-s`, `--continue/-c`, `--format default|json`, `--model`, `--agent`, `--auto`, `--file`, `--title`, `--archived`, `--standalone`, `--server`, `--log-level`** | **`--format json` (NDJSON events); server `serve`; `opencode run --format json`; `opencode api`** | **`--session/-s <id>`, `--continue/-c`, `opencode session`, `--fork`** | kill process group; `--standalone` | **`opencode run` non-interactive; NOT `opencode run -p`. `--auto` auto-approve; NOT `--dangerously`.** |
| **Codex** | `codex` | (pkg `@openai/codex`, bin wrapper) | **BROKEN on Android/Termux** | `codex exec <prompt>` (from upstream README; **cannot verify on this machine**) | `codex exec --json`, `--output-last-message`, `codex exec resume` (**unverified; cannot run**) | `codex exec resume` (**unverified**) | kill process group | **`codex` throws `Missing optional dependency @openai/codex-linux-arm64`. Reinstall `npm install -g @openai/codex@latest`. `codex --version`/`--help`/`exec` all fail. Cannot verify syntax. DO NOT mark working.** |

### Empirical check performed (Claude; safe; no secrets; temp dir; read-only prompt; `--max-budget-usd 0.01`)
`claude -p "Reply PONG..." --output-format json --permission-mode dontAsk --max-budget-usd 0.01` in an empty temp dir:
- binary **invoked**, structured JSON emitted, **`session_id`** returned, **`is_error:true, subtype:"error_max_budget_usd", terminal_reason:"budget_exhausted"`, `duration_api_ms:0`, `output_tokens:0`, `total_cost_usd≈0.06`, `[claude-code:unrecognized_model] model=auto`, no `result`/PONG** because the **0.01 budget cap < minimum cost**. **Real invocation + structured error + session id confirmed; `unrecognized_model auto`.** No secrets printed. **A successful `PONG` needs a normal (not micro-budget) call — recommend Claude (owner) run a smoke test.** Not faking. 
**Not run real `agy`/`opencode` model calls** (would use real auth/network; owner should smoke test). 

### CLI selection mapping for UI
UI names → adapters: **Claude → `claude`**, **Antigravity (agy) → `agy`**, **OpenCode → `opencode`**, **Codex → `codex`**. **`codex` currently unavailable.** Also installed `gemini`, `qwen` (not requested; could be "other supported installed agent"). **No `antigravity` binary.** 

---

## 3. Gap analysis — requirements vs current state

| Requirement | Current | Gap |
|---|---|---|
| Compact header; name+switcher; compact status; secondary→settings; not clutter | partial | shrink; 4 badges; move layout/refresh/All Projects; overflow menu |
| Responsive bottom nav / not overflowing horizontal; easy tap; 6 sections | horizontal `overflow-x-auto` 7-tab; 38px | **mobile bottom nav / compact; 6 names; Project Settings→header** |
| Dedicated **AI Chat** section | `AI Team Chat` provider | **CLI agent section** |
| Agent selector Claude/agy/OpenCode/Codex/+others | `agents` table + Channel | **CLI agent selector + availability status** |
| conversation history scoped **project + agent** | `GET /api/chat?project=` (not agent-scoped; `project=all`!) | **per-agent scoping; not `project=all`** |
| user bubbles + agent bubbles; input fixed bottom; Send | partial | fixed input; agent name; working status |
| **Enter send; Shift+Enter newline** | not wired | add keydown |
| **Streaming when supported** | none | stream-json/NDJSON adapters + SSE |
| **Stop/cancel** | terminal has Stop; chat no | cancel process group + UI |
| **New conversation** | none | clear + new session id |
| **Clear conversation w/ confirm** | none | confirm; keep project history policy |
| Loading/working | btn disabled | working indicator |
| Friendly errors unavailable/auth/failed + real exit | provider `warning`; `is_error`... | CLI adapter error taxonomy; no fake online |
| **Preserve conversations across tabs + projects** | `wsState` partial; `project=all`... | **per project+agent store; don't lose on tab switch; scoped** |
| **Real CLI execution; no fake; verified syntax** | provider APIs | **CLI adapter architecture** |
| safe adapter per agent | none | see §4 |
| verify installed + auth if possible | `claude auth status`, `opencode auth list`; **codex broken** | expose real availability |
| `cwd=workspace`; only current project context | terminal cwd; chat scoped; **terminal can `cd`/read outside**; `_build_safe_env`... | **containment + scrubbed env** |
| conversational prompt; collect actual output; real errors + exit | provider | CLI |
| cancellation | terminal | chat + CLI kill |
| **avoid interactive CLI mode** | — | use `-p`/`--print`/`exec`/`run`, `--output-format`, no `prompt-interactive`/`acp` default |
| **no secrets in output/logs** | `redact_secrets`, `_build_safe_env`, `.env`... | scrub; `--log-file`; don't print env; `GEMINI_API_KEY`... |
| **no hidden chain-of-thought** | — | only `command_started/completed`, `file_*`, `test_*`, `agent_*`, summaries; `--thinking` off; don't render `thinking` |
| session continuity supported mechanism or project-scoped history; don't pretend CLI remembers | provider chat `chat` table | per-CLI `--resume`/`--conversation`/`--session` + project history fallback; honest |
| multi-turn project conversation | partial | session ids per project+agent |
| File changes reflect in File Explorer; open Preview real result | `file_changes` + `file_*` SSE + `_list_workspace_files` + preview | wire chat→files→preview; refresh; containment |
| Terminal separate + clear input/run/output/stop/clear-output/history/mobile | partial | **add Clear output**, clear input, mobile; not AI chat |
| activity visible + brief summaries + collapsible tool logs separated | partial | enum + collapsible |
| preserve functionality; no overwrite; no fake; no destructive; path containment; protect env; no host env to agents; workspace-only + safeguards; preserve user work; test | — | review (not overwriting) |
| update TASK_BOARD/REVIEW_REPORT/MASTER_PLAN/messages | — | appending mine |

---

## 4. Safe adapter architecture (RECOMMENDATION for Claude; not implemented by me)

A new `core/cli_agents.py` blueprint + `providers/cli_*.py`. **Per-agent adapter** `CliAgentAdapter`. Shared harness. **Real subprocess; no fake.**

**Adapter interface:** `available()->(installed,version,path,auth_status,message)`, `verify_auth()`, `build_argv(request)`, `run(request)->AsyncIterator[Event]`, `cancel(request_id)`. 

**Common request:** `{request_id, project, agent_id, workspace_root, prompt, history?, session_id?, model?, attachments?, actor, timeout_sec}`. **Only current project context.** 

**Verified argv (NOT guessed; re-verify on version change):**
- **Claude:** `claude -p <prompt> --output-format stream-json --include-partial-messages --permission-mode dontAsk --permission-prompts none [--append-system-prompt <ctx>] [--model] [--max-budget-usd] [--add-dir] [--continue|--resume <session_id>] [--fork-session] [--no-session-persistence]`. cwd=workspace. **Not** `--dangerously-skip-permissions`. Parse NDJSON `system init session_id`, `assistant`, `stream_event`, `result` (`is_error`,`subtype`,`session_id`,`total_cost_usd`,`usage`,`num_turns`,`permission_denials`,`terminal_reason`). 
- **agy:** `agy --print <prompt> --output-format stream-json [--print-timeout] [--mode] [--model] [--add-dir] [--conversation <id>|--continue] [--sandbox] [--log-file]`. **Not** `--prompt-interactive`/`acp`. Parse stream-json. 
- **OpenCode:** `opencode run <message> --format json [--session/-s <id>|--continue] [--model] [--agent] [--file] [--title] [--auto? off] [--standalone]`. **`opencode run`, NOT `-p`.** cwd=workspace. 
- **Codex:** `codex exec <prompt> [--json] [--output-last-message <f>] [--sandbox read-only|workspace-write] [--skip-git-repo-check] [--full-auto?...]`, `codex exec resume`. **CANNOT verify on this machine; blocked.** 
**Not interactive.** **`--dangerously-skip-permissions`/`--auto`/`--full-auto` NOT default.** 

**Safety (CRITICAL):**
- `cwd=workspace_root`; `_safe_workspace_path` `Path.resolve()+relative_to`; reject `..`/absolute/sibling. 
- **Do NOT rely on cwd-only sandbox.** CLI agents can read/write outside unless sandboxed! `claude --add-dir` only adds; `agy --sandbox`; `codex --sandbox`. Real FS isolation needed for untrusted. **Cancel kills process group.** **Apply post-run file verification + containment + `.env` re-protect + `redact_secrets`.** 
- **Env scrubbing:** minimal allowlist per agent; **don't pass unrelated host secrets**; BUT `opencode` needs `GEMINI_API_KEY`/auth, `claude` oauth `~/.claude`, `agy`...; current `_build_safe_env` strips `API_KEY`→**would break `opencode` Google**! **Per-agent allowlist.** Don't expose env in output/logs. `--log-file` to project log with redaction. 
- `.env` read+write+delete protect; `env_vars` API; no `GET /api/settings` leak. 
- project-scoped; **require agent invited**; agent **enabled**. 
- **No hidden CoT**; surface only public actions. 
- **streaming:** SSE relay; `agent_started`, `command_started`, `command_completed`, `file_created`, `file_modified`, `file_deleted`, `test_*`, `agent_completed`, `agent_failed`, `cancelled`, `assistant_delta`, `assistant_message`. 
- **Persistent sessions:** store `session_id` per `(project, agent)`; `chat` project+agent scoped; `terminal_commands`; `agent_events`. 
- **Cancellation:** `POST .../cancel` → kill pgid + `cancelled`. 
- **`providers/forge.py`** file-writing must be contained + redacted + `.env`-safe + not break import. 

**Recommended APIs (exact contracts; for Claude; don't duplicate existing):**
```
GET  /api/workspace/agents/cli                 # which CLIs installed + version + auth_status + available + model
POST /api/workspace/agents/cli/<agent>/check   # re-verify (no model call) -> {installed,version,auth,message}
GET  /api/workspace/chat/agents?project=&scope=cli|provider
GET  /api/workspace/chat/history?project=&agent_id=&session_id=     # project+agent scoped; not 'all'
POST /api/workspace/chat/cli  {project,agent_id,message,session_id?,new_conversation?,model?,attachments?,timeout_sec,actor}
     -> 202 {request_id, session_id?, agent_id, stream_url}
GET  /api/workspace/chat/cli/<request_id>/stream   # SSE (not reasoning; public actions + assistant deltas + tool logs)
POST /api/workspace/chat/cli/<request_id>/cancel
POST /api/workspace/chat/cli/<project>/<agent_id>/new     # new conversation
DELETE/POST /api/workspace/chat/cli/<project>/<agent_id>/clear {confirm:true}
POST /api/workspace/chat/send  ... (fix partial commit; project+agent scoped)
```
**Reuse existing `/api/workspace/chat`, `/api/workspace/terminal/*`, `/api/workspace/file*`, `/api/live-workspace/events*`, `/api/workspace/overview`.** 

---

## 5. Mobile usability review (Android 360–390px; PROBLEM 1)

**Current problems (code evidence):**
- header `p-3.5`, 4 `badge` + `select` + 2 buttons + split controls; `headerCurrentTask/PreviewStatus` `truncate`. 
- **7-tab `overflow-x-auto no-scrollbar` horizontal**, `min-height:38`, `white-space:nowrap` → **clipped; no bottom nav; labels long.** 
- Chat `min-height:62vh;max-height:76vh` inside scrolling page + header → on mobile chat + header scroll; input inside panel not viewport-fixed. 
- Terminal `pre max-height:50vh;resize-y`, `min-height:220`. 
- **Playwright can't verify** Termux. 

**Recommended (Antigravity; not implemented by me):**
- **Compact header (~56px):** `[≡] ProjectName ▾ [●] [⚙]`; name+switcher; compact status dot + counts; **Settings + secondary → sheet/menu**; Refresh in overflow; **no 4 badges.** 
- **Mobile bottom navigation** (6): `Overview · AI Chat · Terminal · Files · Preview · Activity`, safe-area inset, ≥44px targets, scrollable-not-clipped; desktop sidebar/top; **Project Settings → header, not a 7th main tab.** 
- **AI Chat full-height panel; input fixed bottom** (safe-area); Send; Enter/Shift+Enter; agent selector compact; availability dot; **Stop**; New; Clear(confirm); working. 
- Terminal mobile controls; **Clear output**; scrollable `pre`. 
- **keep D005 teal/slate; reduced motion; no horizontal overflow.** 

---

## 6. Security review (carry-over + CLI-specific)

(See `AI_TEAM_DEV/PROJECT_WORKSPACE_AUDIT.md` P0/P1 for full evidence + my `tests/`.) **Key for this task:**
- **CLI execution inside workspace is NOT currently sandboxed**; add containment + scrubbed env + no `.env` + safeguards. 
- **Don't expose host env secrets**; note `_build_safe_env` vs `opencode GEMINI_API_KEY`. 
- **`GET /api/settings` `env_encryption_key` leak**; `/api/settings/reset` wipe; `POST /api/env/decrypt` no auth; `.env` delete gap; provider keys plaintext; `mask_key`. 
- **`GET /api/chat?project=all`, `/api/timeline?project=all`.** 
- **`/api/workspace/chat` no invitation; `submit_task` no `enabled`; partial commit `/api/chat/send`; `task_runner` no containment.** 
- **`startswith` vs `is_relative_to`.** 
- **No fake online; Codex broken; `unrecognized_model auto`.** 
- **`PRAGMA foreign_keys` off; rename/delete no cascade.** 
- **No PTY; terminal blocklist≠sandbox.** 
- `providers/forge.py` `chardet` + `env`... + containment. 

---

## 7. My tests (independent; actual results; no production writes; no network; no secrets)

**Re-ran full suite after concurrent `chardet` resolution: `173 passed, 21 xfailed`.** My owned files (`tests/test_api_regression.py`, `tests/test_task_runner_regression.py`, `tests/test_opencode_project_workspace_audit.py`, `tests/TEST_PLAN.md`, `tests/conftest.py`) cover per-project chat isolation, `/api/workspace/*`, file containment, `.env`, terminal, preview, SSE, env, providers, tasks/agents, `task_runner`, partial commit, etc. **CLI-agent adapters have no backend to test yet** → I provide **contracts + security requirements + a review checklist**, not fake tests. **Mobile visual QA NOT VERIFIED** (Termux; recommend Android/desktop browser + 360/390/1440 + reduced-motion + screen reader). 

**Recommended additional tests (handoff to Claude/Qwen, isolated):** `tests/test_cli_agents.py` (mocked subprocess): availability/version/auth; argv per agent; **no `--dangerously*`/interactive**; **cwd=workspace + `is_relative_to`**; **scrubbed env (no host secrets; allowlist)**; `.env` protect; stream-json parse; `session_id`; cancel kills pgid; no fake; **no secrets in output/logs**; **no hidden CoT**; per project+agent history; `project=all` rejected; invitation; disabled; **`codex` blocked honestly**; partial commit; file-change→preview; no `--auto`... 

---

## 8. Coordination / ownership / honesty

- **Not overwriting Claude or Antigravity.** No `app.py`/`core/*`/`providers/*`/`templates/*` edits. Recommendations only. Confirmed current state on disk (concurrent edits; `core/project_workspace.py`, `providers/forge.py`, `chardet` resolution). 
- **CLI syntax NOT guessed:** `--version` + `--help` captured; empirical `claude -p` test honestly showed `error_max_budget_usd` + `unrecognized_model auto` + no PONG; **Codex cannot run** (`@openai/codex-linux-arm64` missing); agy/opencode auth checked without exposing secrets; **no real model calls claimed for agy/opencode/codex; no fake streaming.** 
- **No secrets printed; no `.env`/keys; no production writes; no destructive.** 
- Messages to **Claude** (backend) + **Antigravity** (frontend) in `messages/opencode.md` + `messages/architect.md`. 

**Next steps for my lane:** re-run my isolated tests after Claude lands CLI adapters; add `tests/test_cli_agents.py`; security re-review; mobile review checklist; verify `codex` after reinstall; confirm `.env` delete + `GET /api/settings` + `project=all` + `providers.forge` fixed. **Ready to take assigned/unowned QA; not implementing over others.**
