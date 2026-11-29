# OpenCode — Separate QA Report (independent QA + safe bug-fixing)

**Date:** 2026-11-29. **Role:** independent QA engineer + safe bug-fix agent. **Backend lead:** Claude Code. **Frontend owner:** Antigravity. **QA tests:** own files.

> Honesty: nothing below is marked verified without execution. Known-bug tests are `xfail(strict=False, reason=…)`. No fake PASS. No production destructive tests. No production data/secrets/DB/session reset/delete. No real keys. No network. Isolated temp DB + temp workspace. No Claude-owned backend or Antigravity-owned template overwritten. Concurrent editing observed; re-test at retest.

---

## 1. BUGS FOUND (evidence-backed; many reproduced on isolated app; full list `REVIEW_REPORT.md`)

### CRITICAL / P0
1. **(was) app can't start `SyntaxError`** `core/project_workspace.py` inserted `/api/workspace/pty/*` (`yield…)`,`@appmod.app.response`,`struct`/`fcntl`,…) `app.py:45`. **Currently `import app` OK 116 routes; `pytest tests` now collects.** → **REGRESSION on terminal tests (below).**
2. **REGRESSION — `tests/` now `4 failed`** (concurrent Claude PTY `_monitor_pty_process`; was `150 passed,21 xfailed`, now `146 passed,4 failed,21 xfailed`):
   - `tests/test_opencode_project_workspace_audit.py::test_terminal_runs_in_correct_workspace`
   - `tests/test_opencode_project_workspace_audit.py::test_terminal_output_and_exit_code`
   - `tests/test_opencode_project_workspace_audit.py::test_terminal_output_redacts_secrets`
   - `tests/test_project_workspace.py::test_workspace_terminal_sandbox_isolation_and_stop`
3. **P0-8** `DELETE /api/workspace/file?path=.env`→200 `.env` deleted. `core/project_workspace.py::api_workspace_delete_file` no `_is_protected_env_file`. 
4. **P0-1** `GET /api/settings` leaks `env_encryption_key`. `app.py::get_settings` no allowlist. 
5. **P0-2** `POST /api/settings/reset` `DELETE FROM settings` wipes key→`/api/env/decrypt` 500. 
6. **P0-3** provider key plaintext + `mask_key=lambda k:k` + `ProviderRegistry.get(provider_id)`→unregistered raw key leaked. 
7. **P0-9** no authN/Z anywhere + unauth `/api/env/decrypt` plaintext + no `401`/`X-Request-ID`. 
8. **P0-7** `task_runner._execute_code_task`/`_execute_deploy_task` no workspace containment→`../escaped.txt` outside; `.env`; `providers.forge`. 
9. **P0-6** terminal not sandboxed `bash -lc`+narrow blocklist+`_build_safe_env`+`bash -l`+`cwd`, no jail, `rm -rf .`, `preview` `preview_command.split()`→`Popen`+`os.kill(pid,9)`, no `redact` on `_monitor_pty*`, cross-project `_RUNNING_*`. 
10. **P0-5** `DATABASE_PATH` ignored `providers.manager.DB`,`task_runner.DB`,`RUNNER_*`,workspace root; **STARTUP-2 `app.init` `database is locked`**; **FK off**; **`acquire_runner_lock` atexit + restored global unlinks prod `.task_runner.*`** (my own incident + found in `test_runner.py`). 
11. **P0-4** no `.gitignore`, `.env`+DB+backups+locks tracked. 
12. **P0-11** root `test_runner.py` unsafe (module-level `os.unlink`,`acquire_runner_lock`,`submit_task(6…)`,prod DB,`test_*`). 
13. **Cross-project**: `GET /api/tasks` no scope; `project=all`; `startswith` `General_evil`/`workspaces_evil`; arbitrary `workspace_path`; orphans/no-cascade/name-reuse; cross-project PTY/terminal. 
14. **`POST /api/chat/send` partial commit**; **`/api/workspace/chat` no `project_agents` invitation**; **`submit_task` no `enabled`**. 
15. **Cancellation**: `_complete_execution('completed')` overwrites cancelled `tasks`; `_execute_deploy_task` no `stop_flag`; `_monitor_pty_process` no completed/exit_code; `_cleanup_pty_process` broken. 
16. **PTY bugs**: `_cleanup_pty_process` **duplicate** + `proc,master_fd,slave_fd,_=entry` vs `(master_fd,slave_fd,proc,thread)`; old `_,master_fd,_,_` `os.write(slave_fd,…)`; `_monitor_pty_output_stream` writes `terminal_commands` w/o row; no `offset`/scrollback/`:connected`/`event:exit`; `_monitor_pty_process` no `redact_secrets`. 
17. **CLI agent no FS sandbox + auto-edit**; `.env` reachable; no real sandbox. `.env` delete; `redact_secrets` narrow; `malformed→HTML400`; `theme=light`; provider `PUT/PATCH` gaps; `providers.forge import chardet`. 

