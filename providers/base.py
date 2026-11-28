"""
Base Provider Interface
All providers must implement this interface.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, List, Dict, Any
import time


@dataclass
class ProviderConfig:
    """Provider configuration (stored in database)"""
    provider_id: str
    name: str
    api_key: str  # Stored encrypted or masked in DB
    default_model: str = ""
    timeout: int = 30000  # ms
    extra: Optional[Dict[str, Any]] = None


@dataclass
class ModelInfo:
    """Model information from provider"""
    id: str
    name: str
    description: str = ""
    max_tokens: int = 8192
    supports_streaming: bool = False


@dataclass
class TestResult:
    """Result of provider connection test"""
    success: bool
    status: str  # "not_configured", "configured", "testing", "connected", "error"
    message: str = ""
    latency_ms: Optional[int] = None
    model_tested: Optional[str] = None
    error_type: Optional[str] = None  # "invalid_key", "rate_limit", "network", "server", "timeout", "unknown"


@dataclass
class CompletionRequest:
    """Request for completion"""
    prompt: str
    model: str
    temperature: float = 0.7
    max_tokens: int = 4096
    system_prompt: Optional[str] = None
    top_p: Optional[float] = None
    stop_sequences: Optional[List[str]] = None


@dataclass
class CompletionResponse:
    """Response from completion"""
    success: bool
    content: str = ""
    model: str = ""
    latency_ms: int = 0
    usage: Optional[Dict[str, int]] = None
    error: Optional[str] = None
    error_type: Optional[str] = None


class BaseProvider(ABC):
    """Abstract base class for all AI providers"""

    PROVIDER_ID: str = ""
    PROVIDER_NAME: str = ""
    DEFAULT_MODEL: str = ""
    DEFAULT_TIMEOUT: int = 30000

    # Models supported by this provider (populated dynamically or statically)
    SUPPORTED_MODELS: List[ModelInfo] = []

    def __init__(self, config: ProviderConfig):
        self.config = config

    @abstractmethod
    def test_connection(self) -> TestResult:
        """Test the provider connection with a minimal request"""
        pass

    @abstractmethod
    def list_models(self) -> List[ModelInfo]:
        """List available models from the provider"""
        pass

    @abstractmethod
    def complete(self, request: CompletionRequest) -> CompletionResponse:
        """Generate a completion"""
        pass

    def validate_config(self) -> tuple[bool, str]:
        """Validate provider configuration"""
        if not self.config.api_key or not self.config.api_key.strip():
            return False, "API key is required"
        return True, "Valid"

    def mask_api_key(self, key: str) -> str:
        """Mask API key for display"""
        if not key:
            return ""
        if len(key) <= 8:
            return "•" * len(key)
        return key[:4] + "•" * (len(key) - 8) + key[-4:]

    def get_timeout_seconds(self) -> float:
        """Get timeout in seconds"""
        return self.config.timeout / 1000.0


class ProviderRegistry:
    """Registry for managing provider adapters"""

    _providers: Dict[str, type] = {}

    @classmethod
    def register(cls, provider_class: type) -> None:
        """Register a provider class"""
        if not issubclass(provider_class, BaseProvider):
            raise ValueError("Provider must inherit from BaseProvider")
        if not provider_class.PROVIDER_ID:
            raise ValueError("Provider must have PROVIDER_ID")
        cls._providers[provider_class.PROVIDER_ID] = provider_class

    @classmethod
    def get(cls, provider_id: str) -> Optional[type]:
        """Get provider class by ID"""
        return cls._providers.get(provider_id)

    @classmethod
    def list_providers(cls) -> List[Dict[str, str]]:
        """List all registered providers"""
        return [
            {"id": pid, "name": pclass.PROVIDER_NAME}
            for pid, pclass in cls._providers.items()
        ]

    @classmethod
    def create_instance(cls, config: ProviderConfig) -> Optional[BaseProvider]:
        """Create provider instance from config"""
        provider_class = cls.get(config.provider_id)
        if not provider_class:
            return None
        return provider_class(config)


def get_provider_status(config: Optional[ProviderConfig], last_test: Optional[TestResult] = None) -> str:
    """Determine provider status for UI display"""
    if not config or not config.api_key:
        return "not_configured"

    # Check if API key is a placeholder
    key = config.api_key.strip() if config.api_key else ""
    placeholder_patterns = [
        "YOUR_ACTUAL_API_KEY_HERE",
        "YOUR_API_KEY",
        "INSERT_KEY_HERE",
        "REPLACE_WITH_KEY",
        "API_KEY_HERE",
        "your_api_key",
        "your-key-here",
        "placeholder",
    ]
    if any(pattern in key.upper() for pattern in placeholder_patterns):
        return "not_configured"

    if last_test:
        return last_test.status
    return "configured"
    return "configured"