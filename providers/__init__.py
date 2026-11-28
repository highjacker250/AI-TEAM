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
)

# Import provider implementations to trigger registration
from . import gemini  # noqa: F401
from . import openrouter  # noqa: F401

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
]