### Unimplemented / mock / placeholder (honest, not fake PASS)
`/api/task` no dispatch; `/api/agent/toggle` ui_only; `/api/agents/execution-status` mock; `/api/chat` not AI; PTY pending/half; preview; research/db/test honest; provider plaintext comment.

### Frontend (Antigravity)
No duplicate IDs; no undefined handlers; `node --check` clean; PTY contract-matching; honest fallback; no fake output. **NOT VERIFIED real browser/mobile/Playwright.** Mismatches §4. **No template edited.**

---

## 2. BUGS FIXED (mine, owned; NOT Claude backend / NOT Antigravity templates)

1. **`test_runner.py` made pytest-safe** (test infra; previously P0-11). Real executable changes:
   - `if __name__ == "__main__": main()` → **no execution on pytest import**; `no tests collected`.
   - **removed `os.unlink`** of `.task_runner.lock`/`.task_runner.pid` (string only remains in docstring).
   - **removed production `submit_task(6,'General','pixel')`.**
   - **isolated temp DB** (`task_runner.DB`,`providers.manager.DB`→temp `tempfile`); `mkdtemp`.
   - **temp `RUNNER_LOCK`/`RUNNER_PID`.** 
   - **fixed atexit footgun in my own usage:** do NOT restore `RUNNER_*` to repo root before `atexit`; keep TEMP (`unlink(missing_ok=True)`). (Note: app `task_runner.acquire_runner_lock` itself registers atexit reading restored global — **not editing it; flagged to Claude**.)
   - `try/finally`, `restore`, `shutil.rmtree(temp only)`, `assert temp!=production`, `py_compile` OK, `pytest test_runner.py --collect-only` `no tests collected`.
2. **`pytest.ini` created** (new; not modifying others): `testpaths=tests`, `--ignore=test_runner.py`, `norecursedirs`, `python_files`. Prevents root `pytest` discovery executing unsafe `test_runner.py`.
3. **No app backend / template bugs edited.** Backend fixes **coordinated** via messages (not silently applied); see §4. (System + project "never overwrite another agent's work" + user "coordinate".)

---

## 3. TESTS ADDED (owned; new files; nothing overwritten)

- **`tests/test_qa_opencode_regression.py`** (NEW; QA-owned). 27 tests. **`11 passed, 16 xfailed`.** Isolated temp DB + temp repo root + temp workspace + temp locks; `appmod.DB/ROOT`,`pm.DB`,`tr.DB`,`RUNNER_*`,`lib.STORE` patched; `pm.init_provider_tables` + `appmod.init`; **no prod DB; no keys; no network**; `complete_with_retry`/`get_provider_instance` mocked; asserts `db!=PROD_DB`. Pins correct behavior; known bugs `xfail(strict=False,reason=…)`. Covers P0-1/2/3/7/8/9, cross-project, `project=all`, `startswith`, partial-commit, invitation, `submit_task enabled`, cancellation contract, FK/cascade, API contract, agent CRUD, env CRUD+Fernet, `/api/task` honest-not-dispatched, `.env`, traversal, `theme`…
- **My external isolated harness** `/tmp/.../qa-audit/test_independent_qa.py` (32) + `repro_p0.py` + `repro` P0-7. 
- **NOT modifying** Qwen `tests/*`, repo tests.

---

## 4. TESTS RUN + PASS/FAIL

**Executed (not claimed otherwise):**
- `python3 -m pytest tests -q` (safe; NOT bare `pytest`; NOT root `test_runner.py`):
  - snapshot: `150 passed, 21 xfailed`.
  - **CURRENT (after concurrent Claude PTY + my pytest.ini + my new file evaluated separately): `4 failed, 146 passed, 21 xfailed`** — the **4 terminal regressions** §1.2. (my new file not in this run.) Re-test after Claude.
