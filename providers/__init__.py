"""
AI Team Provider Manager
A clean provider adapter architecture for AI model providers.
"""
from .base import (
    BaseProvider,
    ProviderConfig,
    ModelInfo,
    TestResult,
    CompletionRequest,
    CompletionResponse,
    ProviderRegistry,
    get_provider_status,
)
from .manager import (
    init_provider_tables,
    save_provider,
    get_provider,
    get_provider_for_frontend,
    list_providers,
    delete_provider,
    test_provider,
    complete_with_provider,
    get_available_models,
    assign_agent_provider,
    get_agent_provider,
    get_all_agent_providers,
    remove_agent_provider,
    get_provider_instance,
    set_provider_enabled,
    refresh_provider_quota,
    select_route,
    complete_for_agent,
)

# Forge agent exports
from .forge import (
    create_file_from_task,
    execute_forge_task,
    get_pending_forge_tasks,
    get_executable_tasks,
    mark_task_complete,
)

# Import provider implementations to trigger registration
from . import gemini  # noqa: F401
from . import openrouter  # noqa: F401
from . import anthropic  # noqa: F401
from . import openai  # noqa: F401
from . import deepseek  # noqa: F401
from . import xai  # noqa: F401
from . import ollama  # noqa: F401
from . import lmstudio  # noqa: F401
from . import openai_compat  # noqa: F401
from . import cloudflare  # noqa: F401
from . import cohere  # noqa: F401
from . import web_tools  # noqa: F401

__all__ = [
    "BaseProvider",
    "ProviderConfig",
    "ModelInfo",
    "TestResult",
    "CompletionRequest",
    "CompletionResponse",
    "ProviderRegistry",
    "get_provider_status",
    "init_provider_tables",
    "save_provider",
    "get_provider",
    "get_provider_for_frontend",
    "list_providers",
    "delete_provider",
    "test_provider",
    "complete_with_provider",
    "get_available_models",
    "assign_agent_provider",
    "get_agent_provider",
    "get_all_agent_providers",
    "remove_agent_provider",
    "get_provider_instance",
    "set_provider_enabled",
    "refresh_provider_quota",
    "select_route",
    "complete_for_agent",
    # Forge agent exports
    "create_file_from_task",
    "execute_forge_task",
    "get_pending_forge_tasks",
    "get_executable_tasks",
    "mark_task_complete",
]