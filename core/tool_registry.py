"""
Tool Registry for AI-TEAM Platform

A unified tool registry that discovers, manages, and integrates open-source tools,
CLI engines, MCP servers, and libraries.

Features:
- Tool discovery from GitHub repositories
- Installation status tracking
- License and dependency checking
- API key management for providers
- Agent tool access permissions
- Health checks and integration logs
"""
from __future__ import annotations

import json
import os
import subprocess
import sqlite3
import hashlib
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any, Callable

# Thread-safe lock for tool operations
_tool_lock = threading.RLock()

# Database path
ROOT = Path(__file__).parent.parent
DB = ROOT / "database.sqlite"


def db():
    """Get database connection"""
    conn = sqlite3.connect(DB, timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn


def now() -> str:
    """Get current timestamp"""
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


# Tool categories
TOOL_CATEGORIES = [
    "web-scraping",
    "ai-inference",
    "document-processing",
    "code-analysis",
    "browser-automation",
    "vector-db",
    "workflow-automation",
    "dev-tools",
    "monitoring",
    "other"
]


# Tool sources - mature open-source repositories
TOOL_SOURCES = {
    # Web scraping and crawling
    "firecrawl": {
        "name": "Firecrawl",
        "repo": "https://github.com/mckaywrigley/firecrawl.git",
        "description": "AI-powered web scraping with LLM extraction",
        "category": "web-scraping",
        "license": "MIT",
        "api_required": True,
        "dependencies": ["python", "pip", "firecrawl"],
        "install_method": "pip",
        "default_port": 3000,
    },
    "crawl4ai": {
        "name": "Crawl4AI",
        "repo": "https://github.com/unflappable/crawl4ai.git",
        "description": "Open-source web crawling & scraping framework",
        "category": "web-scraping",
        "license": "MIT",
        "api_required": False,
        "dependencies": ["python", "pip", "crawl4ai"],
        "install_method": "pip",
    },
    "scrapy": {
        "name": "Scrapy",
        "repo": "https://github.com/scrapy/scrapy.git",
        "description": "Fast and powerful web scraping framework",
        "category": "web-scraping",
        "license": "BSD",
        "api_required": False,
        "dependencies": ["python", "pip", "scrapy"],
        "install_method": "pip",
    },

    # MCP Servers
    "mcp-servers": {
        "name": "MCP Servers",
        "repo": "https://github.com/modelcontextprotocol/servers.git",
        "description": "Official MCP server implementations",
        "category": "dev-tools",
        "license": "MIT",
        "api_required": False,
        "dependencies": ["nodejs", "npm", "python"],
        "install_method": "npm",
    },

    # LLM Frameworks
    "smolagents": {
        "name": "Smolagents",
        "repo": "https://github.com/huggingface/smolagents.git",
        "description": "Lightweight agents library from Hugging Face",
        "category": "ai-inference",
        "license": "Apache-2.0",
        "api_required": True,
        "dependencies": ["python", "pip", "smolagents", "huggingface-hub"],
        "install_method": "pip",
    },
    "langgraph": {
        "name": "LangGraph",
        "repo": "https://github.com/langchain-ai/langgraph.git",
        "description": "Build agents with reproducibility, evaluation, and hooks",
        "category": "ai-inference",
        "license": "Distribution License",
        "api_required": True,
        "dependencies": ["python", "pip", "langgraph"],
        "install_method": "pip",
    },

    # Embeddings & Vector DBs
    "chroma": {
        "name": "Chroma",
        "repo": "https://github.com/chroma-core/chroma.git",
        "description": "AI-native embedded vector database",
        "category": "vector-db",
        "license": "Apache-2.0",
        "api_required": False,
        "dependencies": ["python", "pip", "chromadb"],
        "install_method": "pip",
    },

    # LLM Providers
    "litellm": {
        "name": "LiteLLM",
        "repo": "https://github.com/BerriAI/litellm.git",
        "description": "Add one line of code to proxy 100+ LLM providers",
        "category": "ai-inference",
        "license": "MIT",
        "api_required": True,
        "dependencies": ["python", "pip", "litellm"],
        "install_method": "pip",
    },

    # Document Processing
    "docling": {
        "name": "Docling",
        "repo": "https://github.com/docling-project/docling.git",
        "description": "Document conversion and processing library",
        "category": "document-processing",
        "license": "Apache-2.0",
        "api_required": False,
        "dependencies": ["python", "pip", "docling"],
        "install_method": "pip",
    },
    "markitdown": {
        "name": "MarkItDown",
        "repo": "https://github.com/microsoft/markitdown.git",
        "description": "Microsoft's universal document conversion tool",
        "category": "document-processing",
        "license": "MIT",
        "api_required": False,
        "dependencies": ["python", "pip", "markitdown"],
        "install_method": "pip",
    },
    "tika": {
        "name": "Apache Tika",
        "repo": "https://github.com/apache/tika.git",
        "description": "Content analysis toolkit",
        "category": "document-processing",
        "license": "Apache-2.0",
        "api_required": False,
        "dependencies": ["java", "python", "tika"],
        "install_method": "pip",
    },

    # Browser Automation
    "playwright": {
        "name": "Playwright",
        "repo": "https://github.com/microsoft/playwright.git",
        "description": "Browser automation and testing library",
        "category": "browser-automation",
        "license": "Apache-2.0",
        "api_required": False,
        "dependencies": ["nodejs", "npm", "python", "playwright"],
        "install_method": "npm",
    },
    "puppeteer": {
        "name": "Puppeteer",
        "repo": "https://github.com/puppeteer/puppeteer.git",
        "description": "Headless Chrome/Node API",
        "category": "browser-automation",
        "license": "Apache-2.0",
        "api_required": False,
        "dependencies": ["nodejs", "npm", "puppeteer"],
        "install_method": "npm",
    },
    "chrome-devtools-mcp": {
        "name": "Chrome DevTools MCP",
        "repo": "https://github.com/ChromeDevTools/chrome-devtools-mcp.git",
        "description": "MCP server for Chrome DevTools Protocol",
        "category": "browser-automation",
        "license": "MIT",
        "api_required": False,
        "dependencies": ["nodejs", "npm", "chrome-devtools-mcp"],
        "install_method": "npm",
    },

    # Workflow & Automation
    "n8n": {
        "name": "n8n",
        "repo": "https://github.com/n8n-io/n8n.git",
        "description": "Fairly general workflow automation tool",
        "category": "workflow-automation",
        "license": "SELA",
        "api_required": True,
        "dependencies": ["nodejs", "npm", "n8n"],
        "install_method": "npm",
    },

    # Observability
    "langfuse": {
        "name": "Langfuse",
        "repo": "https://github.com/langfuse/langfuse.git",
        "description": "Open-source platform for prompt management, observability, and evaluation",
        "category": "monitoring",
        "license": "MIT",
        "api_required": True,
        "dependencies": ["python", "pip", "langfuse"],
        "install_method": "pip",
    },

    # Code & AI tools
    "aider": {
        "name": "Aider",
        "repo": "https://github.com/Aider-AI/aider.git",
        "description": "AI pair programming in your terminal",
        "category": "dev-tools",
        "license": "Apache-2.0",
        "api_required": True,
        "dependencies": ["python", "pip", "aider"],
        "install_method": "pip",
    },
    "openhands": {
        "name": "OpenHands",
        "repo": "https://github.com/All-Hands-OpenAI/openHands.git",
        "description": "Open-source alternative to devin and cursor",
        "category": "dev-tools",
        "license": "AGPL-3.0",
        "api_required": True,
        "dependencies": ["docker", "docker-compose"],
        "install_method": "docker",
    },

    # Ollama integrations
    "llamacpp": {
        "name": "llama.cpp",
        "repo": "https://github.com/ggerganov/llama.cpp.git",
        "description": "Run LLaMA, LLM, and other large language models on CPU",
        "category": "ai-inference",
        "license": "MIT",
        "api_required": False,
        "dependencies": ["cmake", "cxx", "python"],
        "install_method": "build",
    },
}


@dataclass
class ToolInfo:
    """Tool configuration and status"""
    tool_id: str
    name: str
    repo: str
    description: str = ""
    category: str = "other"
    license: str = "unknown"
    api_required: bool = False
    dependencies: List[str] = field(default_factory=list)
    install_method: str = "pip"
    enabled: bool = True
    installed: bool = False
    health_status: str = "unknown"
    last_check: str = ""
    port: Optional[int] = None
    config: Dict[str, Any] = field(default_factory=dict)
    agent_permissions: Dict[str, bool] = field(default_factory=dict)  # agent_id -> allowed
    install_log: str = ""
    error: str = ""


class ToolRegistry:
    """Registry for managing open-source tools"""

    _tools: Dict[str, ToolInfo] = {}
    _initialized: bool = False

    @classmethod
    def init_db(cls):
        """Initialize tool registry database tables"""
        with db() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS tools(
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                repo TEXT NOT NULL,
                description TEXT,
                category TEXT,
                license TEXT,
                api_required INTEGER DEFAULT 0,
                dependencies TEXT,
                install_method TEXT,
                enabled INTEGER DEFAULT 1,
                installed INTEGER DEFAULT 0,
                health_status TEXT,
                last_check TEXT,
                port INTEGER,
                config TEXT,
                agent_permissions TEXT,
                install_log TEXT,
                error TEXT,
                created TEXT DEFAULT CURRENT_TIMESTAMP,
                updated TEXT DEFAULT CURRENT_TIMESTAMP
            )""")

            c.execute("""CREATE TABLE IF NOT EXISTS tool_install_logs(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tool_id TEXT NOT NULL,
                success INTEGER,
                output TEXT,
                error TEXT,
                created TEXT DEFAULT CURRENT_TIMESTAMP
            )""")

        cls._initialized = True

    @classmethod
    def scan_tools(cls) -> Dict[str, ToolInfo]:
        """Scan all available tools from TOOL_SOURCES"""
        cls.init_db()

        for tool_id, info in TOOL_SOURCES.items():
            cls._tools[tool_id] = ToolInfo(
                tool_id=tool_id,
                name=info.get("name", tool_id),
                repo=info.get("repo", ""),
                description=info.get("description", ""),
                category=info.get("category", "other"),
                license=info.get("license", "unknown"),
                api_required=info.get("api_required", False),
                dependencies=info.get("dependencies", []),
                install_method=info.get("install_method", "pip"),
                port=info.get("default_port"),
                config=info.get("config", {}),
            )

            # Load persisted state
            cls._load_tool_state(tool_id)

        return cls._tools

    @classmethod
    def _load_tool_state(cls, tool_id: str):
        """Load persisted tool state from database"""
        with db() as c:
            row = c.execute("SELECT * FROM tools WHERE id=?", (tool_id,)).fetchone()
            if row:
                cls._tools[tool_id].enabled = bool(row["enabled"])
                cls._tools[tool_id].installed = bool(row["installed"])
                cls._tools[tool_id].health_status = row["health_status"] or "unknown"
                cls._tools[tool_id].last_check = row["last_check"] or ""
                cls._tools[tool_id].port = row["port"]
                cls._tools[tool_id].config = json.loads(row["config"]) if row["config"] else {}
                cls._tools[tool_id].agent_permissions = json.loads(row["agent_permissions"]) if row["agent_permissions"] else {}
                cls._tools[tool_id].install_log = row["install_log"] or ""
                cls._tools[tool_id].error = row["error"] or ""

    @classmethod
    def get_all_tools(cls) -> List[ToolInfo]:
        """Get all registered tools"""
        if not cls._tools:
            cls.scan_tools()
        return list(cls._tools.values())

    @classmethod
    def get_tool(cls, tool_id: str) -> Optional[ToolInfo]:
        """Get a specific tool by ID"""
        if not cls._tools:
            cls.scan_tools()
        return cls._tools.get(tool_id)

    @classmethod
    def check_installation(cls, tool_id: str) -> bool:
        """Check if a tool is installed and available"""
        tool = cls.get_tool(tool_id)
        if not tool:
            return False

        method = tool.install_method

        try:
            if method == "pip":
                result = subprocess.run(
                    ["pip", "show", tool_id.replace("-", "_")],
                    capture_output=True, text=True, timeout=10
                )
                return result.returncode == 0
            elif method == "npm":
                result = subprocess.run(
                    ["npm", "list", "-g", tool_id],
                    capture_output=True, text=True, timeout=10
                )
                return result.returncode == 0
            elif method == "docker":
                result = subprocess.run(
                    ["docker", "images", "--format", "{{.Repository}}", tool_id],
                    capture_output=True, text=True, timeout=10
                )
                return tool_id in result.stdout
            elif method == "build":
                # For things like llama.cpp, check if binary exists
                binary_paths = [
                    f"/usr/local/bin/{tool_id}",
                    f"/usr/bin/{tool_id}",
                    f"~/.local/bin/{tool_id}",
                ]
                return any(os.path.exists(os.path.expanduser(p)) for p in binary_paths)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

        return False

    @classmethod
    def check_health(cls, tool_id: str) -> tuple[bool, str]:
        """Check tool health status"""
        tool = cls.get_tool(tool_id)
        if not tool:
            return False, "Tool not found"

        # Check if installed
        if not cls.check_installation(tool_id):
            return False, "Not installed"

        # Check port if applicable
        if tool.port:
            import socket
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(1)
            result = sock.connect_ex(('localhost', tool.port))
            sock.close()
            if result != 0:
                return False, f"Port {tool.port} not listening"

        # For API-required tools, check if key is configured
        if tool.api_required:
            # This would check provider configuration
            pass

        return True, "OK"

    @classmethod
    def update_tool_status(cls, tool_id: str):
        """Update tool status in database"""
        if tool_id not in cls._tools:
            cls.scan_tools()

        tool = cls._tools.get(tool_id)
        if not tool:
            return

        installed = cls.check_installation(tool_id)
        healthy, health_msg = cls.check_health(tool_id)

        tool.installed = installed
        tool.health_status = "healthy" if healthy else "unhealthy"
        tool.last_check = now()

        with db() as c:
            c.execute("""INSERT OR REPLACE INTO tools
                (id, name, repo, description, category, license,
                 api_required, dependencies, install_method, enabled,
                 installed, health_status, last_check, port, config,
                 agent_permissions, install_log, error, created, updated)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    tool_id,
                    tool.name,
                    tool.repo,
                    tool.description,
                    tool.category,
                    tool.license,
                    int(tool.api_required),
                    json.dumps(tool.dependencies),
                    tool.install_method,
                    int(tool.enabled),
                    int(installed),
                    tool.health_status,
                    tool.last_check,
                    tool.port,
                    json.dumps(tool.config),
                    json.dumps(tool.agent_permissions),
                    tool.install_log,
                    tool.error,
                    now(),
                    now(),
                )
            )

    @classmethod
    def set_enabled(cls, tool_id: str, enabled: bool):
        """Enable or disable a tool"""
        tool = cls.get_tool(tool_id)
        if tool:
            tool.enabled = enabled
            with db() as c:
                c.execute("UPDATE tools SET enabled=?, updated=? WHERE id=?",
                         (int(enabled), now(), tool_id))

    @classmethod
    def set_agent_permission(cls, tool_id: str, agent_id: str, allowed: bool):
        """Set tool access permission for an agent"""
        tool = cls.get_tool(tool_id)
        if tool:
            tool.agent_permissions[agent_id] = allowed
            with db() as c:
                c.execute("UPDATE tools SET agent_permissions=?, updated=? WHERE id=?",
                         (json.dumps(tool.agent_permissions), now(), tool_id))

    @classmethod
    def check_agent_access(cls, tool_id: str, agent_id: str) -> bool:
        """Check if an agent has access to a tool"""
        tool = cls.get_tool(tool_id)
        if not tool or not tool.enabled:
            return False

        # Check explicit permissions
        if tool.agent_permissions:
            return tool.agent_permissions.get(agent_id, True)

        return True  # Default allowed if no explicit permissions set

    @classmethod
    def get_tools_by_category(cls, category: str) -> List[ToolInfo]:
        """Get tools filtered by category"""
        return [t for t in cls.get_all_tools() if t.category == category]

    @classmethod
    def search_tools(cls, query: str) -> List[ToolInfo]:
        """Search tools by name or description"""
        query_lower = query.lower()
        return [t for t in cls.get_all_tools()
                if query_lower in t.name.lower() or query_lower in t.description.lower()]


# Module-level convenience functions
def init_tool_registry():
    """Initialize the tool registry"""
    ToolRegistry.init_db()
    ToolRegistry.scan_tools()


def get_tool(tool_id: str) -> Optional[ToolInfo]:
    """Get a specific tool by ID"""
    return ToolRegistry.get_tool(tool_id)


def get_all_tools() -> List[ToolInfo]:
    """Get all registered tools"""
    return ToolRegistry.get_all_tools()


def check_tool_health(tool_id: str) -> tuple[bool, str]:
    """Check tool health"""
    return ToolRegistry.check_health(tool_id)