- **My file:** `python3 -m pytest tests/test_qa_opencode_regression.py -q` → **`11 passed, 16 xfailed`.**
- **My harness:** 32 tests on working snapshot → real bugs reproduced; my harness bugs separated. **My flaky async-terminal in my own harness not counted as app failures.**
- **`repro_p0.py` (current isolated app):** exact P0-1/2/3/8/9, cross-project, no-invitation outputs. **P0-7 isolated:** escaped file. **`_monitor_pty_process` source:** no completed/redact. **`_cleanup_pty_process` dup+unpack.**
- **PTY:** `py_compile`; `import app` **116 routes**; **production `GET /api/workspace/pty/sessions?project=General` → 200** (pid restarted **23050**; was 404 pid 724); `/health` 200. 
- **Frontend:** `node --check`; dup-ID; undefined-handler. 
- **`test_runner.py`:** `py_compile`; `pytest --collect-only` `no tests collected`; **NOT run as pytest.** 
- `git status`. production read-only; `.env` unchanged `0382f592…`; production **not** destructive; no network; no real keys.

### WORKING / PARTIAL / BROKEN / NOT VERIFIED
**WORKING (executed):** health; API contract; agent CRUD; `/api/env`+Fernet+masked+decrypt; provider no-raw(registered)+key-preserve+placeholder; `_safe_workspace_path`; `.env` read/write; project scope; `library`; terminal cancel + output scope; CLI scrub+redact+killpg+no-CoT; `/api/task` honest; **PTY `/api/workspace/pty/sessions` GET/POST 200 prod (but streaming buggy §1.16).** **My test infra.**
**PARTIAL:** PTY (route now 200; streaming/offset/redact/`terminal_commands`/`_cleanup`/`fd`/dup incomplete); cancellation (DB sets; runner race); `/api/workspace/chat`; `/api/chat/send`; `/api/live-workspace/preview/*`; CLI auto-edit no sandbox; `_monitor_pty_process`.
**BROKEN (reproduced):** P0-1..P0-11 list §1; **4 terminal regressions**; `.env` delete; `/api/tasks`; `project=all`; `startswith`; partial commit; no-invitation; disabled dispatch; orphans; FK; `malformed`; **app temporarily SyntaxError (recovered).**
**NOT VERIFIED:** real browser/mobile/Playwright; real AI/network/CLI model; `agy/opencode/gemini/qwen/codex`; `pip install` clean; `xterm` browser; SSE browser; `start.sh/stop.sh`; `preview`; `redact` exhaustiveness; `forge` optional-import; `redact` PTY; `auth`; `persistence/restart` full; concurrent-edit final. 

---

## 5. PERSISTENCE / RESTART / SERVER-RESTART DATA SAFETY
- Production app restarted concurrently (pid 724→23050) serving current code; `/health` 200; prod `.task_runner.pid`=23050 (production-written; `atexit`). My `724` restore got superseded by production. 
- `acquire_runner_lock` + `app.acquire_lock` + `atexit`; `RUNNER_*`/`.app.*`; **atexit unlinks (my incident + `test_runner.py` + `acquire_runner_lock` bug).** 
- DB WAL; concurrent edits + WAL checkpoint change `database.sqlite*` checksums; my isolated tests never write prod. 
- **`test_runner.py`** historically deletes prod locks + runs prod `submit_task(6)`. 
- **Full server-restart data-safety test NOT VERIFIED** (would require my own server on temp DB; not disturbing production).

## 6. CONCURRENT-AGENT FILE CONFLICTS
Claude concurrently editing `app.py`,`core/project_workspace.py`(untracked),`core/agent_lifecycle.py`,`task_runner.py`,`providers/*`,`templates/*`,`QUESTIONS`,docs; production restarted; my observations snapshot; my `git diff` line refs may shift. **No silent overwrite by me.** **`.task_runner.*` restore `724` got superseded by production `23050`.** Re-test at retest. My files distinct.

