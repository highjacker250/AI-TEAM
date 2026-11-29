"""
Tool Registry API Blueprint for AI-TEAM Platform

Provides REST endpoints for managing the unified tool registry.
"""
from __future__ import annotations

from flask import Blueprint, jsonify, request
from core.tool_registry import (
    ToolRegistry,
    init_tool_registry,
    get_tool,
    get_all_tools,
    check_tool_health,
    TOOL_CATEGORIES
)

tool_api = Blueprint("tool_api", __name__, url_prefix="/api/tools")


@tool_api.route("", methods=["GET"])
def api_list_tools():
    """List all tools with optional filtering"""
    category = request.args.get("category")
    search = request.args.get("search")
    enabled_only = request.args.get("enabled", "true").lower() == "true"

    tools = ToolRegistry.get_all_tools()

    if category:
        tools = [t for t in tools if t.category == category]

    if search:
        tools = [t for t in tools if search.lower() in t.name.lower() or search.lower() in t.description.lower()]

    if enabled_only:
        tools = [t for t in tools if t.enabled]

    # Refresh status for each tool
    for tool in tools:
        ToolRegistry.update_tool_status(tool.tool_id)

    return jsonify({
        "tools": [
            {
                "id": t.tool_id,
                "name": t.name,
                "repo": t.repo,
                "description": t.description,
                "category": t.category,
                "license": t.license,
                "api_required": t.api_required,
                "dependencies": t.dependencies,
                "install_method": t.install_method,
                "enabled": t.enabled,
                "installed": t.installed,
                "health_status": t.health_status,
                "last_check": t.last_check,
                "port": t.port,
                "config": t.config,
                "agent_permissions": t.agent_permissions,
                "install_log": t.install_log,
                "error": t.error,
            }
            for t in tools
        ],
        "categories": TOOL_CATEGORIES,
        "total": len(tools)
    })


@tool_api.route("/<tool_id>", methods=["GET"])
def api_get_tool(tool_id: str):
    """Get a specific tool by ID"""
    tool = ToolRegistry.get_tool(tool_id)
    if not tool:
        return jsonify({"error": "Tool not found"}), 404

    ToolRegistry.update_tool_status(tool_id)

    return jsonify({
        "id": tool.tool_id,
        "name": tool.name,
        "repo": tool.repo,
        "description": tool.description,
        "category": tool.category,
        "license": tool.license,
        "api_required": tool.api_required,
        "dependencies": tool.dependencies,
        "install_method": tool.install_method,
        "enabled": tool.enabled,
        "installed": tool.installed,
        "health_status": tool.health_status,
        "last_check": tool.last_check,
        "port": tool.port,
        "config": tool.config,
        "agent_permissions": tool.agent_permissions,
        "install_log": tool.install_log,
        "error": tool.error,
    })


@tool_api.route("/<tool_id>/enable", methods=["POST"])
def api_enable_tool(tool_id: str):
    """Enable or disable a tool"""
    data = request.get_json() or {}
    enabled = data.get("enabled", True)

    ToolRegistry.set_enabled(tool_id, enabled)
    ToolRegistry.update_tool_status(tool_id)

    return jsonify({"success": True, "enabled": enabled})


@tool_api.route("/<tool_id>/permission", methods=["POST"])
def api_set_permission(tool_id: str):
    """Set agent permission for a tool"""
    data = request.get_json() or {}
    agent_id = data.get("agent_id")
    allowed = data.get("allowed", True)

    if not agent_id:
        return jsonify({"error": "agent_id required"}), 400

    ToolRegistry.set_agent_permission(tool_id, agent_id, allowed)

    return jsonify({"success": True, "agent_id": agent_id, "allowed": allowed})


@tool_api.route("/<tool_id>/health", methods=["GET"])
def api_check_health(tool_id: str):
    """Check tool health"""
    healthy, message = check_tool_health(tool_id)
    return jsonify({"healthy": healthy, "message": message})


@tool_api.route("/<tool_id>/install", methods=["POST"])
def api_install_tool(tool_id: str):
    """Install a tool (trigger installation)"""
    tool = ToolRegistry.get_tool(tool_id)
    if not tool:
        return jsonify({"error": "Tool not found"}), 404

    # This would trigger the actual installation process
    # For now, return the installation command needed
    return jsonify({
        "success": True,
        "message": f"Installation command for {tool.name}",
        "install_method": tool.install_method,
        "dependencies": tool.dependencies,
        "command": _get_install_command(tool),
    })


def _get_install_command(tool) -> str:
    """Generate installation command for a tool"""
    method = tool.install_method
    tool_id = tool.tool_id

    if method == "pip":
        # Try to use the tool_id as package name, with some known mappings
        pip_name = {
            "firecrawl": "firecrawl-py",
            "crawl4ai": "crawl4ai",
            "scrapy": "scrapy",
            "smolagents": "smolagents",
            "langgraph": "langgraph",
            "chroma": "chromadb",
            "litellm": "litellm",
            "docling": "docling",
            "markitdown": "markitdown",
            "tika": "tika",
            "playwright": "playwright",
            "aider": "aider",
            "langfuse": "langfuse",
        }.get(tool_id, tool_id)
        return f"pip install {pip_name}"

    elif method == "npm":
        return f"npm install -g {tool_id}"

    elif method == "docker":
        return f"docker pull {tool_id}"

    elif method == "build":
        return f"# Build from source: git clone {tool.repo} && cd {tool_id} && make"

    return f"# Manual installation required for {tool.name}"


@tool_api.route("/categories", methods=["GET"])
def api_get_categories():
    """Get all tool categories"""
    tools = ToolRegistry.get_all_tools()

    category_counts = {}
    for tool in tools:
        cat = tool.category
        if cat not in category_counts:
            category_counts[cat] = {"total": 0, "installed": 0, "enabled": 0}
        category_counts[cat]["total"] += 1
        if tool.installed:
            category_counts[cat]["installed"] += 1
        if tool.enabled:
            category_counts[cat]["enabled"] += 1

    return jsonify({
        "categories": TOOL_CATEGORIES,
        "counts": category_counts
    })


@tool_api.route("/refresh", methods=["POST"])
def api_refresh_tools():
    """Refresh all tool statuses"""
    tools = ToolRegistry.get_all_tools()
    for tool in tools:
        ToolRegistry.update_tool_status(tool.tool_id)

    return jsonify({
        "success": True,
        "message": f"Refreshed {len(tools)} tools"
    })


@tool_api.route("/search", methods=["GET"])
def api_search_tools():
    """Search tools by query"""
    query = request.args.get("q", "")
    if not query:
        return jsonify({"tools": [], "total": 0})

    tools = ToolRegistry.search_tools(query)

    return jsonify({
        "tools": [
            {
                "id": t.tool_id,
                "name": t.name,
                "repo": t.repo,
                "description": t.description,
                "category": t.category,
                "license": t.license,
                "api_required": t.api_required,
                "installed": t.installed,
                "health_status": t.health_status,
            }
            for t in tools
        ],
        "total": len(tools)
    })