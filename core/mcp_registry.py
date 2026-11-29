"""
MCP (Model Context Protocol) Registry Module

Provides integration framework for MCP servers and tools.
Enables AI agents to discover, invoke, and manage external tools/services.
"""
from __future__ import annotations

import json
import sqlite3
import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any, Callable

ROOT = Path(__file__).parent.parent
DB = ROOT / "database.sqlite"


def db():
    """Get database connection with proper settings"""
    conn = sqlite3.connect(DB, timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn


def now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


@dataclass
class MCPTool:
    """Represents an MCP tool that can be invoked by agents"""
    tool_id: str
    name: str
    description: str
    input_schema: Dict[str, Any] = field(default_factory=dict)
    output_schema: Dict[str, Any] = field(default_factory=dict)
    handler: Optional[Callable] = None
    enabled: bool = True
    category: str = "general"
    tags: List[str] = field(default_factory=list)
    last_used: Optional[str] = None
    usage_count: int = 0
    created: str = field(default_factory=now)
    updated: str = field(default_factory=now)


@dataclass
class MCPServer:
    """Represents an MCP server that provides tools"""
    server_id: str
    name: str
    description: str
    command: str
    args: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    status: str = "stopped"  # stopped, starting, running, error
    last_error: Optional[str] = None
    port: Optional[int] = None
    pid: Optional[int] = None
    tools: List[MCPTool] = field(default_factory=list)
    created: str = field(default_factory=now)
    updated: str = field(default_factory=now)


class MCPRegistry:
    """Registry for MCP servers and tools"""

    _servers: Dict[str, MCPServer] = {}
    _tools: Dict[str, MCPTool] = {}

    @classmethod
    def init_db(cls):
        """Initialize MCP registry database tables"""
        with db() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS mcp_servers(
                server_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT,
                command TEXT NOT NULL,
                args TEXT,
                env TEXT,
                enabled INTEGER DEFAULT 1,
                status TEXT DEFAULT 'stopped',
                last_error TEXT,
                port INTEGER,
                pid INTEGER,
                created TEXT DEFAULT CURRENT_TIMESTAMP,
                updated TEXT DEFAULT CURRENT_TIMESTAMP
            )""")

            c.execute("""CREATE TABLE IF NOT EXISTS mcp_tools(
                tool_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT,
                input_schema TEXT,
                output_schema TEXT,
                handler TEXT,
                enabled INTEGER DEFAULT 1,
                category TEXT,
                tags TEXT,
                last_used TEXT,
                usage_count INTEGER DEFAULT 0,
                server_id TEXT,
                created TEXT DEFAULT CURRENT_TIMESTAMP,
                updated TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (server_id) REFERENCES mcp_servers(server_id)
            )""")

            c.execute("CREATE INDEX IF NOT EXISTS idx_tools_server ON mcp_tools(server_id)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_tools_category ON mcp_tools(category)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_servers_status ON mcp_servers(status)")

    @classmethod
    def register_server(cls, name: str, command: str,
                        args: Optional[List[str]] = None,
                        env: Optional[Dict[str, str]] = None,
                        port: Optional[int] = None) -> MCPServer:
        """Register a new MCP server"""
        server_id = hashlib.sha256(f"{name}:{command}".encode()).hexdigest()[:16]
        args_json = json.dumps(args or [])
        env_json = json.dumps(env or {})

        server = MCPServer(
            server_id=server_id,
            name=name,
            description=f"MCP server: {name}",
            command=command,
            args=args or [],
            env=env or {},
            port=port
        )

        with db() as c:
            c.execute("""INSERT OR REPLACE INTO mcp_servers
                (server_id, name, description, command, args, env, enabled, status, port, created, updated)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (server_id, name, server.description, command, args_json, env_json,
                 1, "stopped", port, now(), now())
            )

        cls._servers[server_id] = server
        return server

    @classmethod
    def register_tool(cls, name: str, description: str,
                      input_schema: Dict[str, Any],
                      output_schema: Dict[str, Any],
                      handler: Callable,
                      category: str = "general",
                      tags: Optional[List[str]] = None,
                      server_id: Optional[str] = None) -> MCPTool:
        """Register a new tool"""
        tool_id = hashlib.sha256(f"{name}:{server_id or 'local'}".encode()).hexdigest()[:16]

        tool = MCPTool(
            tool_id=tool_id,
            name=name,
            description=description,
            input_schema=input_schema,
            output_schema=output_schema,
            handler=handler,
            category=category,
            tags=tags or []
        )

        with db() as c:
            c.execute("""INSERT OR REPLACE INTO mcp_tools
                (tool_id, name, description, input_schema, output_schema, handler,
                 enabled, category, tags, server_id, created, updated)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (tool_id, name, description, json.dumps(input_schema), json.dumps(output_schema),
                 handler.__name__ if handler else None, 1, category, json.dumps(tags or []),
                 server_id, now(), now())
            )

        cls._tools[tool_id] = tool
        return tool

    @classmethod
    def invoke_tool(cls, tool_id: str, arguments: Dict[str, Any], agent_id: Optional[str] = None, permissions: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Invoke an MCP tool by ID with permission checking.

        Args:
            tool_id: The ID of the tool to invoke
            arguments: The arguments to pass to the tool handler
            agent_id: Optional agent identifier for permission checking
            permissions: Optional dict with 'allowed_agents' (list) or 'denied_agents' (list)

        Returns:
            Dict with 'success' and 'result' or 'error' keys
        """
        tool = cls._tools.get(tool_id)
        if not tool or not tool.handler:
            return {"error": f"Tool {tool_id} not found or not invocable", "success": False}

        # Security: Must provide an agent_id for permission checking.
        # Tools cannot be invoked without explicit caller identity.
        if agent_id is None:
            return {"error": f"Tool {tool_id} invocation requires agent_id for permission checking", "success": False}

        # Check if tool is disabled first
        if not tool.enabled:
            return {"error": f"Tool {tool_id} is disabled", "success": False}

        # Permission check: verify access
        # Check explicit deny list
        denied_agents = permissions.get("denied_agents", []) if permissions else []
        if agent_id in denied_agents:
            return {"error": f"Agent {agent_id} is explicitly denied access to tool {tool_id}", "success": False}

        # Check explicit allow list (if configured, agent must be in it)
        allowed_agents = permissions.get("allowed_agents") if permissions else None
        if allowed_agents is not None and agent_id not in allowed_agents:
            return {"error": f"Agent {agent_id} is not authorized to invoke tool {tool_id}", "success": False}

        # Also check tool-level agent_permissions if defined
        if hasattr(tool, 'agent_permissions') and tool.agent_permissions:
            # Check if agent is explicitly denied
            if tool.agent_permissions.get(agent_id) is False:
                return {"error": f"Agent {agent_id} not authorized to invoke tool {tool_id}", "success": False}

        try:
            # Update usage stats
            with db() as c:
                c.execute("""UPDATE mcp_tools SET usage_count = usage_count + 1,
                    last_used = ? WHERE tool_id = ?""",
                    (now(), tool_id))

            result = tool.handler(**arguments)
            return {"result": result, "success": True}
        except Exception as e:
            return {"error": str(e), "success": False}

    @classmethod
    def list_tools(cls, category: Optional[str] = None,
                   enabled_only: bool = True) -> List[MCPTool]:
        """List all registered tools, optionally filtered"""
        query = "SELECT * FROM mcp_tools WHERE 1=1"
        params = []

        if category:
            query += " AND category=?"
            params.append(category)
        if enabled_only:
            query += " AND enabled=1"

        with db() as c:
            rows = c.execute(query, params).fetchall()

        return [MCPTool(
            tool_id=row['tool_id'],
            name=row['name'],
            description=row['description'],
            input_schema=json.loads(row['input_schema'] or '{}'),
            output_schema=json.loads(row['output_schema'] or '{}'),
            enabled=bool(row['enabled']),
            category=row['category'],
            tags=json.loads(row['tags'] or '[]'),
            last_used=row['last_used'],
            usage_count=row['usage_count'],
            created=row['created']
        ) for row in rows]

    @classmethod
    def get_tool(cls, tool_id: str) -> Optional[MCPTool]:
        """Get a tool by ID"""
        if tool_id in cls._tools:
            return cls._tools[tool_id]

        with db() as c:
            row = c.execute(
                "SELECT * FROM mcp_tools WHERE tool_id=?", (tool_id,)
            ).fetchone()

        if row:
            return MCPTool(
                tool_id=row['tool_id'],
                name=row['name'],
                description=row['description'],
                input_schema=json.loads(row['input_schema'] or '{}'),
                output_schema=json.loads(row['output_schema'] or '{}'),
                enabled=bool(row['enabled']),
                category=row['category'],
                tags=json.loads(row['tags'] or '[]'),
                last_used=row['last_used'],
                usage_count=row['usage_count'],
                created=row['created']
            )
        return None

    @classmethod
    def list_servers(cls, status: Optional[str] = None) -> List[MCPServer]:
        """List all registered servers"""
        query = "SELECT * FROM mcp_servers WHERE 1=1"
        params = []

        if status:
            query += " AND status=?"
            params.append(status)

        with db() as c:
            rows = c.execute(query, params).fetchall()

        return [MCPServer(
            server_id=row['server_id'],
            name=row['name'],
            description=row['description'],
            command=row['command'],
            args=json.loads(row['args'] or '[]'),
            env=json.loads(row['env'] or '{}'),
            enabled=bool(row['enabled']),
            status=row['status'],
            last_error=row['last_error'],
            port=row['port'],
            pid=row['pid'],
            created=row['created']
        ) for row in rows]


# Built-in tool registry for common operations
def register_builtin_tools():
    """Register built-in tools for file operations, project management, etc."""
    registry = MCPRegistry

    # File system tools
    def read_file(path: str) -> Dict[str, Any]:
        p = Path(path)
        if not p.exists():
            return {"error": f"File not found: {path}"}
        return {"content": p.read_text(), "size": p.stat().st_size}

    def write_file(path: str, content: str) -> Dict[str, Any]:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return {"path": path, "written": True}

    def list_files(directory: str, pattern: str = "*") -> List[str]:
        p = Path(directory)
        if not p.exists():
            return []
        return [str(f) for f in p.rglob(pattern)]

    # Register tools
    registry.register_tool(
        name="read_file",
        description="Read a file from the filesystem",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path to read"}
            },
            "required": ["path"]
        },
        output_schema={"type": "object"},
        handler=read_file,
        category="filesystem",
        tags=["read", "file"]
    )

    registry.register_tool(
        name="write_file",
        description="Write content to a file",
        input_schema={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path to write"},
                "content": {"type": "string", "description": "Content to write"}
            },
            "required": ["path", "content"]
        },
        output_schema={"type": "object"},
        handler=write_file,
        category="filesystem",
        tags=["write", "file"]
    )

    registry.register_tool(
        name="list_files",
        description="List files in a directory",
        input_schema={
            "type": "object",
            "properties": {
                "directory": {"type": "string", "description": "Directory to list"},
                "pattern": {"type": "string", "description": "Glob pattern", "default": "*"}
            },
            "required": ["directory"]
        },
        output_schema={"type": "array"},
        handler=list_files,
        category="filesystem",
        tags=["list", "directory"]
    )


# Initialize on import
MCPRegistry.init_db()
register_builtin_tools()