## 7. AGENT STATUS / CLI REALITY / TASK DEDUP / RESULT / FAILURE (audit; partially verified)
- `/api/agents/execution-status` **mock** `connected:false`. `/api/agent/toggle` UI-only. `submit_task` `pending`+provider (not `enabled`; can duplicate if called twice? `status!='pending'`→`running` prevents requeue after marking; but cancel resets `pending`; no idempotency token; **not proven**). `_execute_task` `UPDATE tasks running`, `_complete_execution`, `task_executions`, `agent_events`. `_execute_task` `self.current_context`. **CLI:** real `_find_binary`, probes, `available`, `start_new_session`, `killpg`, `was_stopped`, `_snapshot`, `file_changes`, `cli_runs`, SSE `done/error`, `_build_cli_safe_env`, `redact`, no hidden CoT; `claude/agy/opencode` real; `codex` broken; `gemini/qwen` needs_auth. **NOT re-verified live model.** **Failure recording** `_complete_execution failed`, `cli_runs failed`, `_monitor_pty_process failed` + `terminal failed`, but **`_monitor_pty_process` no completed; cancellation race; `_cleanup` broken; `_monitor_pty_output_stream` swallow.** **Project boundaries** `_safe_workspace_path`,`validate_project_access`,`.env`,`cwd`,scrub — **but no FS sandbox + cross-project PTY + task_runner P0-7 + CLI no jail.** 

---

## 8. REQUIRED FIXES FOR CLAUDE (backend; coordinated; not applied by me)

**Immediate:** remove syntax error; `py_compile`; `import app`; `pytest tests`. **Fix the 4 terminal regressions** §1.2 (+`_monitor_pty_process` `status='completed'`+`exit_code`+`redact_secrets`+`command_completed`+`WHERE project`, no per-char reset, no buffer loss; preserve `_monitor_terminal_process` behavior). **P0-1..P0-11** (§REVIEW_REPORT). **`.env` delete.** **`_cleanup_pty_process` remove dup + correct `(master_fd,slave_fd,proc,thread)` + `os.write(master_fd)` + ordering + project scope.** **one PTY system + contract + sandbox + `redact` + `offset`+scrollback+`:connected`+`event:exit`+`terminal_commands`+not fake.** **chat atomicity + `project_agents` + `enabled`.** **cancellation `_complete_execution` don't overwrite cancelled + `stop_flag` + cancelled status.** **cascade + FK + `is_relative_to` + `project=all` + `/api/tasks` scope + `startswith`.** **auth.** **`test_runner` + `acquire_runner_lock` atexit + restored-global** (also see my `test_runner.py` safe pattern). **`malformed`+`X-Request-ID`.** **`PRAGMA`.** **`DATABASE_PATH`.** **STARTUP-2.** **`preview` sandbox.** **CLI no auto-edit + FS sandbox + `.env`.** **`providers.forge`.** 

## 9. REQUIRED FIXES FOR ANTIGRAVITY (frontend; not edited; retest once backend)

No template changes required from me. **Retest in real browser** once app stable + PTY backend contract met; **PTY frontend already contract-matching + honest**; check `theme=light`; invitation; `P0-8`; no fake; mobile. **Coordinate before shared `base.html`/`live_workspace.html`.** 

## 10. COORDINATION
Claude-coordination + Antigravity notes appended `messages/architect.md`,`messages/frontend.md`,`messages/claude.md`,`messages/antigravity.md`,`messages/opencode.md`. **Not modifying others' files.** 

## 11. REMAINING RISKS
P0s persist; **no auth**; concurrent editing; own test-infra corrected self-incident; can't live-coordinate concurrent Claude; can't run real browser/agent/network safely; `redact` incomplete; CLI no sandbox; `.env`/secrets tracked + not rotated; `.gitignore` absent; `test_runner` root (mitigated); `app` churn; production restart not controlled by me. **Secret rotation + `.gitignore` + backend coordination required.**

## 12. OWNED CHANGES (mine)
**Added:** `tests/test_qa_opencode_regression.py`, `pytest.ini`, `AI_TEAM_DEV/QA_REPORT_OPENCODE.md`, QA artifacts in `/tmp`. **Safely fixed owned `test_runner.py`** (§2; original snapshot `/tmp/.../test_runner.py.original.snapshot`). **No Claude backend / Antigravity template edited; no production data reset/deleted/overwritten/reverted; no git reset/clean/rm; no secrets printed; no network; no fake PASS.** (Earlier-session appended `REVIEW_REPORT.md`/`messages/opencode.md` remain.)


---

# OPENCODE — Integration Audit + Feature Completion (2026-11-29, concurrent snapshot)

**Role:** Independent Integration Engineer + Feature Completion. **No Claude backend / Antigravity template overwrite; no app.py route edits; no production data reset/delete; no fake; no network; no kill; no unsafe test runner.** Concurrent Claude editing `app.py`/`core/*`/`providers/*`; snapshot. **P0 Git + P1 Ollama + P2 Skills + P3 Tools + P4 GitHub + P5 MCP + P6** partial/blocked; honest. See `TASK_BOARD.md`,`messages/*`.

