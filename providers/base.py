"""
Base Provider Interface
All LLM, search, and web API providers implement this unified interface.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
import time


PLACEHOLDER_PATTERNS = (
    "YOUR_ACTUAL_API_KEY_HERE",
    "YOUR_API_KEY",
    "INSERT_KEY_HERE",
    "REPLACE_WITH_KEY",
    "API_KEY_HERE",
    "YOUR_KEY",
    "PLACEHOLDER",
)


def is_placeholder_key(key: Optional[str]) -> bool:
    """Return True if a stored API key is empty or looks like a placeholder."""
    cleaned = (key or "").strip()
    if not cleaned:
        return True
    upper = cleaned.upper()
    if any(p in upper for p in PLACEHOLDER_PATTERNS):
        return True
    lower = cleaned.lower()
    if any(tok in lower for tok in ("fake", "dummy", "mock", "example")):
        return True
    return False


def _parse_int_header(val: Optional[str]) -> Optional[int]:
    if val is None or val == "":
        return None
    try:
        return int(float(str(val).strip()))
    except (ValueError, TypeError):
        return None


def parse_rate_limit_headers(headers: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Extract standard rate-limit / quota headers across providers without inventing values."""
    if not headers:
        return {}
    norm = {str(k).lower(): str(v) for k, v in headers.items() if v is not None}
    info: Dict[str, Any] = {}

    rpm_lim = _parse_int_header(
        norm.get("x-ratelimit-limit-requests")
        or norm.get("x-ratelimit-limit")
        or norm.get("ratelimit-limit")
    )
    rpm_rem = _parse_int_header(
        norm.get("x-ratelimit-remaining-requests")
        or norm.get("x-ratelimit-remaining")
        or norm.get("ratelimit-remaining")
    )
    tpm_lim = _parse_int_header(norm.get("x-ratelimit-limit-tokens"))
    tpm_rem = _parse_int_header(norm.get("x-ratelimit-remaining-tokens"))

    rpd_lim = _parse_int_header(norm.get("x-ratelimit-limit-requests-day") or norm.get("x-ratelimit-daily-limit"))
    rpd_rem = _parse_int_header(norm.get("x-ratelimit-remaining-requests-day") or norm.get("x-ratelimit-daily-remaining"))
    tpd_lim = _parse_int_header(norm.get("x-ratelimit-limit-tokens-day"))
    tpd_rem = _parse_int_header(norm.get("x-ratelimit-remaining-tokens-day"))

    reset_at = (
        norm.get("x-ratelimit-reset-requests")
        or norm.get("x-ratelimit-reset-tokens")
        or norm.get("x-ratelimit-reset")
        or norm.get("ratelimit-reset")
    )
    retry_after = _parse_int_header(norm.get("retry-after"))

    if rpm_lim is not None:
        info["rpm_limit"] = rpm_lim
    if rpm_rem is not None:
        info["rpm_remaining"] = rpm_rem
    if tpm_lim is not None:
        info["tpm_limit"] = tpm_lim
    if tpm_rem is not None:
        info["tpm_remaining"] = tpm_rem
    if rpd_lim is not None:
        info["rpd_limit"] = rpd_lim
    if rpd_rem is not None:
        info["rpd_remaining"] = rpd_rem
    if tpd_lim is not None:
        info["tpd_limit"] = tpd_lim
    if tpd_rem is not None:
        info["tpd_remaining"] = tpd_rem
    if reset_at:
        info["reset_at"] = reset_at
    if retry_after is not None:
        info["retry_after_sec"] = retry_after

    if info:
        info["quota_source"] = "RESPONSE METADATA"
    return info


@dataclass
class ProviderConfig:
    """Provider configuration (stored encrypted in database)"""
    provider_id: str
    name: str
    api_key: str  # Decrypted runtime key in memory; never returned raw to frontend
    default_model: str = ""
    timeout: int = 30000  # ms
    extra: Optional[Dict[str, Any]] = None
    provider_type: str = ""
    enabled: bool = True
    category: str = "llm"
    priority: int = 100
    backup_keys: List[str] = field(default_factory=list)
    routing_tags: List[str] = field(default_factory=list)
    daily_token_limit: Optional[int] = None
    daily_request_limit: Optional[int] = None


@dataclass
class ModelInfo:
    """Model or endpoint capability descriptor from provider"""
    id: str
    name: str
    description: str = ""
    max_tokens: int = 8192
    supports_streaming: bool = False
    context_length: Optional[int] = None
    pricing_input: Optional[float] = None   # USD per 1M input tokens when officially reported
    pricing_output: Optional[float] = None  # USD per 1M output tokens when officially reported
    category: str = "llm"


@dataclass
class TestResult:
    """Result of provider connection test"""
    success: bool
    status: str  # "not_configured", "configured", "testing", "connected", "error", "rate_limited", "auth_error", "quota_exhausted", "degraded"
    message: str = ""
    latency_ms: Optional[int] = None
    model_tested: Optional[str] = None
    error_type: Optional[str] = None  # "invalid_key", "rate_limit", "quota_exhausted", "network", "server", "timeout", "unknown"
    http_status: Optional[int] = None
    rate_limit_info: Optional[Dict[str, Any]] = None
    quota_info: Optional[Dict[str, Any]] = None
    models_count: Optional[int] = None


