"""
LM Studio Provider Implementation
Uses LM Studio local API (OpenAI-compatible) for local LLM communication.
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


class LMStudioProvider(BaseProvider):
    """LM Studio Local LLM Provider - OpenAI-compatible"""

    PROVIDER_ID = "lmstudio"
    PROVIDER_NAME = "LM Studio (Local)"
    DEFAULT_MODEL = "local-model"
    DEFAULT_TIMEOUT = 120000  # Longer timeout for local inference

    # Fallback models - common models that might be loaded in LM Studio
    FALLBACK_MODELS = [
        ModelInfo(
            id="local-model",
            name="Local Model (Loaded in LM Studio)",
            description="Currently loaded model in LM Studio",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="llama-3.1-8b-instruct",
            name="Llama 3.1 8B Instruct",
            description="Meta's Llama 3.1 8B Instruct",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="mistral-7b-instruct",
            name="Mistral 7B Instruct",
            description="Mistral 7B Instruct",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="codellama-7b-instruct",
            name="CodeLlama 7B Instruct",
            description="Code-specialized Llama model",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="qwen2.5-7b-instruct",
            name="Qwen 2.5 7B Instruct",
            description="Alibaba's Qwen 2.5 7B Instruct",
            max_tokens=8192,
            supports_streaming=True,
        ),
    ]

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        # LM Studio typically runs on localhost:1234, but can be configured
        self._api_base = config.extra.get("endpoint", "http://localhost:1234/v1") if config.extra else "http://localhost:1234/v1"
        self._cached_models: Optional[List[ModelInfo]] = None

    def validate_config(self) -> tuple[bool, str]:
        """Validate provider configuration - LM Studio doesn't require API key by default"""
        # LM Studio may not need an API key for local instances
        if self.config.api_key and self.config.api_key.strip():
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
                return False, "API key appears to be a placeholder"

        return True, "Valid"

    def _get_headers(self) -> Dict[str, str]:
        """Get request headers - LM Studio typically doesn't need auth for local"""
        headers = {
            "Content-Type": "application/json",
        }
        # Add authorization if API key is provided (for remote LM Studio instances)
        if self.config.api_key and self.config.api_key.strip():
            headers["Authorization"] = f"Bearer {self.config.api_key}"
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

        if response.status_code in (400, 401) and "authentication" in error_msg.lower():
            return f"Authentication error: {error_msg}", "invalid_key"
        elif response.status_code == 404:
            return f"Model not found: {error_msg}", "not_found"
        elif response.status_code >= 500:
            return f"Server error: {error_msg}", "server"
        elif response.status_code == 408:
            return f"Request timeout: {error_msg}", "timeout"
        elif "timeout" in error_msg.lower() or "connection" in error_msg.lower():
            return f"Connection error (is LM Studio running?): {error_msg}", "network"
        else:
            return f"Error ({response.status_code}): {error_msg}", "unknown"

    def test_connection(self) -> TestResult:
        """Test the provider connection with a minimal request"""
        start_time = time.time()

        try:
            # First test if LM Studio server is reachable (models endpoint)
            url = f"{self._api_base}/models"
            response = requests.get(
                url,
                headers=self._get_headers(),
                timeout=min(self.get_timeout_seconds(), 10),
            )

            latency_ms = int((time.time() - start_time) * 1000)

            if response.status_code == 200:
                return TestResult(
                    success=True,
                    status="connected",
                    message="LM Studio server reachable",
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
                    error_type=error_type,
                )

        except requests.Timeout:
            return TestResult(
                success=False,
                status="error",
                message="Request timed out - is LM Studio running?",
                error_type="timeout",
            )
        except requests.ConnectionError:
            return TestResult(
                success=False,
                status="error",
                message="Cannot connect to LM Studio server - is it running on localhost:1234?",
                error_type="network",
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
        """List available models from LM Studio"""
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
                    if model_id:
                        models.append(ModelInfo(
                            id=model_id,
                            name=model_id,
                            max_tokens=8192,
                            supports_streaming=True,
                        ))
                if models:
                    return models
        except:
            pass
        # Fallback to static list
        return self.FALLBACK_MODELS

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        """Generate a completion using LM Studio's OpenAI-compatible API"""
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
        except requests.ConnectionError:
            return CompletionResponse(
                success=False,
                latency_ms=int((time.time() - start_time) * 1000),
                error="Cannot connect to LM Studio server - is it running?",
                error_type="network",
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
ProviderRegistry.register(LMStudioProvider)