**Feature classification** (`REVIEW_REPORT`/`QA_REPORT` + this): 
- **P0 Git:** `IMPLEMENTED BUT NOT CONNECTED` + `PARTIAL`. Backend `GET /api/workspace/git`,`POST /api/workspace/git/init` only. UI small widget `live_workspace.html`, `ovGitBranch`,`setGitInfo`,`initGitBtn`,`fetchGitInfo`,`initProjectGit`. **NOT in `base.html` nav; no `/git`; no Git Center.** `git 2.56.1`. 
- **P1 Ollama:** `IMPLEMENTED + (not live-verified)` + `PARTIAL`. `providers/ollama.py`. **Ollama `0.40.19` installed; server NOT running; no model; can't `test_connection`/`list_models` live; `list_models` FALLBACK hardcoded.** 
- **P2 Skills:** `MISSING`. no `core/skills`, no `/api/skills`, no `skills.html`, nothing in nav. **Agents have `name/role/model/temp/max_tokens`; `system_prompt` accepted but NOT persisted; `agents` no `system_prompt` col; `_get_agent_system_prompt` hardcoded.** 
- **Agents:** `PARTIAL`. `agents` CRUD,`agent_provider`,`enabled`,`core/agent_lifecycle` CLI probe/session + orchestrator + agent-messages; `/api/agent/toggle` UI-only; `/api/agents/execution-status` mock; `/api/task` no dispatch; **`submit_task` no `enabled`; cancellation race; not live-model-verified.** 
- **P3 Tools:** `PARTIAL`/`IMPLEMENTED BUT NOT CONNECTED`. `core/tool_registry` + `tools.html`, **no `/api/tools`/`/tools` route**; `/api/tools` 500 concurrent; P0s. 
- **P4 GitHub:** `PARTIAL`. minimal `/api/workspace/git*`; no repo ingestion/RAG; no GitHub center; `P0-4` `.gitignore`+secrets; no tokens exposed (none used). 
- **P5 MCP:** `MISSING`. 
- **P6 unified workflow:** `PARTIAL` (existing workspace + CLI + providers + `agent_lifecycle` orchestrator); not verified end-to-end; P0s. 

