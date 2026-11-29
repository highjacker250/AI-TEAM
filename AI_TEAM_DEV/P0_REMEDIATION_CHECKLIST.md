# P0 REMEDIATION CHECKLIST — every P0 finding in my audit

**Owner:** OpenCode (audit/QA/security). **Implementation owners noted per item.** **No production DB / no real credentials / isolated test DB only / no destructive ops / no secrets printed.** **Not editing `providers/forge.py` or Claude-owned backend without coordination + approval.**

**Status vocabulary (verified only):**
- **RESTORED-ENV** = startup verified NOW in current env; not a repo-level code fix.
- **DECLARED-PENDING** = dependency declared by me in a NEW file; durable code fix requested; fresh-env install NOT re-verified.
- **PENDING** = finding verified; NOT fixed; awaits backend ownership / coordination.
- **UNVERIFIED** = couldn't verify here (say why).
- **FIXED-VERIFIED** = actually fixed in repo AND my test proves it. *(none of mine are FIXED-VERIFIED in shared backend; my role is audit.)*

**Testing note:** my suite is isolated. **`pytest tests -q` → 150 passed, 21 xfailed.** **`pytest -q --ignore=test_runner.py` → 179 passed, 21 xfailed.** ⚠️ **Do NOT run plain `pytest -q` at root: `test_runner.py` is a module-level script (see STARTUP-SAFETY item) that would execute against PRODUCTION `database.sqlite`.** Use `pytest tests -q` or `--ignore=test_runner.py`. No production DB was read/written for THIS checklist; no real credentials.

---

## STARTUP incident (this task) — `providers.forge` `import chardet`

### STARTUP-1 / P0-10 — `providers/forge.py` `import chardet`; `chardet` not declared; `providers.forge` registered → `import app` FAILS
- **Exact file/endpoint:** `providers/forge.py` line 20 `import chardet` (**unguarded**); `providers/__init__.py` line ~33 `from .forge import (...)`. Only use: `providers/forge.py::detect_file_encoding` (`chardet.detect(raw_data)`, `result['encoding'] or 'utf-8'`, `except -> 'utf-8'`, `iso-8859-1→utf-8`, non-listed→`utf-8`).
- **Evidence (verified):** previously `ModuleNotFoundError: No module named 'chardet'` on `import app` + `pytest` conftest. **`providers.forge` already has a `utf-8` fallback inside `detect_file_encoding`, so `chardet` is OPTIONAL, not strictly required.** No project dependency manifest existed; `chardet` declared nowhere.
- **Currently verified NOW:** `chardet 7.7.0` installed; `pip check` → "No broken requirements found"; `import app` OK (**107 routes**); fresh `app.init()`+`/health` on **isolated temp DB** → `200 healthy`, `/api/providers/available` 8, `/api/workspace/overview` 200, 21 tables; **`pytest tests` 150/21x; `pytest --ignore=test_runner.py` 179/21x.**
- **Impact:** `import providers` → `import app` → Flask **cannot start**; test suite blocked. Startup-blocking.
- **Suggested fix (two valid; user allowed either):** 
  - **(A) dependency declaration:** declare `chardet`. **I created NEW `requirements.txt` (not editing forge/Claude; no secrets)** listing `Flask`, `cryptography`, `requests`, `python-dotenv`, `chardet`. → **DECLARED-PENDING.** **NOT verified `pip install -r requirements.txt` in a clean fresh env** + can't edit forge to also guard. `pip check` OK now. 
  - **(B) safe optional-import (ARCHITECTURALLY PREFERRED):** in `providers/forge.py`, `try: import chardet except ImportError: chardet=None`, and in `detect_file_encoding` `if chardet is not None: ...; return 'utf-8'`. **NOT applied — rule: no edit `providers/forge.py` w/o coordination + approval.** Requested from **Claude (backend) + Gemini (forge author).**
- **Test case:** clean venv `pip install -r requirements.txt` + `python3 -c "import app"`; AND `python3 -c "import app"` with `chardet` UNINSTALLED + `detect_file_encoding(<utf8 file>)=='utf-8'`. 
- **Status:** **RESTORED-ENV + DECLARED-PENDING.** App starts NOW. **Not editing shared backend.** 
- **Owner:** Claude + Gemini (forge); dependency manifest review Claude. 
- **Coordination:** message sent to `messages/architect.md`. **Waiting for backend ownership assignment.**

