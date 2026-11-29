"""
AI Team Core Modules
"""
from .knowledge_base import KnowledgeBase, Document, DocumentChunk
from .knowledge_base import (
    init_knowledge_base,
    index_file,
    index_git_repo,
    search_knowledge,
    get_document,
    list_documents,
    get_project_context,
)
from .mcp_registry import MCPRegistry, MCPTool, MCPServer
from .project_workspace import project_workspace, init_project_workspace_tables
from .cli_agents import cli_agents_bp, get_all_cli_agents_status, init_cli_agent_tables
from .agent_lifecycle import agent_lifecycle, initialize_all_agents, shutdown_all_agents
from .tool_api import tool_api
from .repository_catalog import get_catalog, get_categories, get_repo, search, stats
from .project_recommender import recommend, Recommendation

# Store module references for direct access (avoid Blueprint shadowing)
_core_cli_agents_module = __import__('core.cli_agents', fromlist=[''])
_core_agent_lifecycle_module = __import__('core.agent_lifecycle', fromlist=[''])
_core_project_workspace_module = __import__('core.project_workspace', fromlist=[''])

__all__ = [
    # Knowledge Base (RAG)
    "KnowledgeBase",
    "Document",
    "DocumentChunk",
    "init_knowledge_base",
    "index_file",
    "index_git_repo",
    "search_knowledge",
    "get_document",
    "list_documents",
    "get_project_context",
    # MCP Registry
    "MCPRegistry",
    "MCPTool",
    "MCPServer",
    # Core modules (Blueprints not exported to avoid module shadowing)
    "init_project_workspace_tables",
    # CLI Agents module functions
    "get_all_cli_agents_status",
    "init_cli_agent_tables",
    # Agent Lifecycle module functions
    "initialize_all_agents",
    "shutdown_all_agents",
    # Other Blueprints
    "tool_api",
    # OpenCode Repository Catalog & Project Recommender
    "get_catalog",
    "get_categories",
    "get_repo",
    "search",
    "stats",
    "recommend",
    "Recommendation",
]