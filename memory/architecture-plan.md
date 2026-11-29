---
name: architecture-plan
description: Full integration plan for AI-TEAM multi-agent system
metadata:
  type: project
---

# AI-TEAM Full Integration Architecture

## Overview
Connecting all available CLI agents (Claude Code, Antigravity, OpenCode, Gemini, Qwen) into a unified system with a central orchestrator, agent-to-agent communication, shared workspace, and Terminal Coder AI.

## Core Components

### 1. Agent Registry & Detection
- Enhanced `_probe_agent_availability` in `agent_lifecycle.py` to detect all 6 agents
- Real process connection status (not simulated)
- Health checks and auth status for each agent

### 2. Central Orchestrator
- `api/orchestrator/plan` - Parse user requests into execution plans
- `api/orchestrator/execute` - Plan execution with agent assignment
- `api/orchestrator/status` - Current execution status
- Automatic agent selection based on task type and availability

### 3. Agent-to-Agent Communication
- **Shared task board**: `api/task-board/` - CRUD for tasks
- **Agent messages**: `api/agent-messages/` - Send/receive messages between agents
- **Task handoffs**: Format for passing tasks between agents with context
- **Shared context**: Project files, requirements, decisions stored centrally

### 4. Shared Project Workspace
- Project context access for all agents
- `TEAM_RULES.md`, `MASTER_PLAN.md`, `TASK_BOARD.md`, `SHARED_MEMORY.md`, `DECISIONS.md`
- File ownership and edit conflict prevention
- Project-scoped conversation persistence

### 5. Custom Agent Builder
- Database: `custom_agents` table
- CRUD APIs: create, edit, delete, duplicate
- UI: Agents page with agent configuration
- Permissions: Tool/permission selection
- Project assignment and conversation history

### 6. Terminal Coder AI
- Project selection and AI task prompt
- AI-powered code inspection and planning
- Code generation/editing with approval/reject
- Real terminal execution with PTY
- Build/test workflow
- Debugging and error recovery
- Live progress/output streaming (SSE)
- Cancellation and resume

### 7. Website Integration
- New navigation: Overview, AI Chat, Agents, Agent Builder, Terminal Coder AI, Live Terminal, Task Board, Agent Messages, Project Files, Activity Logs, Settings
- Mobile-first responsive design
- Consistent UI across all pages

### 8. Resource Management
- Concurrent model execution limits
- Task queue with prioritization
- Hung process detection and cleanup
- Safe timeouts per agent/model
- Memory awareness for Termux environment

### 9. Persistence
- Enhanced database schema
- Agents, settings, tasks, messages, sessions, logs
- Server restart recovery
- Agent memory and task history

### 10. Implementation Rules
- Reuse existing architecture where possible
- No duplicate systems
- Existing user data preserved
- API routes properly integrated
- Authentication, permissions, project isolation maintained
- Mobile UI routes verified

## Files to Modify/Create

### Modified:
- `core/agent_lifecycle.py` - Enhanced orchestrator, communication
- `core/project_workspace.py` - Enhanced PTY, terminal, workspace
- `app.py` - New route registration, provider management
- `database.sqlite` - New tables for communication, tasks, agents

### Created:
- `core/orchestrator.py` - Central task planner and executor
- `core/agent_communication.py` - Agent-to-agent messaging
- `core/task_board.py` - Shared task board system
- `templates/agents.html` - Agent builder/manager UI
- `templates/terminal-coder.html` - Terminal Coder AI UI
- `templates/task-board.html` - Shared task board UI
- `templates/agent-messages.html` - Agent messages UI

## API Endpoints Summary

### Orchestrator:
- `POST /api/orchestrator/plan` - Parse request into plan
- `POST /api/orchestrator/execute` - Execute plan
- `GET /api/orchestrator/status` - Execution status

### Agent Registry:
- `GET /api/agents` - All agents status
- `POST /api/agents/<key>/start` - Start agent session
- `POST /api/agents/<key>/stop` - Stop agent session
- `GET /api/agents/<key>/liveness` - Agent liveness

### Agent Communication:
- `GET/POST /api/task-board` - Task board CRUD
- `GET/POST /api/agent-messages` - Send/receive messages
- `GET/POST /api/shared-context` - Project context

### Custom Agent Builder:
- `GET/POST /api/custom-agents` - Custom agent CRUD
- `GET /api/custom-agents/<id>` - Get agent details

### Terminal Coder AI:
- `GET/POST /api/terminal-coder` - Workspace task management
- `GET/POST /api/terminal-coder/run` - Execute coding task
- `GET /api/terminal-coder/stream` - Live output streaming

### Website Routes:
- `/agents` - Agent builder/manager
- `/terminal-coder` - Terminal Coder AI
- `/task-board` - Shared task board
- `/agent-messages` - Agent messages

## Verification Checklist
- [ ] All 6 agents detected and status-checked
- [ ] Orchestrator can parse and execute user requests
- [ ] Agent-to-agent messaging works
- [ ] Shared task board functional
- [ ] Custom agent create/edit/delete works
- [ ] Terminal Coder AI task execution works
- [ ] PTY interactive input/output works
- [ ] SSE streaming verified
- [ ] Project isolation verified
- [ ] Mobile UI routes work
- [ ] Tests pass in isolation