@dataclass
class CompletionRequest:
    """Unified request for LLM completion or Search/Web query"""
    prompt: str
    model: str = ""
    temperature: float = 0.7
    max_tokens: int = 4096
    system_prompt: Optional[str] = None
    top_p: Optional[float] = None
    stop_sequences: Optional[List[str]] = None
    agent_id: str = ""
    task_id: str = ""
    task_type: str = "general"


@dataclass
class CompletionResponse:
    """Unified response from provider"""
    success: bool
    content: str = ""
    model: str = ""
    latency_ms: int = 0
    usage: Optional[Dict[str, Optional[int]]] = None
    error: Optional[str] = None
    error_type: Optional[str] = None
    http_status: Optional[int] = None
    cached_tokens: Optional[int] = None
    reasoning_tokens: Optional[int] = None
    rate_limit_headers: Optional[Dict[str, Any]] = None
    quota_metadata: Optional[Dict[str, Any]] = None
    estimated_cost: Optional[float] = None
    cost_source: str = "unavailable"
    usage_available: bool = False


class BaseProvider(ABC):
    """Abstract base class for all AI & Search/Web providers"""

    PROVIDER_ID: str = ""
    PROVIDER_NAME: str = ""
    PROVIDER_CATEGORY: str = "llm"  # llm | search | web
    DEFAULT_MODEL: str = ""
    DEFAULT_TIMEOUT: int = 30000
    REQUIRES_API_KEY: bool = True
    SUPPORTS_QUOTA_API: bool = False
    SUPPORTS_DYNAMIC_MODELS: bool = False
    DEFAULT_BASE_URL: str = ""

    SUPPORTED_MODELS: List[ModelInfo] = []

    def __init__(self, config: ProviderConfig):
        self.config = config

    @abstractmethod
    def test_connection(self) -> TestResult:
        """Test the provider connection with a lightweight endpoint (avoid burning tokens)"""
        pass

    @abstractmethod
    def list_models(self) -> List[ModelInfo]:
        """List available models from the provider"""
        pass

    @abstractmethod
    def complete(self, request: CompletionRequest) -> CompletionResponse:
        """Execute completion or search/web operation"""
        pass

    def fetch_official_quota(self) -> Dict[str, Any]:
        """Query official provider quota endpoint if supported; otherwise return honest unavailable."""
        return {
            "quota_source": "UNAVAILABLE",
            "message": "Quota information unavailable through API",
        }

    def validate_config(self) -> tuple[bool, str]:
        """Validate provider configuration"""
        if not self.REQUIRES_API_KEY:
            return True, "Valid"
        if not self.config.api_key or not self.config.api_key.strip():
            return False, "API key is required"
        if is_placeholder_key(self.config.api_key):
            return False, "API key appears to be a placeholder. Please enter a real key."
        return True, "Valid"

    def mask_api_key(self, key: str) -> str:
        """Mask API key for display"""
        if not key:
            return ""
        if len(key) <= 8:
            return "•" * len(key)
        return key[:4] + "•" * min(16, max(4, len(key) - 8)) + key[-4:]

    def get_timeout_seconds(self) -> float:
        """Get timeout in seconds"""
        return max(1.0, (self.config.timeout or self.DEFAULT_TIMEOUT) / 1000.0)


class ProviderRegistry:
    """Registry for managing provider adapter classes by provider_type."""

    _providers: Dict[str, type] = {}

    @classmethod
    def register(cls, provider_class: type) -> None:
        if not issubclass(provider_class, BaseProvider):
            raise ValueError("Provider must inherit from BaseProvider")
        if not provider_class.PROVIDER_ID:
            raise ValueError("Provider must have PROVIDER_ID")
        cls._providers[provider_class.PROVIDER_ID] = provider_class

    @classmethod
    def get(cls, provider_type: str) -> Optional[type]:
        return cls._providers.get(provider_type)

    @classmethod
    def list_providers(cls) -> List[Dict[str, Any]]:
        return [
            {
                "id": pid,
                "name": pclass.PROVIDER_NAME,
                "category": getattr(pclass, "PROVIDER_CATEGORY", "llm"),
                "default_model": getattr(pclass, "DEFAULT_MODEL", ""),
                "default_base_url": getattr(pclass, "DEFAULT_BASE_URL", ""),
                "requires_api_key": getattr(pclass, "REQUIRES_API_KEY", True),
                "supports_quota_api": getattr(pclass, "SUPPORTS_QUOTA_API", False),
                "supports_dynamic_models": getattr(pclass, "SUPPORTS_DYNAMIC_MODELS", False),
            }
            for pid, pclass in cls._providers.items()
        ]

    @classmethod
    def create_instance(cls, config: ProviderConfig) -> Optional[BaseProvider]:
        lookup = config.provider_type or config.provider_id
        provider_class = cls.get(lookup) or cls.get(config.provider_id)
        if not provider_class:
            return None
        return provider_class(config)


def get_provider_status(config: Optional[ProviderConfig], last_test: Optional[TestResult] = None) -> str:
    """Determine provider status for UI display."""
    if not config:
        return "not_configured"
    pclass = ProviderRegistry.get(config.provider_type or config.provider_id)
    requires_key = getattr(pclass, "REQUIRES_API_KEY", True) if pclass else True
    if requires_key and is_placeholder_key(config.api_key):
        return "not_configured"
    if last_test:
        return last_test.status
    return "configured"
