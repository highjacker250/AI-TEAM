# API CONTRACT AUDIT — frontend panels/actions vs actual routes (read-only; no edits)

**OpenCode.** `app import OK`. `/api` **~167** + **19** page routes (186). Concurrent. **No invented endpoints/schema; `PROPOSED` labeled; honest.** Snapshot `routes`. `X-API-Version:1`,`{error,code,details?}`,`malformed→HTML400`,no `X-Request-ID`,**no global auth**,`X-API-Key` only `/api/env/decrypt`. 

## Actual registered route inventory (evidence; re-test concurrent)
`/api/agents`,`/api/agents/<id>`,`/api/agents/status`,`/api/agents/liveness`,`/api/agents/<key>/liveness`,`/api/agents/execution-status`,`/api/agent/toggle`,`/api/agents/<id>/provider`,`/api/agents/<id>/provider`DEL,`/api/agents/providers`,`/api/agents/update-model`,`/api/orchestrator/{plan,execute,status}`,`/api/agent-messages`,`/api/task-board`,`/api/agent-lifecycle*`, 
`/api/task`,`/api/tasks`,`/api/chat`,`/api/chat/send`,`/api/live-workspace/*`,`/api/live-workspace/{agents,events,files,events/stream,files/stream,file-change,file-changes,workspace,preview/start,preview/stop,task/<id>/start,task/<id>/complete,task/<id>/cancel,runner/status,task-executions,agents/invite,events...}`, 
`/api/workspace/{files,file,file-change,mkdir,git,git/init,settings,terminal,terminal/run,terminal/output,terminal/<id>/stop,terminal/<id>/input,chat,pty/sessions,pty/<id>/stream,pty/<id>/input,pty/<id>/resize,pty/<id>,cli-chat*,overview}` (`core.project_workspace`,`core.cli_agents`,`core.agent_lifecycle`,`core.tool_api`,`core.mcp_registry`), 
`/api/env`,`/api/env/<id>`,`/api/env/decrypt`,`/api/settings`,`/api/settings/reset`,`/api/settings...`, 
`/api/providers*` (`provider_api`),`/api/providers/{control-center/*,record,<id>/toggle,<id>/test,<id>/models,<id>/complete,<id>/quota-check,<id>/discover-models,available,...}`,`/api/agents/<id>/provider`,`/api-center`,`/api-center/provider/<id>`, 
`/api/projects`,`/api/projects/*`,`/api/projects/{create,rename,archive,restore,delete}`,`/api/projects/<proj>/git/*`,`/api/projects/<proj>/councils*`,`/api/projects/<proj>/skills*`,`/api/projects/<proj>/repositories*`, 
`/api/skills`,`/api/skills/<name>`,`/api/skills/import`,`/api/skills/validation-status`, 
`/api/repository-catalog`,`/api/repository-catalog/{categories,search,stats,<repo_name>}`,`/api/project-recommender`,`/api/repository-center`,`/repository-center`,`/skills`, 
`/api/tools`,`/api/tools/{categories,search,refresh,<id>,<id>/enable,<id>/health,<id>/install,<id>/permission}`,`/api/mcp*`, 
`/api/plan/preview`,`/api/projects/create`,`/api/upload`,`/api/library`,`/api/library/<path>`, 
`/api/workspace/cli-chat/*`,`/api/cli-agents/status`, 
`/health`,`/api/system/info`,`/api/system/vacuum`,`/api/timeline*`,`/api/timeline/clear`,`/api/library`, pages. 

**NOTE concurrent + NOT all verified.** Some called-not-routed below. 

