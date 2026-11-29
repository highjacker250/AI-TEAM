# INTEGRATION MAP — subsystem connections (evidence; no source edit)

**OpenCode QA.** concurrent. **No fake.** Each chain: working `WORKING`, `BROKEN` link + evidence + owner.

## Projects → Agents → Task Orchestrator → Queue → Execution → PTY → Logs → Results → Verification
`projects`/`project_workspaces`/`project_agents` → `agents`/`agent_provider`/`enabled` → `core.agent_lifecycle`/`/api/orchestrator`,`task_runner.submit_task`,`/api/task`,`/api/workspace/chat`,`/api/live-workspace/task`,`/api/projects/create` → `task_queue`+`_worker_loop`+`acquire_runner_lock`(`P0-11`)+`task_executions`(durable SQLite but no restart-verify; `app.init`; `P0-5`) → `_execute_*`,`providers`,`complete_with_retry`,`core.cli_agents` CLI subprocess + `core.agent_lifecycle`,`_get_agent_system_prompt`,`agents.system_prompt`,`P0-7` → `/api/workspace/pty`,`/api/workspace/terminal`,`_monitor_pty`,`_cleanup_pty`,`killpg`,`P0-6`,`_monitor_pty no completed/redact`,`P0-8` → `agent_events`,`file_changes`,`terminal_commands`,`cli_runs`,`telemetry`,`log_event`,`redact_secrets`,`X-Request-ID`,`malformed`,`task_executions`,`error_details` → `_complete_execution`,`agent_completed/failed`,`/api/live-workspace/events*`,`/api/workspace/cli-chat`,`war_room`,`P0-7`,`no fake`. 
**Verification**: `tests/test_qa_orchestrator_persistence.py`,`test_qa_p0_5678`,`test_qa_regression_pinned`,`test_task_runner_regression`,`test_cli_agent_chat`,**owner says VERIFIED only OpenCode + command+output.** 
**BROKEN:** `/api/task no dispatch`,`P0-7`,`P0-11`,cancel `_complete_execution`,no `enabled`,no idempotency,`app.init`,`P0-5`,`P0-9`,`P0-1`,`_cleanup`,`_monitor_pty`,`P0-6`,`P0-8`,`fake`? no.

## Council → Proposals → Discussion → Votes → Decisions → Project Knowledge
`/api/orchestrator`,`/api/agent-messages`,`team_chat`,`/api/projects/<proj>/councils`,`/api/projects/<proj>/councils/<id>/vote`,`core.agent_lifecycle`,`project` → proposals → discussion → `vote YES/NO/ABSTAIN/BLOCK` → decisions → `core.knowledge_base`,`memory`,`get_project_context`,`_build_project_prompt`,`cli` history. 
**BROKEN:** `councils` routes concurrent,`P0-7` per-project,`P0-9`,no verified `BLOCK`-not-override,no owner-approval,`knowledge_fts`,`knowledge_base`. 

## Skills → Inspection → Permissions → Project/Agent Scope → Tool Execution
`/api/skills`,`/api/skills/import`,`/api/skills/validation-status`,`Skill`,`skills_center`,`/api/projects/<proj>/skills`,`core.mcp`,`_build_cli_safe_env`,`_build_safe_env`,`redact_secrets`,`_safe_workspace_path`,`_is_protected_env_file`,`_build_cli_command`,`_execute_*`. 
**BROKEN:** `"shell"` string bypass,`commands`,`installed=1`,no inspect-before-enable,`no perm`,`no AUTO`,`P0-9`,`mcp`. 

## MCP Registry → Server → Tool Discovery → Permission Check → Invocation → Result → Audit
`core.mcp_registry` `MCPRegistry`,`register_server`,`register_tool`,`list_tools`,`list_servers`,`get_tool`,`register_builtin_tools`,`/api/mcp*`,`get_skills_catalog`,`core.tool_registry`. server→`mcp_tools`,`enabled`. discovery→`list_tools`. **Permission Check MISSING**. invocation→`invoke_tool(tool_id,arguments)` `tool.handler(**arguments)`. result→`{result,success}`/`{error}`. audit→`mcp usage_count`,`agent_events`. 
**BROKEN:** `invoke_tool` no permission/sandbox,`no auth`,no `_safe_workspace_path`/`.env`,`read_file/write_file`,`P0-9`. 

