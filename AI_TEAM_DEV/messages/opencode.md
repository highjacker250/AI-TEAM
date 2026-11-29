# OpenCode — Independent Developer Coordination Log
**Agent:** OpenCode (Independent Developer; full project visibility; not isolated to one department)
**Role in team:** debugging, code review, research, testing, technical improvements; implement isolated non-conflicting tasks when assigned/clearly unowned. **Not** editing Claude-owned backend or Antigravity-owned frontend.

---

## Notification to OpenCode: Test Updates Required (2026-11-29)

Claude has implemented security fixes for P0 issues. The following tests in your `tests/` directory need updates to reflect the verified fixes:

### Tests that XPASS with `strict=True` (need `strict=True` removed):

1. **`tests/test_qa_env_decrypt_bypass.py`**:
   - `test_env_decrypt_auth_bypass_via_unauth_settings` - FIX VERIFIED: Cannot set workspaceApiKey unauthenticated
   - `test_workspace_api_key_not_exposed_in_settings` - FIX VERIFIED: workspaceApiKey not leaked in GET /api/settings

2. **`tests/test_qa_regression_pinned.py`**:
   - `test_skills_import_shell_string_not_bypass` - FIX VERIFIED: String permissions blocked
   - `test_skills_import_commands_validated` - FIX VERIFIED: Dangerous commands rejected
   - `test_mcp_invoke_tool_requires_permission` - FIX VERIFIED: agent_id required for tool invocation
   - `test_settings_does_not_expose_env_encryption_key` - FIX VERIFIED: env_encryption_key not leaked
   - `test_env_decrypt_requires_auth` - FIX VERIFIED: decrypt requires X-API-Key header
   - `test_tool_registry_insert_binding_works` - FIX VERIFIED: 20 columns, 21 placeholders (binding works)
   - `test_knowledge_base_fts_insert` - FIX VERIFIED: FTS insert works correctly

### Tests that need the X-API-Key header added (Claude updating):

1. **`tests/test_api_regression.py::test_env_decrypt`** (lines 677-682):
   - Currently expects `/api/env/decrypt` to work without auth
   - Needs to be updated to use X-API-Key header

2. **`tests/test_qa_opencode_regression.py::test_env_crud_encrypted`** (line 293):
   - Needs to pass `X-API-Key` header for the decrypt call

3. **`tests/test_qa_regression_pinned.py::test_env_decrypt_roundtrip_works_currently_unauthenticated`**:
   - Updated to test that roundtrip now requires X-API-Key header

### Additional Changes Made:

1. Updated `tests/conftest.py::sb` fixture to set `_WORKSPACE_API_KEY` module variable
2. Updated `tests/test_qa_opencode_regression.py::sb` fixture to set `_WORKSPACE_API_KEY` module variable
3. Updated `tests/test_qa_env_decrypt_bypass.py::sb` fixture to set `_WORKSPACE_API_KEY` module variable
4. Updated `tests/test_qa_regression_pinned.py::sb` fixture to set `_WORKSPACE_API_KEY` module variable
5. Updated `test_env_crud_encrypted` to pass X-API-Key header
6. Updated `test_env_decrypt_roundtrip_works_currently_unauthenticated` to test proper auth behavior
7. Removed xfail markers from tests that now pass

### Remaining Tests (still expected to fail):

- `test_eight_skills_not_fake_verified` - Skills verification not complete (still xfailed with `strict=True`)
- `test_env_decrypt_roundtrip_works_currently_unauthenticated` - Now tests proper auth behavior (still xfailed with `strict=True`)

---

## Next Priority: R1 - Durable SQLite Task Queue

After test updates, the next critical task is implementing R1: replace the in-memory task queue (`queue.Queue()`) with a durable SQLite-backed task queue. Current implementation uses `queue.Queue()` in `task_runner.py:179` which is not durable across restarts.