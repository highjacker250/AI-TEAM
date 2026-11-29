# AI-TEAM Frontend Consolidation Plan (Document Only — Zero Deletions)

**Author:** Antigravity (Exclusive Frontend Owner)  
**Date:** 2026-11-29  
**Approval Gate:** **No template file or route will be deleted until the Project Owner explicitly approves each removal/redirect.**

---

## 1. The <= 8 Canonical Navigation Hubs

Consolidating AI-TEAM's navigation into **8 clear, mobile-friendly hubs** eliminates scattered links and duplicate pages while preserving deep engineering functionality inside tabbed sub-views:

| # | Canonical Hub | Canonical Route & Template | What Lives Here |
|---|---|---|---|
| **1** | **Home & New Project** | `/` (`dashboard.html`) + `/pipeline-init` (`pipeline_init.html`) | Command Center overview, Idea -> Requirements -> Blueprint -> Task Board New Project wizard, Quick Project Launch. |
| **2** | **Projects** | `/projects` (`projects.html`) | Project library, archive/restore/rename/delete, per-project launch links. |
| **3** | **Playground (IDE)** | `/live-workspace` (`live_workspace.html`) | File Explorer, Code Editor, Live PTY Interactive Terminal, CLI Chat, Preview Frame, Git Status Drawer. |
| **4** | **War Room & Council** | `/team-chat` (`team_chat.html`) | Project-isolated Team Chat, Agent-to-Agent Handoffs, Councils, Voting (`YES/NO/ABSTAIN/BLOCK`) & Owner Approval Gate. |
| **5** | **Task Board** | `/task-execution` (`task_execution.html`) | 6-lane Kanban / List Execution Board (`Queued`, `Assigned`, `Running`, `Review`, `Completed`, `Failed`), runner control. |
| **6** | **Agent Control** | `/agent-config` (`agent_config.html`) | CLI Runtime Discovery/Auth (`/api/cli-agents/status`, `/api/agents/status`), Built-in + Custom Agent Builder, Logs & Provider Bindings. |
| **7** | **Activity & Runtime** | `/activity` (`activity.html`) | Live Agent Coding + Terminal Output monitor, Event Stream, Audit Trail, Error Inspector. |
| **8** | **Platform Hub & Settings** | `/api-center`, `/repository-center`, `/skills`, `/env`, `/settings` | Collapsible "Hub & Config" group: Models/Provider Hub (`api_center.html`, `provider_detail.html`), Ecosystem (Repo Library, Skills, Tools/MCP, Knowledge Base), Env & Security Settings. |

---

## 2. Explicit Classification of Duplicate & Legacy Templates

| Template File | Current Route | Decision | Target Canonical Hub | Reasoning & Migration Notes (Owner Approval Required Before Removal) |
|---|---|---|---|---|
| `templates/agents.html` | `/agents` | **MERGE INTO `/agent-config`** (`agent_config.html`) | Hub #6: Agent Control | Duplicates Agent Fleet & Custom Agent Builder. Merge `/api/custom-agents` CRUD & `/api/agents/<key>/start\|stop` controls cleanly into `agent_config.html`, then replace `/agents` with HTTP 302 redirect -> `/agent-config`. |
| `templates/agent-messages.html` | `/agent-messages` | **MERGE INTO `/team-chat`** (`team_chat.html`) | Hub #4: War Room & Council | Duplicates agent-to-agent messaging using in-memory `/api/agent-messages`. Once Claude unifies persisted War Room endpoints, absorb direct-agent threads + SSE stream into `team_chat.html` and redirect `/agent-messages` -> `/team-chat`. |
| `templates/task-board.html` | `/task-board` | **MERGE INTO `/task-execution`** (`task_execution.html`) | Hub #5: Task Board | Duplicates task board using in-memory `/api/task-board`. Merge orchestrator-board task creation/filtering cleanly into `task_execution.html`, then redirect `/task-board` -> `/task-execution`. |
| `templates/terminal-coder.html` | `/terminal-coder` | **MERGE INTO `/live-workspace`** (`live_workspace.html`) | Hub #3: Playground (IDE) | Subset of `live_workspace.html`'s Terminal Coder + Planner + PTY workflow. Once approved, redirect `/terminal-coder` -> `/live-workspace`. |
| `templates/playground.html` | Unrouted (orphan duplicate) | **MERGE INTO `/live-workspace`** (`live_workspace.html`) | Hub #3: Playground (IDE) | Early OpenCode scaffold duplicating `/live-workspace` files + task dispatch + diff layout. Harvest clean layout ideas into `live_workspace.html`, then **REMOVE** `playground.html` upon owner approval. |
| `templates/war_room.html` | Unrouted (orphan duplicate) | **MERGE INTO `/team-chat`** (`team_chat.html`) | Hub #4: War Room & Council | Early OpenCode scaffold duplicating `/team-chat` + `/agent-messages`. Incorporate `@mention` / Council panel design into `team_chat.html` once backend War Room/Council API lands, then **REMOVE** `war_room.html` upon owner approval. |
| `templates/tools.html` | Unrouted (404 in `app.py`; `/api/tools` crashes 500) | **KEEP** (or tab inside Hub #8 `/skills` once `/api/tools` fixed) | Hub #8: Platform Hub (`/skills` or `/tools`) | Covers distinct domain (`core/tool_registry.py` tool installation, license, port health, agent permissions). Keep as dedicated page/tab once Claude fixes `20 values for 19 columns` SQL bug & mounts `/tools`. |
| `templates/new_base.html` | Unrouted legacy | **REMOVE** | N/A | Obsolete pre-D001/D005 base template with dead `/api/search` endpoint; superseded completely by `templates/base.html`. Safe to remove after owner sign-off. |

*(Preserved separate modular future-hub templates until their Claude backend contracts land: `git_center.html` [Hub #3/#8], `browser_lab.html` [Hub #3/#8], `inspector_lab.html` [Hub #8].)*
