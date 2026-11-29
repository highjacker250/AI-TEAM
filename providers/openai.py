"""
OpenAI Provider Implementation
Uses OpenAI REST API for API communication.
"""
import time
from typing import List, Optional, Dict, Any
import requests

from .base import (
    BaseProvider,
    ProviderConfig,
    ModelInfo,
    TestResult,
    CompletionRequest,
    CompletionResponse,
    ProviderRegistry,
)


class OpenAIProvider(BaseProvider):
    """OpenAI API Provider"""

    PROVIDER_ID = "openai"
    PROVIDER_NAME = "OpenAI"
    DEFAULT_MODEL = "gpt-4o"
    DEFAULT_TIMEOUT = 60000

    # Fallback models - verified working models on OpenAI
    FALLBACK_MODELS = [
        ModelInfo(
            id="gpt-4o",
            name="GPT-4o",
            description="OpenAI's flagship multimodal model",
            max_tokens=16384,
            supports_streaming=True,
        ),
        ModelInfo(
            id="gpt-4o-mini",
            name="GPT-4o Mini",
            description="Cost-effective small model",
            max_tokens=16384,
            supports_streaming=True,
        ),
        ModelInfo(
            id="gpt-4-turbo",
            name="GPT-4 Turbo",
            description="High-performance model with 128k context",
            max_tokens=4096,
            supports_streaming=True,
        ),
        ModelInfo(
            id="gpt-3.5-turbo",
            name="GPT-3.5 Turbo",
            description="Fast, cost-effective model",
            max_tokens=16384,
            supports_streaming=True,
        ),
    ]

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self._api_base = config.extra.get("endpoint", "https://api.openai.com/v1") if config.extra else "https://api.openai.com/v1"
        self._cached_models: Optional[List[ModelInfo]] = None

    def validate_config(self) -> tuple[bool, str]:
        """Validate provider configuration - reject placeholder keys"""
        if not self.config.api_key or not self.config.api_key.strip():
            return False, "API key is required"

        # Reject common placeholder patterns
        key = self.config.api_key.strip()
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
            return False, "API key appears to be a placeholder. Please enter a valid API key from https://platform.openai.com/api-keys"

        # Basic format validation for OpenAI API keys (typically start with sk-)
        if not key.startswith("sk-") or len(key) < 20:
            return False, "Invalid OpenAI API key format. Keys should start with 'sk-'"

        return True, "Valid"

    def _get_headers(self) -> Dict[str, str]:
        """Get request headers with API key"""
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.config.api_key}",
        }
        # Add organization if provided
        if self.config.extra and self.config.extra.get("organization"):
            headers["OpenAI-Organization"] = self.config.extra["organization"]
        return headers

    def _handle_error(self, response: requests.Response) -> tuple[str, str]:
        """Parse error response and return (error_message, error_type)"""
        try:
            error_data = response.json()
            error_msg = error_data.get("error", {}).get("message", "Unknown error")
            error_code = error_data.get("error", {}).get("code", response.status_code)
        except:
            error_msg = response.text[:200] if response.text else "Unknown error"
            error_code = response.status_code

        if response.status_code in (400, 401) or "authentication" in error_msg.lower() or "invalid" in error_msg.lower():
            return f"Invalid API key: {error_msg}", "invalid_key"
        elif response.status_code == 429:
            return f"Rate limit exceeded: {error_msg}", "rate_limit"
        elif response.status_code >= 500:
            return f"Server error: {error_msg}", "server"
        elif response.status_code == 408:
            return f"Request timeout: {error_msg}", "timeout"
        elif "timeout" in error_msg.lower():
            return f"Network timeout: {error_msg}", "network"
        else:
            return f"Error ({response.status_code}): {error_msg}", "unknown"

    def test_connection(self) -> TestResult:
        """Test the provider connection with a minimal request"""
        start_time = time.time()

        # First validate config
        valid, msg = self.validate_config()
        if not valid:
            return TestResult(
                success=False,
                status="error",
                message=msg,
                error_type="invalid_key",
            )

        try:
            # Use a minimal completion request to test
            url = f"{self._api_base}/chat/completions"
            payload = {
                "model": self.config.default_model or self.DEFAULT_MODEL,
                "max_tokens": 10,
                "messages": [{"role": "user", "content": "Hi"}],
            }

            response = requests.post(
                url,
                headers=self._get_headers(),
                json=payload,
                timeout=self.get_timeout_seconds(),
            )

            latency_ms = int((time.time() - start_time) * 1000)

            if response.status_code == 200:
                return TestResult(
                    success=True,
                    status="connected",
                    message="Connection successful",
                    latency_ms=latency_ms,
                    model_tested=self.config.default_model or self.DEFAULT_MODEL,
                )
            else:
                error_msg, error_type = self._handle_error(response)
                return TestResult(
                    success=False,
                    status="error",
                    message=error_msg,
                    latency_ms=latency_ms,
                    model_tested=self.config.default_model or self.DEFAULT_MODEL,
                    error_type=error_type,
                )

        except requests.Timeout:
            return TestResult(
                success=False,
                status="error",
                message="Request timed out",
                error_type="timeout",
            )
        except requests.RequestException as e:
            return TestResult(
                success=False,
                status="error",
                message=f"Network error: {str(e)}",
                error_type="network",
            )
        except Exception as e:
            return TestResult(
                success=False,
                status="error",
                message=f"Unexpected error: {str(e)}",
                error_type="unknown",
            )

    def list_models(self) -> List[ModelInfo]:
        """List available models from the provider"""
        try:
            url = f"{self._api_base}/models"
            response = requests.get(
                url,
                headers=self._get_headers(),
                timeout=self.get_timeout_seconds(),
            )

            if response.status_code == 200:
                data = response.json()
                models = []
                for m in data.get("data", []):
                    model_id = m.get("id", "")
                    # Filter for chat models
                    if any(prefix in model_id for prefix in ["gpt-", "o1-", "o3-"]):
                        models.append(ModelInfo(
                            id=model_id,
                            name=model_id,
                            max_tokens=16384,
                            supports_streaming=True,
                        ))
                if models:
                    return models
        except:
            pass
        # Fallback to static list
        return self.FALLBACK_MODELS

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        """Generate a completion"""
        start_time = time.time()

        try:
            url = f"{self._api_base}/chat/completions"

            messages = []
            if request.system_prompt:
                messages.append({"role": "system", "content": request.system_prompt})
            messages.append({"role": "user", "content": request.prompt})

            payload = {
                "model": request.model or self.config.default_model or self.DEFAULT_MODEL,
                "max_tokens": request.max_tokens,
                "temperature": request.temperature,
                "messages": messages,
                "stream": False,
            }

            if request.top_p is not None:
                payload["top_p"] = request.top_p
            if request.stop_sequences:
                payload["stop"] = request.stop_sequences

            response = requests.post(
                url,
                headers=self._get_headers(),
                json=payload,
                timeout=self.get_timeout_seconds(),
            )

            latency_ms = int((time.time() - start_time) * 1000)

            if response.status_code == 200:
                data = response.json()
                content = ""
                if "choices" in data and data["choices"]:
                    content = data["choices"][0].get("message", {}).get("content", "")

                usage = data.get("usage", {})
                return CompletionResponse(
                    success=True,
                    content=content,
                    model=data.get("model", request.model),
                    latency_ms=latency_ms,
                    usage={
                        "prompt_tokens": usage.get("prompt_tokens", 0),
                        "completion_tokens": usage.get("completion_tokens", 0),
                        "total_tokens": usage.get("total_tokens", 0),
                    },
                )
            else:
                error_msg, error_type = self._handle_error(response)
                return CompletionResponse(
                    success=False,
                    latency_ms=latency_ms,
                    error=error_msg,
                    error_type=error_type,
                )

        except requests.Timeout:
            return CompletionResponse(
                success=False,
                latency_ms=int((time.time() - start_time) * 1000),
                error="Request timed out",
                error_type="timeout",
            )
        except requests.RequestException as e:
            return CompletionResponse(
                success=False,
                latency_ms=int((time.time() - start_time) * 1000),
                error=f"Network error: {str(e)}",
                error_type="network",
            )
        except Exception as e:
            return CompletionResponse(
                success=False,
                latency_ms=int((time.time() - start_time) * 1000),
                error=f"Unexpected error: {str(e)}",
                error_type="unknown",
            )


# Register the provider
ProviderRegistry.register(OpenAIProvider)