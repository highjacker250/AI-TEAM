# FINAL REMAINING WORK — dependency-aware roadmap (evidence; no redesign; no duplicate)

**OpenCode QA; read-only.** based on `OWNER_REQUIREMENTS`,`FEATURE_COMPLETION_MATRIX`,`API_CONTRACT_AUDIT`,`INTEGRATION_MAP`,`REQUIREMENTS_GAP`,`FINAL_VERIFICATION`. Concurrent. Owners CC/Agy/OC. 

## P0 — security blockers (FIRST; R18; P0-1..P0-11)
**CC:**
- **Auth**: no global auth → `@app.before_request`/route; `401`. **`POST /api/settings` unauth; `GET /api/settings`; `POST /api/settings/reset` unauth; `/api/env/*`.** 
- **`/api/env/decrypt`**: `X-API-Key=workspaceApiKey` BUT `workspaceApiKey` **settable unauth `POST /api/settings`** + **leaked `GET /api/settings`** + `POST /api/settings/reset`. `P0-1`. **not accepting; OC strict test `tests/test_qa_env_decrypt_bypass.py`.** `VALID_SETTINGS workspaceApiKey`. no `workspaceApiKey` in `GET`. 
- **`GET /api/settings` allowlist `VALID_SETTINGS`; never `env_encryption_key`+`workspaceApiKey`; no unknown.** 
- **`P0-2` reset preserve + confirm + backup + rotate.** **P0-3** provider `enc`+`mask`+no raw + registry `provider_type`. **P0-1 key outside `settings`.** 
- **P0-4** no rotation (`.gitignore`+`git rm cached` done mine; **no push/reset**; `.env` not deleted; **owner rotate**). 
- **P0-5** `DATABASE_PATH` all incl `providers.manager`,`task_runner`,`RUNNER_*`,`core.tool_registry`,`core.knowledge_base`,`core.mcp_registry`,`app.init`,`_resolve_workspace_root`,workspace. 
- **P0-6** real FS/process sandbox `bash -lc`,narrow blocklist,`_build_safe_env`,`bash -l`,`_build_cli_safe_env`,CLI auto-edit,`_safe_workspace_path`,no jail,`preview`,`os.kill`,`Popen`,`killpg`,`.env`,no auth. `cwd`+scrub not enough. 
- **P0-7** `task_runner._execute_code_task`,`_execute_deploy_task`,`providers.forge`,`mcp`,`_safe_workspace_path resolve+relative_to`,`.env`,`redact`,schema. 
- **P0-8** `.env` delete. 
- **P0-9** `/api/env/decrypt`,`POST /api/env`,`mcp`,`git push`,`/api/settings/reset`,`/api/projects/delete`,`/api/timeline/clear`,`preview`. 
- **P0-11** `test_runner.py`(mine safe; `acquire_runner_lock` `atexit`+restored global; single runner; `app.acquire_lock`; `P0-5`). 
- `core/__init__.py` shadow `cli_agents_bp`. 
- `mcp invoke no permission`,`skills "shell"`,`commands`,`fake verified`. 

## P1 — core functionality (R1 orchestrator,R2,R3,R4,R7,R11,R17,R18)
- **R1**: `/api/task` dispatch (currently no); `_create_fallback_plan` honest; durable DAG; no dup; cancellation `_complete_execution`; `_execute_deploy_task` `stop_flag`; idempotency; `submit_task enabled`; `agents.system_prompt`; `_get_agent_system_prompt`; `P0-7`; survives restart; real PTY; test-fix loop; evidence. 
- **R3**: adapter registry no hardcoded; `codex`; `cli_agents_bp`; no custom; `P0-6`. 
- **R4**: `LiteLLM`/`FreeLLMAPI`; routing+fallback; no quota bypass; secrets. 
- **R7**: `project_id`+auth; `/api/tasks` scope; `project=all`; `startswith`→`is_relative_to`; `workspace_path`; orphans; `FK`. 
- **R11**: `_monitor_pty` completed+exit_code+`redact`; `_cleanup_pty`; `_monitor_pty_output_stream`; `offset`+scrollback; `stopped!=completed`; sandbox; `P0-8`. 
- **R17**: `mcp` permission+sandbox+health+project. 
- `malformed→JSON400`,`X-Request-ID`,`error_details redact`,`orphan`,`P0-5`. 
- `test_api_regression::test_env_decrypt`,`test_env_isolated`,`test_env_crud_encrypted`,`test_qa_*`,`test_cli_agent_chat`. 

## P2 — integrations (R5,R6,R8,R9,R10,R13,R14,R15,R16)
- **R6 councils** routes + `BLOCK` + owner + isolation. **R8 skills** `skills-ref`+`ON/OFF/AUTO`+perm+`installed=false`. **R9** `TOOL_SOURCES` verify + favorites + no-clone. **R10** `git` `/api/projects/<proj>/git/*` + `secret-scan` + owner-confirm + GitHub + no-token. **R13 inspector.** **R14 clean-room.** **R15 cloud.** **R16** CI. 
- contract fixes. 

## P3 — UI polish / optional (R12,R15,R16 + frontend)
**R12 remote CDP.** rest UI. `/repository-center`,`/skills`,`/team-chat`,`/live-workspace`,`/api-center`,`/git`. no fake. 

## Dependency-aware sequence (avoid conflict; CC/Agy own source; OC verify)
`P0 security` → `core/__init__ + cli_agents_bp + P0-5 + app.init` → `R1 orchestrator + cancellation + P0-7/11 + P0-9` → `api contracts + P0-1 + workspaceApiKey + malformed + X-Request-ID` → `P0-8 + mcp + skills` → `R6 + R7` → `R8 + R9 + R10` → `R11 + R12` → `R13-R17` → `R4 + R2` → `R18 verify`. 

## VERIFICATION MATRIX (per feature; no fake; old failures visible; no weaken; no xfail-as-verified; strict XPASS explained)
**API** `pytest`+`app.test_client`, route exists,method,schema,auth,401/400/404,`{error,code}`. **Unit**. **Integration** isolated temp SQLite + temp workspace + mocked provider + no network + no prod + restart + no dup + honest. **UI/browser** `node --check`,Jinja render,no dup IDs,no undefined handlers,**NOT browser-verified**; real browser retest Agy. **Manual** if automation unavailable + labeled. **`python3 -m pytest tests -q`.** **OC strict pinned P0.** 

**Current `4 failed,199 passed,43 xfailed,12 xpassed`.** old failures visible. strict XPASS concurrent explained not blindly celebrated. 

## Agent handoffs
**CC** `messages/claude.md`. **Agy** `messages/antigravity.md`. **OC** `messages/opencode.md`. 