## Frontend panels → APIs → contract (grounded; mismatches)
**`pipeline_init.html`**: `/api/agents`,`/api/agents/status`,`/api/providers`,`/api/projects`,`POST /api/projects`,`/api/live-workspace/agents/invite`,`/api/plan/preview`,`/api/project-recommender`,`/api/task`,`/api/upload`. **`POST /api/task no dispatch`; `/api/plan/preview 400` no atlas; `rec` key `request`.** 
**`activity.html`**: `/api/agents`,`/api/cli-agents/status`,`/api/live-workspace/agents`,`/api/live-workspace/events`,`/api/live-workspace/events/stream`,`/api/live-workspace/task-executions`,`/api/projects`,`/api/tasks`,`/api/workspace/cli-chat`,`/api/workspace/terminal`,`/api/workspace/terminal/output`,`/api/workspace/pty/sessions`,`/api/workspace/pty/<id>/stream`. **SSE not JSON; `/api/tasks` no scope.** 
**`live_workspace.html`**: `/api/workspace/*`,`/api/workspace/pty/*`,`/api/workspace/terminal/*`,`/api/workspace/cli-chat/*`,`/api/workspace/git`,`/api/workspace/git/init`,`/api/live-workspace/*`,`/api/agents`,`/api/agents/providers`,`/api/env`,`/api/projects`,`/api/task`,`/api/upload`,`/api/providers`,`/api/workspace/settings`,`/api/live-workspace/agents/invite`. **concurrent; `_monitor_pty`; `P0-6/8`.** 
**`team_chat.html`**: `/api/agents`,`/api/chat`,`/api/live-workspace/agents`,`/api/live-workspace/agents/invite`,`/api/live-workspace/events*`,`/api/live-workspace/task-executions`,`/api/projects`,**`/api/projects/<proj>/councils`,`/api/projects/<proj>/councils/<id>/vote`**,`/api/workspace/cli-chat`,`/api/workspace/pty/*`,`/api/workspace/terminal*`. **`councils` may not be routed.** 
**`skills_center.html`**: `/api/skills`,`/api/skills/<name>`,`/api/skills/import`,`/api/skills/validation-status`,`/api/projects`,`/api/projects/<proj>/skills/...`. **`skills` bugs.** 
**`repository_center.html`**: `/api/repository-catalog*`,`/api/project-recommender`,`/api/tools`,`/api/projects`,`/api/projects/<proj>/repositories/...`. **rec contract `request`+`deployment`.** 
**`git_center.html`**: `/api/workspace/git`,`/api/workspace/git/init`,`/api/projects/<proj>/git/{diff,github-status,push,secret-scan}`,`/api/projects`. **`/api/projects/<proj>/git/*` route status concurrent; push disabled.** 
**`api_center.html`**: `/api/providers*`,`/api/providers/control-center/*`,`/api/providers/models`,`/api-center`. **masked; `P0-1 workspaceApiKey`,`P0-9`,`AI_TEAM_SECRET`.** 
**`templates/playground`,`browser_lab`,`inspector_lab`,`war_room`,`test_center`,`git_center`,`skills_center`,`repository_center`.** honest. 

## Per contract (request/response; grounded; `PROPOSED` where not present)
- **`POST /api/task`** `{project,task}`→`{ok,message}` `pending`; **no dispatch.** 
- **`POST /api/orchestrator/execute`**... `PARTIAL`. 
- **`POST /api/skills/import`** `{name,description,commands,permissions,category,...}`→`{ok,skill}`; **`"shell"`→200 bug; `commands`; dup; type-500; `installed=1`.** 
- **`POST /api/env/decrypt`** `X-API-Key` + `{id|key,project}`→`{value}`; no-header→401; **bypassable `workspaceApiKey`.** 
- **`POST /api/settings`** `{key:value}`; `workspaceApiKey` in `VALID_SETTINGS`; **unauth; `P0-1`.** 
- **`GET /api/settings`.** `{...}`; **`workspaceApiKey`,`env_encryption_key`.** 
- **`POST /api/settings/reset`.** no confirm; unauth; `DELETE FROM settings`. 
- **`POST /api/project-recommender`.** `request`+`request_text`;→`{stack,why,repositories,resources,deployment,...verified}`; `rec.deploy` fixed concurrently; malformed. 
- **`GET /api/repository-catalog*`.** `{repositories,categories,total,verified_count}`; `<repo_name>`. 
- **`GET /api/tools`,`/api/tools/<id>`,`/api/tools/<id>/health`,`POST /api/tools/<id>/install`,`.../enable`,`.../permission`.** concurrent; `core.tool_registry`. 
- **`POST /api/workspace/terminal/run`.** `{project,command,timeout_sec}`→`202`; **`P0-6`.** `/input`,`/stop`,`/output`,`/terminal`,`_monitor_pty`. 
- **`GET /api/workspace/pty/sessions`,`POST`,`/stream`,`/input`,`/resize`,`DELETE`.** `PARTIAL`. 
- **`GET /api/workspace/git`,`POST /api/workspace/git/init`.** real; `/api/projects/<proj>/git/*` concurrent. `P0-4`. 
- **providers `PATCH`,`POST`,`GET`.** `enc:v1:`+`mask_secret`. `P0`. 

## Broken/missing/mismatched contracts (evidence; NOT faked)
`/api/projects/<proj>/git/*`,`/api/projects/<proj>/councils`,`/api/projects/<proj>/skills`,`/api/projects/<proj>/repositories`,`/api/mcp*`,`/api/workspace-inspect`,`/api/skills AUTO`,`/api/cloud*`,`/api/orchestrator` concurrent; `rec`,`skills`,`workspaceApiKey`,`malformed`,`X-Request-ID`,`schema`,`auth`,`error/loading/empty` partial,`theme`,`project=all`,`startswith`,`/api/tasks`,`/api/agent...`. 

## `PROPOSED` (labeled; not implemented; for CC/Agy)
`GET /api/projects/<id>/...` isolated; `POST /api/skills/<id>/enable|disable|validate`; `POST /api/mcp/<server>/invoke`+permission; `POST /api/env/decrypt` global-auth + don't expose `workspaceApiKey`; `GET /api/projects/<proj>/git/diff`; `POST .../push`+secret-scan+confirm; `/api/workspace-inspect`. **PROPOSED.**
