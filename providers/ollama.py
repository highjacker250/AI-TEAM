"""
Ollama Provider Implementation
Uses Ollama local API for local LLM communication.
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


class OllamaProvider(BaseProvider):
    """Ollama Local LLM Provider"""

    PROVIDER_ID = "ollama"
    PROVIDER_NAME = "Ollama (Local)"
    DEFAULT_MODEL = "llama3.1:8b"
    DEFAULT_TIMEOUT = 120000  # Longer timeout for local inference

    # Fallback models - common Ollama models
    FALLBACK_MODELS = [
        ModelInfo(
            id="llama3.1:8b",
            name="Llama 3.1 8B",
            description="Meta's Llama 3.1 8B model",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="llama3.1:70b",
            name="Llama 3.1 70B",
            description="Meta's Llama 3.1 70B model",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="mistral:7b",
            name="Mistral 7B",
            description="Mistral 7B model",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="codellama:7b",
            name="CodeLlama 7B",
            description="Code-specialized Llama model",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="qwen2.5:7b",
            name="Qwen 2.5 7B",
            description="Alibaba's Qwen 2.5 model",
            max_tokens=8192,
            supports_streaming=True,
        ),
    ]

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        # Ollama typically runs on localhost:11434, but can be configured
        self._api_base = config.extra.get("endpoint", "http://localhost:11434") if config.extra else "http://localhost:11434"
        self._cached_models: Optional[List[ModelInfo]] = None

    def validate_config(self) -> tuple[bool, str]:
        """Validate provider configuration - Ollama doesn't require API key by default"""
        # Ollama may not need an API key for local instances
        # But we still validate if one is provided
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
        """Get request headers - Ollama typically doesn't need auth for local"""
        headers = {
            "Content-Type": "application/json",
        }
        # Add authorization if API key is provided (for remote Ollama instances)
        if self.config.api_key and self.config.api_key.strip():
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def _handle_error(self, response: requests.Response) -> tuple[str, str]:
        """Parse error response and return (error_message, error_type)"""
        try:
            error_data = response.json()
            error_msg = error_data.get("error", "Unknown error")
        except:
            error_msg = response.text[:200] if response.text else "Unknown error"

        if response.status_code in (400, 401) and "authentication" in error_msg.lower():
            return f"Authentication error: {error_msg}", "invalid_key"
        elif response.status_code == 404:
            return f"Model not found: {error_msg}", "not_found"
        elif response.status_code >= 500:
            return f"Server error: {error_msg}", "server"
        elif response.status_code == 408:
            return f"Request timeout: {error_msg}", "timeout"
        elif "timeout" in error_msg.lower() or "connection" in error_msg.lower():
            return f"Connection error (is Ollama running?): {error_msg}", "network"
        else:
            return f"Error ({response.status_code}): {error_msg}", "unknown"

    def test_connection(self) -> TestResult:
        """Test the provider connection with a minimal request"""
        start_time = time.time()

        try:
            # First test if Ollama server is reachable
            url = f"{self._api_base}/api/tags"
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
                    message="Ollama server reachable",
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
                message="Request timed out - is Ollama running?",
                error_type="timeout",
            )
        except requests.ConnectionError:
            return TestResult(
                success=False,
                status="error",
                message="Cannot connect to Ollama server - is it running on localhost:11434?",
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
        """List available models from Ollama"""
        try:
            url = f"{self._api_base}/api/tags"
            response = requests.get(
                url,
                headers=self._get_headers(),
                timeout=self.get_timeout_seconds(),
            )

            if response.status_code == 200:
                data = response.json()
                models = []
                for m in data.get("models", []):
                    model_id = m.get("name", "")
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
        """Generate a completion using Ollama's chat API"""
        start_time = time.time()

        try:
            url = f"{self._api_base}/api/chat"

            messages = []
            if request.system_prompt:
                messages.append({"role": "system", "content": request.system_prompt})
            messages.append({"role": "user", "content": request.prompt})

            payload = {
                "model": request.model or self.config.default_model or self.DEFAULT_MODEL,
                "messages": messages,
                "stream": False,
                "options": {
                    "temperature": request.temperature,
                    "num_predict": request.max_tokens,
                }
            }

            if request.top_p is not None:
                payload["options"]["top_p"] = request.top_p
            if request.stop_sequences:
                payload["options"]["stop"] = request.stop_sequences

            response = requests.post(
                url,
                headers=self._get_headers(),
                json=payload,
                timeout=self.get_timeout_seconds(),
            )

            latency_ms = int((time.time() - start_time) * 1000)

            if response.status_code == 200:
                data = response.json()
                content = data.get("message", {}).get("content", "")

                # Ollama doesn't return detailed usage info by default
                return CompletionResponse(
                    success=True,
                    content=content,
                    model=data.get("model", request.model),
                    latency_ms=latency_ms,
                    usage={
                        "prompt_tokens": data.get("prompt_eval_count", 0),
                        "completion_tokens": data.get("eval_count", 0),
                        "total_tokens": data.get("prompt_eval_count", 0) + data.get("eval_count", 0),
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
                error="Cannot connect to Ollama server - is it running?",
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
ProviderRegistry.register(OllamaProvider)