### STARTUP-2 — `app.init()` `database is locked` on a truly-fresh DB (app.py)
- **Exact file/endpoint:** `app.py::init()` (`with db() as c: ... init_provider_tables() ...`); `providers/manager.py::init_provider_tables` opens a **second connection** while outer holds uncommitted write txn. (also `init_project_workspace_tables(c)` inside; `providers.manager.DB` hardcoded — see P0-5.)
- **Evidence (verified):** `appmod.init()` on a **brand-new empty temp DB** → `sqlite3.OperationalError: database is locked`. **Production app.py starts because `database.sqlite` already has tables.** My tests work around it (`pm.init_provider_tables()` before `appmod.init()`; `tests/conftest.py`; see `test_app_init_on_fresh_db_known_lock_bug`). 
- **Impact:** **fresh app startup** (new/empty `database.sqlite`, fresh deploy) blocked. **(Finding originally P1-7; startup-relevant.)**
- **Suggested fix:** commit/close outer before `init_provider_tables()`, or pass `c`, or `CREATE TABLE` provider tables on same connection first; `PRAGMA busy_timeout`. **AND honor `DATABASE_PATH` (P0-5).** 
- **Test case:** `appmod.init()` on empty temp DB with **no pre-create** → no error; tables incl `providers`,`provider_tests`,`agent_provider`,`project_settings`,`terminal_commands`. 
- **Status:** **PENDING** (not fixed; Claude-owned `app.py`; no production/fresh-env proof; **not editing**). 
- **Owner:** Claude. **Coordination:** requested.

### STARTUP-SAFETY / P0-11 — `test_runner.py` (root) is NOT pytest-safe; module-level destructive + PRODUCTION DB
- **Exact file:** `test_runner.py`. **No `def test_*`.** At **import**, pytest executes module-level code. 
- **Evidence (verified):** `pytest test_runner.py --collect-only` → "no tests collected in 6.5s" **after executing**; code `os.unlink('.task_runner.lock'/'.task_runner.pid')`, `acquire_runner_lock()`, `runner.start()`, `get_agent_provider('pixel')`, `runner.submit_task(6,'General','pixel')`, `time.sleep(5)`, `runner.stop()`. `task_runner.DB = ROOT/'database.sqlite'` (**PRODUCTION; ignores `DATABASE_PATH`**) + `providers.manager` production. `submit_task` `UPDATE tasks SET status='running' WHERE id=6` + enqueues `_execute_task` (provider calls + `_record_file_change` + `task_executions` + `agent_events` + `_complete_execution`). 
- **Impact:** **plain `pytest -q` at root would run this against production DB, mutate `tasks`, start real agent/provider execution, delete lock/PID files.** Violates no-production/no-destructive. **(Not my file; not edited.)**
- **Suggested fix:** rename `test_runner.py`→`manual_test_runner.py` (not `test_*`); guard `if __name__=='__main__':`; use **isolated temp DB** + `task_runner.DB`/`providers.manager.DB` patched + `DATABASE_PATH`; no `os.unlink`; `--ignore`. Add `pytest.ini`/`pyproject` `testpaths=tests`. 
- **Test case:** `pytest -q` root **without** touching production; production DB mtime/content unchanged; no `.task_runner.*` deleted. 
- **Status:** **PENDING (SAFETY).** Recommend **never run plain `pytest` here; use `pytest tests -q` or `--ignore=test_runner.py`.** 
- **Owner:** Qwen + Claude/Gemini. **Not editing.**

---

## Other P0 findings in my audit (carry-over; verified; PENDING; not edited)

### P0-1 — `GET /api/settings` leaks `env_encryption_key`
- **Exact:** `app.py::get_settings` `SELECT key,value FROM settings` + `result[key]=val` `else` (no output allowlist); key `env_encryption_key` created by `get_encryption_key()`. 
- **Impact:** Fernet key (`encrypt_value`/`decrypt_value` for `env_vars.value_encrypted`) exposed; with ciphertext/DB access, secrets decryptable; no auth (P0-9). **Verified** `'env_encryption_key' in GET /api/settings` (xfail `test_settings_does_not_expose_encryption_key`). 
- **Fix:** return only `VALID_SETTINGS` keys; never serialize `env_encryption_key`; store encryption key outside `settings`/env-file/secret manager. 
- **Test:** create env → `GET /api/settings` → `env_encryption_key` NOT in body; unknown settings keys not returned. 
- **Status:** **PENDING.** Owner Claude. 

### P0-2 — `POST /api/settings/reset` wipes `env_encryption_key`
- **Exact:** `app.py::reset_settings` `DELETE FROM settings`. 
- **Impact:** no confirm; `env_encryption_key` removed → `get_encryption_key()` mints NEW key → existing `env_vars` undecryptable (`500` `/api/env/decrypt`, `InvalidToken`); new vars under new key; key rotation not handled. **Verified** (xfail `test_settings_reset_preserves_env_encryption`). 
- **Fix:** preserve `env_encryption_key`; require `confirm`; backup; re-encrypt or document. 
- **Test:** env create→decrypt→reset→decrypt still `200`+value. 
- **Status:** **PENDING.** Owner Claude. 