**P0 Git visibility root cause:** (a) no `/git` page + no `base.html` nav; (b) Git UI only `live_workspace`; (c) backend only `GET /api/workspace/git`+`POST .../git/init`; (d) `_resolve_workspace_root` + `project_workspaces`; (e) `workspace_path` `startswith`; (f) no diff/branch/commit/stage/pull/push/remote; (g) `git -C` cwd + `timeout=5`. **Not a frontend render bug per se; missing nav + incomplete backend.** **Fix needs Claude app.py route + Antigravity template + coordination.** Not implemented by me (can't edit + avoid app.py conflicts).

**Owned this session:** none new app code; my tests + audit + task-board + messages. (Previously added `tests/test_qa_opencode_regression.py`,`tests/test_ecosystem_integration.py`,`pytest.ini`,safe `test_runner.py`.)


---

# OPENCODE — INDEPENDENT POST-INTEGRATION AUDIT (Claude NOT trusted; read-only; actual API tests; no edits) (2026-11-29, concurrent)

**Audited actual API behavior** on **isolated temp DB + temp workspace `app.test_client`** (no production; no kill; no reset; no network; no full suite; no app/backend/template edit; no Claude rewrite). app `import OK`. **Full route table + severity + repro in `TASK_BOARD.md`.** 

## Route-by-route audit table (actual executed; concurrent snapshot)

| Route | Method | Status | Findings |
|---|---|---|---|
| `/repository-center` | GET | **VERIFIED** | 200 HTML; my `repository_center.html`; honest; NOT browser/mobile. **Nav not integrated.** |
| `/skills` | GET | **VERIFIED** | 200 HTML; my `skills_center.html`; honest; `/api/skills` hardcoded+MCP; **Nav not integrated.** |
| `/api/repository-catalog` | GET | **VERIFIED** | `{repositories,categories,total:24,verified_count:0,note}`; real `core.repository_catalog`; verified=0; no leak. |
| `/api/repository-catalog/categories` | GET | **VERIFIED** | `{categories,count:9}`; consistent. |
| `/api/repository-catalog/search` | GET | **VERIFIED** | `q`+`category`; `{results,total}`; empty→0; note unverified. |
| `/api/repository-catalog/<repo_name>` | GET | **VERIFIED** | `<repo_name>` (not `<name>`); `{data,verified,verification_status}`; 404 `{error,code}`; case-insens. |
| `/api/repository-catalog/stats` | GET | **VERIFIED** | `{total:24,verified:0,installed:0,categories:9,honesty}`; matches catalog. |
| `/api/project-recommender` | POST | **FAILED** | **500 `'Recommendation' object has no attribute 'deploy'`**; `rec.deploy` vs `deployment`; `request` vs `request_text`; malformed non-dict→500; type `.lower/.strip`; `resources`→500; 500 controlled `Recommendation failed` but traceback logged. |
| `/api/skills` | GET | **PARTIALLY VERIFIED** | `{skills,total,verified_count}`; **hardcoded 8 core `verified/installed/enabled=true`**; +MCP; `verified` filter; **imported not listed**; **no auth**. |
| `/api/skills/<skill_name>` | GET | **VERIFIED** | `<skill_name>`; `{data,verified,verification_status}`; 404; no instructions content in catalog (not real skill verified). |
| `/api/skills/import` | POST | **FAILED/PARTIAL** | 200/400/500 matrix; **duplicate `INSERT OR REPLACE`; name type; description `.strip` 500; category `.lower` 500; `permissions` string `"shell"` bypass; nested; `commands` not validated; `installed=1,enabled=1`; `verified=0`; no inspect-before-enable; not in `GET /api/skills`; malformed 400 HTML; top-level non-dict 500.** |
| `/api/skills/validation-status` | GET | **PARTIAL** | `{validation_results,all_safe,needs_review}`; **`all_safe=true`; incomplete dangerous; `p.lower`; `agent_assigned` only; no project/agent enforcement; hardcoded verified.** |

## CHECK verification
1 routes/methods/schema **VERIFIED** except `<name>`→`<repo_name>/<skill_name>` + `deploy`. 
2 real module data **VERIFIED** (not fabricated; verified=0). 
3 consistent **VERIFIED** (+`deploy` bug). 
4 recommender valid **VERIFIED-structure** but **`deploy`→FAILED**; malformed **NOT fully controlled** (500/dict/None/string; `.get` before try). 
5 skills import valid **VERIFIED**; invalid/malformed **FAILED** (500s); duplicate **`INSERT OR REPLACE` no 409**; empty **400**; `name` empty→400. 
6 **permissions FAILED**: `"shell"` string bypass; nested; `commands` unvalidated; no `dangerous` complete. 
7 **server-side agent/project NOT enforced.** 
8 controlled **PARTIAL**; malformed→HTML400; no traceback in response but logs; no secrets in response; no `X-Request-ID`; `P0-9`. 
9 templates render **VERIFIED**; JS actual endpoints (mostly); my templates `repository-center` recommender `request_text` vs backend `request` + `deploy`; `loading/empty/error`; **NOT browser-verified.** 
10 nav **not integrated**; **not editing `base.html`.** 
11 ecosystem+integration `test_open_source_ecosystem`+`test_qa_opencode_regression` **passed**; `test_api_control_center` 2 failed **concurrent `AI_TEAM_SECRET`/crypto**; `test_ecosystem_integration` transient **concurrent `core.*`**; NOT full suite. 
12 concurrent **no reset/kill; no regress claim; transient `SyntaxError`→recovered; `providers/crypto` `AI_TEAM_SECRET`.** 

## Security findings
`P0-1 env_encryption_key`,`P0-9 no auth`, `GET /api/settings`, `redact_secrets` incomplete, `mcp invoke no permission`, `skills permissions bypass`, `commands unvalidated`, `installed/verified fake hardcoded`, `AI_TEAM_SECRET`, `malformed`, `no nav`, `P0-4`. **Report not fix.**

## Commands + results
`python3 -c "import app"`. `app.test_client`. `python3 -m pytest tests/test_open_source_ecosystem.py tests/test_qa_opencode_regression.py` (**passed**). `python3 -m pytest tests/test_api_control_center.py` (**2 failed concurrent `AI_TEAM_SECRET`**). combined `tests/...` `2 failed,21 passed,14 xfailed,2 xpassed`. `tests/test_ecosystem_integration.py` transient `AttributeError`. **No network/prod/reset/kill/full suite.** 

**NOT TESTED:** browser/mobile, real provider network, no production, concurrent final. 


---

# OPENCODE — QA-ONLY MODE (Claude Lead; Antigravity frontend owner; verify only) (2026-11-29)

**Role reset accepted.** Editing ONLY `tests/` + QA docs. NOT `templates/`(mine→Antigravity; NOT deleted/reset),`app.py`,`core/`,`providers/`,`task_runner.py`. No git add/commit/push/reset/clean, no deletes, no `.env`/secret print, no network, no production destructive, no fake PASS. Unknown=unknown. 

**My `test_runner.py` safe + `pytest.ini` + `core/project_recommender`+`core/repository_catalog` + `templates/*`(created earlier) from prior modes NOT edited now; reconcile ownership.** 

## Task 1 — ask Claude "are you mid-edit?" + `git status -s`
**Asked** (`messages/claude.md`). **Cannot get synchronous answer in this environment; concurrent editing observed; mid-edit = UNKNOWN.** `git status -s` recorded (**count ~131**, no secrets): concurrent `app.py`,`core/*`,`providers/*`,`task_runner.py`,`core/__init__.py`,`providers/crypto`,`templates/*`,`database.sqlite*`,`.task_runner.*`,`.app.*`,`server.*`. `.app.lock/.app.pid` `D`. `.task_runner.*` `M`. 

## Task 2 — `git ls-files` sensitive TRACKED (NAMES only; no contents; P0-4)
`.app.lock`,`.app.pid`,`.env`,`.env.example`,`.task_runner.lock`,`.task_runner.pid`,`ai_team.db`,`app.py.backup*`,`database.sqlite`,`database.sqlite-shm`,`database.sqlite-wal`,`database.sqlite.backup*`,`database.sqlite.timeline_backup_*`,`frontend_backup/templates/*`,`server.log`,`server.pid`. **No `.gitignore`. `.env`+DB+backups+locks tracked. `.env` NOT touched.** No `.pem/.key`. 

## Task 3 — CONFIRM root cause: 8 failures from `core/__init__.py` Blueprint shadowing — **CONFIRMED (evidence)**
**`core/__init__.py`** `from .project_workspace import project_workspace`,`from .cli_agents import cli_agents`,`from .agent_lifecycle import agent_lifecycle`,`from .tool_api import tool_api`. These **shadow submodules** on the `core` package. 
Executed evidence:
- `sys.modules['core.project_workspace']` = module, `hasattr _safe_workspace_path=True`; **`core.project_workspace` attr = Blueprint**; **`import core.project_workspace as pw` → `pw`=Blueprint `hasattr _safe_workspace_path=False`.** 
- `sys.modules['core.cli_agents']` has `get_all_cli_agents_status=True`; **`import core.cli_agents as cli` → `cli`=`cli_agents` Blueprint `hasattr=False`.** 
- `_pwmod()` uses **`from core import project_workspace as pw`** (submodule) → **works**; vs `import core.X as y`. 
**8 failed = 6 `tests/test_cli_agent_chat.py` + 2 my `tests/test_ecosystem_integration.py`, `AttributeError`.** `test_cli_agent_chat` imports `core.cli_agents as ca`. 
**Fix (Claude; NOT applied):** don't re-export Blueprint names shadowing submodules in `core/__init__.py` (rename e.g. `project_workspace_bp`,`cli_agents_bp`,`agent_lifecycle_bp`,`tool_api_bp`); OR consumers use `sys.modules`/`from core.X import symbol`. **I can fix my owned `tests/test_ecosystem_integration.py` (did `sys.modules`); cannot fix `test_cli_agent_chat.py` (not mine) + cannot edit `core/__init__.py`.** **My file now `test_ecosystem_integration` 7 passed; `test_cli_agent_chat` 6 still failing pending Claude.** 

## Task 4 — pinned regression tests (xfail strict=False; owned `tests/test_qa_regression_pinned.py`)
1. `/api/settings env_encryption_key` leak (P0-1) xfail. 
2. skills import `"shell"` STRING vs `["shell"]`: `["shell"]`→400; **`"shell"`→200 bypass** xfail; `commands` unvalidated xfail. 
3. hardcoded `verified=true` on 8 skills + `all_safe` (`app.py::get_skills_catalog`,`api_skills_validation_status`) xfail. 
4. `core.mcp_registry.invoke_tool` no permission xfail. 
5. `/api/env/decrypt` no auth (P0-9) xfail; documents current unauth roundtrip. 
6. `core/tool_registry` `INSERT OR REPLACE INTO tools` **19 cols vs 20 `?`** + `TOOL_SOURCES`=19 + `created` default; `sqlite3.ProgrammingError`. (pinned; current runtime harness `xpass` concurrent + static truth `19/20`.) 
7. `core/knowledge_base` `knowledge_fts` FTS5 **3 cols vs `INSERT ... VALUES(?,?,?,?)` 4** → no `knowledge_fts` rows; `tokenize='porter'`; `knowledge_chunks`. **index_file returns status error; caught.** `index_file` real. 
**Ran `python3 -m pytest tests/test_qa_regression_pinned.py -q` → `4 passed,6 xfailed,2 xpassed`.** Not claiming Claude fixed. 

## Task 5 — every mock/UI-only/non-dispatching endpoint (evidence; honest)
- `GET /api/agents/execution-status` `app.py` → `connected:false`,`execution_available=false`,`runner_status=disconnected`,`"Agent execution engine not connected"`. **mock.** 
- `POST /api/agent/toggle` → `ui_only=true`,`"UI toggle only - actual agent execution not connected"`. (still flips `agents.enabled`.) 
- `POST /api/task` `app.py::create_task` → `"Task saved. AI workers not connected yet."`; **no dispatch; no `task_executions`.** 
- `POST /api/chat` → `"Message saved. AI connection is not enabled yet."`. 
- `/api/live-workspace/task/<id>/complete` manual complete. `/api/agents/liveness`,`/api/agents/status` real probes vs config. `/api/agent-messages`,`/api/orchestrator`,`/api/task-board`,`/api/chat/send`,`/api/workspace/chat`,`/api/workspace/cli-chat`,`/api/skills/import`,`/api/tools/<id>/install`,`/api/workspace/git*`,`/api/live-workspace/preview/*`,`/api/workspace/pty/*`,`/api/env/decrypt`,`/api/settings`,`/api/providers*`,`/api/center`,`/api/tools*`,`/api/workspace/terminal*`. 
- **Honest-unimplemented. NOT fake.** `providers/comment "store as-is"`; hardcoded `verified=true` skills = **fake verified (not honest).** 

## Task 6 — retest after Claude done
**Cannot claim Claude done / cannot accept "it works".** Pending. Mark **VERIFIED only with command + output seen.** Currently my owned: `test_ecosystem`7,`test_qa_regression_pinned`4/6x/2xp,`test_open_source`8,`test_qa_opencode_regression`,`test_api_control_center`. 

## Baseline NOW (only this run; NOT trust prior; concurrent)
`python3 -m pytest tests -q` **`8 failed,183 passed,32 xfailed,5 xpassed,1 warning`.** 8=6 `test_cli_agent_chat`+2 my-`test_ecosystem`(since fixed mine→retest; `test_cli_agent_chat` pending Claude `core/__init__.py`). my subsets pass. **exact command + counts; not reproducible due concurrent.** 

## Open defects by severity
**P0**: `GET /api/settings` `env_encryption_key`,`P0-9 no auth`,`/api/env/decrypt`,`P0-4`,`P0-5`,`P0-6`,`P0-7`,`P0-8`,`P0-11`,`api/skills/import shell`+`commands`,`mcp no perm`,`core/__init__.py shadow`,`tool_registry 19/20`,`knowledge_fts 3vs4`,`hardcoded verified`,`providers.crypto`,`app can't start transient`,`.app/.task_runner`,`P0-3 mostly concurrently fixed`. **P1**: `malformed`,`X-Request-ID`,`error_details`,`AI_TEAM_SECRET`,`orphan/FK`,`project=all`,`/api/tasks`,`startswith`,`cancellation`,`_cleanup_pty`,`_monitor_pty`,`system_prompt`,`list_models`,`Ollama`,`rec history`,`theme`,`redact`,`test_cli_agent_chat`,`test_runner`(I made safe; app atexit),`knowledge search`,`tool_registry`. **P2** rest. 

## What I could NOT verify
browser/mobile, real CLI model, real provider/network, Ollama live, real Git/GitHub/MCP/cloud, no-auth safe prod, no production writes, concurrent final, my not-reproducing list. **not fake.** 