## Provider Hub → Model Routing → Agent Execution → Usage/Errors
`providers/*`,`provider_api`,`manager`,`crypto`,`telemetry`,`agent_provider`,`assign_agent_provider`,`get_agent_provider`,`complete_with_provider`,`get_agent_provider`,`complete_with_retry`,`providers.cloudflare`,`/api/providers*`,`/api-center`,routing `provider_api`,`_build_cli_*`,`agent_lifecycle`. model→`default_model`,`request.model`. usage→`telemetry.record_api_usage`,`provider_usage`,`provider_tests`,`/api/providers/record`,`/api/providers/control-center/*`. errors→`CompletionResponse`,`_handle_error`,`error_details`,`agent_failed`,`provider_alerts`,`mask`. 
**BROKEN:** `P0-1`,`P0-9`,`P0-3`,`AI_TEAM_SECRET`,`error_details`,`Ollama`,`LiteLLM`,`P0-5`,`malformed`. 

## Git → Project Workspace → Diff → Approval → Commit/Remote
`git`,`/api/workspace/git`,`/api/workspace/git/init`,`_run_git`,`git_center`,`/api/projects/<proj>/git/*`,`_safe_workspace_path`,`_resolve_workspace_root`,`_is_protected_env_file`,`project_workspaces`,`P0-4`,secret-scan,owner-confirm. 
**BROKEN:** `/api/projects/<proj>/git/*` concurrent,`no diff/stage/commit/branches/pull/push/secret-scan verified`,`no GitHub`,no force (good),`P0-9`,`P0-8`,`P0-4`,no-rotation. 

## Playground → File Explorer → Editor → Terminal → Preview → Test Center
`core.project_workspace`,`/api/workspace/files`,`/api/workspace/file`,`/api/workspace/mkdir`,`_safe_workspace_path`,`_is_protected_env_file`,`_list_workspace_files`,`live_workspace`,`playground`,`/api/workspace/terminal`,`/api/workspace/pty`,`/api/live-workspace/preview/*`,`project_settings`,`test_center`,`tests`,`P0-6/8`. 
**BROKEN:** `P0-6`,`P0-8`,`_monitor_pty`,`P0-7`,no full huge,no browser,`preview` unsandboxed. 

## Browser Lab → Inspector → Observations → Report
`browser_lab`,`inspector_lab`,`_list_workspace_files`,`_build_project_prompt`,`redact_secrets`,`_build_cli_safe_env`,`/api/live-workspace/preview`,remote CDP. observations→facts/inferred/unknown→report→`agent_events`. 
**BROKEN:** `R12 NOT STARTED`,`R13 STUB`,`no remote CDP`,`no /api/workspace-inspect`,`P0-6`,no browser verify,no fake. 

## Project isolation audit (per-project; NOT modifying backend)
**Council** `project_id` scope `P0-7` but no auth `P0-9`,`councils`. **Messages** `/api/agent-messages`,`chat`,`cli_messages`,`project`,`P0-9`,`/api/tasks`,`project=all`. **Votes** project councils + `P0-9`. **Decisions** + knowledge. **Memory/knowledge** `core.knowledge_base`,`memory`,`get_project_context`,`_build_project_prompt`,`cli` history `LIMIT`,`project`,`_is_protected_env_file`,`P0-4`,**`knowledge_fts`,no project filter on `search`!** hmm. **Tasks** `tasks.project`,`_execute_task WHERE project`,`/api/tasks no scope`,`P0-9`,`project=all`,orphans. **Files/workspace** `_safe_workspace_path`,`_resolve_workspace_root`,`project_workspaces`,`P0-8`,`P0-7`,`startswith`,arbitrary `workspace_path`,`P0-6`. **Settings** `project_settings`,`project_workspaces`,`env_vars project`,`workspaceApiKey` GLOBAL!,`P0-1`,`P0-9`. **Agent context** `project_agents` invitation but `P0-9` no auth + `/api/workspace/chat no invitation` + `submit_task no check`. 
**Global/project leakage found:** `/api/tasks`,`project=all`,`workspaceApiKey`,`env_encryption_key`,`P0-9`,`P0-1`,`_RUNNING_*`,`/api/agent-messages`,`knowledge_fts`. 

## Roadmap reference
`FINAL_REMAINING_WORK.md`.