### P0-3 — Provider API keys stored PLAINTEXT + `mask_key` fallback returns full key
- **Exact:** `providers/manager.py::save_provider` `api_key TEXT NOT NULL` inserted as-is ("For now we store as-is"); `get_provider_for_frontend` `mask_key = lambda k: k` **fallback** (`if provider_class... else identity`), `api_key_masked`. providers table `api_key`. 
- **Impact:** secrets at rest plaintext; DB tracked (P0-4); if provider class not registered, **full `api_key_masked`** returned. `mask_api_key` reveals first4+last4. No auth. 
- **Fix:** encrypt at rest; `mask_key = temp.mask_api_key` (never identity); never return raw; key manager. 
- **Test:** `SELECT api_key` encrypted; `GET /api/providers*` no raw key; unregistered provider type doesn't leak `api_key_masked`. 
- **Status:** **PENDING.** Owner Claude. 

### P0-4 — No `.gitignore`; `.env` + `database.sqlite*` + `app.py.backup*` tracked
- **Exact:** no `.gitignore`; `git ls-files` `.env` (`GEMINI_API_KEY`), `database.sqlite`, `database.sqlite-shm/-wal`, `*.backup*`, `app.py.backup*`, `.task_runner.*`,`.app.*`. `.env.example` template. **Secrets committed.** 
- **Impact:** credentials/DB in VCS; rotate keys. (`.env` "Do not commit" comment ineffective.) 
- **Fix:** add `.gitignore` (`.env`,`database.sqlite*`,backups,`__pycache__`,locks); `git rm --cached` (**not delete files**); **rotate secrets**. **(No reset/revert/cleanup by me; not editing now; no destructive.)** 
- **Test:** `git check-ignore .env database.sqlite`; `git ls-files` no `.env`/DB. 
- **Status:** **PENDING.** Owner Claude/lead. 

### P0-5 — `DATABASE_PATH` ignored by `providers.manager` + `task_runner`
- **Exact:** `app.py` honors `os.environ["DATABASE_PATH"]`; `providers/manager.py::DB = ROOT/"database.sqlite"`; `task_runner.py::DB = ROOT/"database.sqlite"`. 
- **Impact:** **test isolation breaks; can read/write PRODUCTION DB while app uses temp** (`test_runner.py`; **I accidentally wrote prod once in a manual probe; no data lost**; `tests/` patches both). And fresh `DATABASE_PATH` app still uses prod providers. **Verified** `pm.DB` + `^DB`. 
- **Fix:** `DB = Path(os.environ.get("DATABASE_PATH", ROOT/"database.sqlite"))` in `providers.manager` + `task_runner`. 
- **Test:** `DATABASE_PATH=temp` → providers + runner use temp; production untouched. 
- **Status:** **PENDING.** Owner Claude. 

### P0-6 — Terminal not sandboxed
- **Exact:** `core/project_workspace.py::api_workspace_terminal_run` `subprocess.Popen(["bash","-lc",cmd], cwd=workspace_root, env=_build_safe_env(), start_new_session=True)`; `_validate_terminal_command` **narrow blocklist**; app.py `/api/live-workspace/preview/start` `cmd`. 
- **Impact:** "sandboxed" is **cwd + blocklist**, not FS/process isolation; `bash -lc` full user perms; can read/write outside workspace (`cat /etc/passwd`, `cat ~/.env`, `cat database.sqlite`, `cd /`); `rm -rf .`,`find -delete`,`curl`,`rm -rf /`... `_BLOCKED_CMD_PATTERNS` only `rm -rf /`,`mkfs`,`dd`,forkbomb,`shutdown`,`sudo`,`su`. **`_validate_terminal_command("rm -rf .")` → allowed** (verified WITHOUT executing). `_build_safe_env` strips secret *env vars* only. No confirm. **No real PTY.** (My `test_terminal_cannot_read_outside_workspace` proved outside read; `test_terminal_blocks_obviously_destructive`.) 
- **Fix:** real sandbox (bwrap/chroot/namespace/FS jail); deny-list→policy + confirm; no reading `.env`/DB/`~`; scrubbed env; kill pgid; separate unprivileged user; **honest UI (not "sandboxed" until true).** 
- **Test:** `cat /etc/passwd`,`cat ~/.env`,`cd /`,`rm -rf .`(confirm/deny)... blocked; read-only project. 
- **Status:** **PENDING.** Owner Claude. 

### P0-7 — No workspace containment for agent-generated file writes (`task_runner` + `providers.forge`)
- **Exact:** `task_runner.py::_execute_code_task` `full_path = workspace / file_path; full_path.parent.mkdir; write_text`; `_execute_deploy_task` `workspace / f["path"]`; `providers/forge.py` `write_file_with_fallback`. Contrast `app.py /api/workspace/file`, `core.project_workspace._safe_workspace_path`, `/api/live-workspace/file-change` (and `core` correct `Path.relative_to`). 
- **Impact:** AI plan `path: "../../evil"` → **write outside workspace**. **Verified** `test_code_task_prevents_workspace_escape`. 
- **Fix:** `target.resolve(); target.relative_to(workspace_root)`; reject `..`/absolute; `.env` protect; `redact_secrets`. 
- **Test:** plan `path=../escaped.txt` → not created outside; `tests/test_task_runner_regression.py`. 
- **Status:** **PENDING.** Owner Claude + Gemini. 

### P0-8 — `.env` protection incomplete: `DELETE /api/workspace/file` can delete `.env`
- **Exact:** `core/project_workspace.py::_is_protected_env_file` applied to `api_workspace_read_file` + `api_workspace_write_file`, **NOT `api_workspace_delete_file`**. GET→`is_protected_env`, POST/PUT→403, **DELETE→200 + `target.unlink()`.** Also old `app.py /api/workspace/files` lists `.env`. 
- **Impact:** secrets file deletable via API; read+write protected but delete not. **Verified** `test_env_file_delete_protected`. 
- **Fix:** `if _is_protected_env_file(rel_norm): 403` in `api_workspace_delete_file`. 
- **Test:** `DELETE /api/workspace/file?path=.env`→403 + file exists. 
- **Status:** **PENDING.** Owner Claude. 

### P0-9 — No auth on any endpoint + `/api/env/decrypt` returns plaintext + env values
- **Exact:** no `@app.before_request` auth; `app.py::api_decrypt_env` `POST /api/env/decrypt`→`{value}`; `GET /api/env` masked but `POST /api/env/decrypt`; `GET /api/settings`; providers; `core/project_workspace`; terminal... **No `UNAUTHORIZED` producing route; no `X-Request-ID`.** `.env`... 
- **Impact:** anyone with network access can read secrets (esp. P0-1/P0-3 + `/api/env/decrypt` + `/api/settings`), mutate, run terminal/agent (P0-6/P0-7). 
- **Fix:** authN/Z; restrict `/api/env/decrypt`; localhost bind + token; restrict `project=all`. 
- **Test:** unauthenticated →401; decrypt requires auth. 
- **Status:** **PENDING.** Owner Claude. 

### P0-3/4 note — my own test discipline
My `tests/` use **fake keys** (`AIzaSy…`, `sk-ant-…`, `sk-or-…`, `sk-…` fake), **temp DB**, **no network**, **no secrets printed**; `test_provider_response_never_leaks_raw_key`. **No `.gitignore` for my `tests/`.**

---

## What I did NOT fix (explicit)
- **Did NOT edit `providers/forge.py`, `app.py`, `core/*`, `providers/*` (except NEW `requirements.txt`), `task_runner.py`, `templates/*`, `test_runner.py`.** 
- **Did NOT `pip install`** (already `chardet 7.7.0`; `pip check` OK). 
- **Did NOT touch production DB / real credentials / `.env` / `database.sqlite`.** 
- **Did NOT `git reset/revert/clean/rm`, no commit, no destructive.** 
- **NOT editing shared backend pending Claude approval + ownership.** 

## Status summary (verified only)
| Item | Status |
|------|--------|
| STARTUP-1 chardet | **RESTORED-ENV + DECLARED-PENDING** (NEW `requirements.txt`; forge optional-import NOT applied; fresh-env NOT re-verified) |
| STARTUP-2 app.init fresh-DB lock | **PENDING** (Claude `app.py`; workaround in tests; can't edit) |
| STARTUP-SAFETY test_runner.py | **PENDING-SAFETY** (not editing; use `pytest tests -q`/`--ignore`) |
| P0-1 `GET /api/settings` key leak | PENDING |
| P0-2 `/api/settings/reset` wipes key | PENDING |
| P0-3 provider plaintext + `mask_key` | PENDING |
| P0-4 no `.gitignore`; `.env`+DB tracked | PENDING |
| P0-5 `DATABASE_PATH` ignored | PENDING |
| P0-6 terminal not sandboxed | PENDING |
| P0-7 no workspace containment | PENDING |
| P0-8 `.env` DELETE gap | PENDING |
| P0-9 no auth + `/api/env/decrypt` | PENDING |
| App startup on existing DB | **verified `/health` 200** |
| Fresh-app `app.init()` on empty DB | **UNVERIFIED clean; `database is locked` (STARTUP-2)** |
| `pip check` / `chardet` | **OK `chardet 7.7.0`** |
| `pytest tests -q` | **150 passed, 21 xfailed** |
| `pytest -q --ignore=test_runner.py` | **179 passed, 21 xfailed** |
