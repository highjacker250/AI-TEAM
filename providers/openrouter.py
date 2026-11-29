"""
OpenRouter Provider Implementation
Uses OpenAI-compatible REST API for API communication.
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
    parse_rate_limit_headers,
)


class OpenRouterProvider(BaseProvider):
    """OpenRouter API Provider - OpenAI-compatible"""

    PROVIDER_ID = "openrouter"
    PROVIDER_NAME = "OpenRouter"
    PROVIDER_CATEGORY = "llm"
    DEFAULT_MODEL = "anthropic/claude-3.5-sonnet"
    DEFAULT_TIMEOUT = 60000  # Longer timeout for potential model routing
    DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
    SUPPORTS_QUOTA_API = True
    SUPPORTS_DYNAMIC_MODELS = True

    # Fallback models - verified working models on OpenRouter
    FALLBACK_MODELS = [
        ModelInfo(
            id="anthropic/claude-3.5-sonnet",
            name="Claude 3.5 Sonnet",
            description="Anthropic's most capable model",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="anthropic/claude-3-haiku",
            name="Claude 3 Haiku",
            description="Fast, cost-effective model",
            max_tokens=4096,
            supports_streaming=True,
        ),
        ModelInfo(
            id="openai/gpt-4o",
            name="GPT-4o",
            description="OpenAI's flagship multimodal model",
            max_tokens=16384,
            supports_streaming=True,
        ),
        ModelInfo(
            id="openai/gpt-4o-mini",
            name="GPT-4o Mini",
            description="Cost-effective small model",
            max_tokens=16384,
            supports_streaming=True,
        ),
        ModelInfo(
            id="google/gemini-pro-1.5",
            name="Gemini 1.5 Pro",
            description="Google's most capable model",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="google/gemini-flash-1.5",
            name="Gemini 1.5 Flash",
            description="Fast, versatile multimodal model",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="meta-llama/llama-3.1-405b-instruct",
            name="Llama 3.1 405B",
            description="Meta's largest open model",
            max_tokens=16384,
            supports_streaming=True,
        ),
        ModelInfo(
            id="meta-llama/llama-3.1-70b-instruct",
            name="Llama 3.1 70B",
            description="Meta's capable open model",
            max_tokens=16384,
            supports_streaming=True,
        ),
    ]

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self._api_base = config.extra.get("endpoint", "https://openrouter.ai/api/v1") if config.extra else "https://openrouter.ai/api/v1"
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
        # Check if key is a known exact placeholder (case-insensitive)
        if key.lower() in [p.lower() for p in placeholder_patterns]:
            return False, "API key appears to be a placeholder. Please enter a valid API key from https://openrouter.ai/keys"

        # Also reject if key contains obvious fake patterns (but not just starting with sk-or-)
        fake_patterns = ["fake", "test", "dummy", "mock", "placeholder", "your", "example"]
        if any(pattern in key.lower() for pattern in fake_patterns if pattern not in ["sk-or-"]):
            return False, "API key appears to be a placeholder. Please enter a valid API key from https://openrouter.ai/keys"

        # Basic format validation for OpenRouter API keys (typically start with sk-or-)
        if not key.startswith("sk-or-") or len(key) < 20:
            return False, "Invalid OpenRouter API key format. Keys should start with 'sk-or-'"

        return True, "Valid"

    def _get_headers(self) -> Dict[str, str]:
        """Get request headers with API key"""
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.config.api_key}",
        }
        # Add optional headers for tracking
        if self.config.extra and self.config.extra.get("http_referer"):
            headers["HTTP-Referer"] = self.config.extra["http_referer"]
        if self.config.extra and self.config.extra.get("x_title"):
            headers["X-Title"] = self.config.extra["x_title"]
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

        # Check for invalid API key (400, 401, 403)
        if response.status_code in (400, 401, 403) or error_code in (400, 401, 403):
            if "API key" in error_msg or "invalid" in error_msg.lower() or "unauthorized" in error_msg.lower() or "forbidden" in error_msg.lower() or "authentication" in error_msg.lower() or "missing" in error_msg.lower():
                return f"Invalid API key: {error_msg}", "invalid_key"
        elif response.status_code == 429 or error_code == 429:
            return f"Rate limit exceeded: {error_msg}", "rate_limit"
        elif response.status_code >= 500:
            return f"Server error: {error_msg}", "server"
        elif response.status_code == 408:
            return f"Request timeout: {error_msg}", "timeout"
        elif response.status_code == 0 or "timeout" in error_msg.lower():
            return f"Network timeout: {error_msg}", "network"
        else:
            return f"Error ({response.status_code}): {error_msg}", "unknown"

    def _fetch_models_from_api(self) -> List[ModelInfo]:
        """
        Fetch available models from the OpenRouter API.
        OpenRouter returns OpenAI-compatible format with pricing data.
        """
        all_models = []
        url = f"{self._api_base}/models"

        response = requests.get(
            url,
            headers=self._get_headers(),
            timeout=self.get_timeout_seconds(),
        )

        if response.status_code != 200:
            error_msg, error_type = self._handle_error(response)
            raise Exception(f"Failed to fetch models: {error_msg}")

        data = response.json()
        models_data = data.get("data", [])

        for m in models_data:
            model_id = m.get("id", "")
            if not model_id:
                continue

            # Parse pricing if available
            pricing = m.get("pricing", {})
            prompt_price = pricing.get("prompt")
            completion_price = pricing.get("completion")

            # Build description with pricing info
            description = m.get("description", "")
            if prompt_price is not None and completion_price is not None:
                try:
                    prompt_cost = float(prompt_price) * 1_000_000  # per 1M tokens
                    completion_cost = float(completion_price) * 1_000_000
                    pricing_str = f" | ${prompt_cost:.2f}/1M in, ${completion_cost:.2f}/1M out"
                    description = (description + pricing_str) if description else pricing_str
                except:
                    pass

            # Get context length
            context_length = m.get("context_length", 4096)

            all_models.append(ModelInfo(
                id=model_id,
                name=m.get("name", model_id),
                description=description,
                max_tokens=min(context_length, 32768),  # Cap at reasonable max
                supports_streaming=True,  # OpenRouter supports streaming for chat completions
                context_length=context_length if isinstance(context_length, int) else None,
                pricing_input=float(pricing.get("prompt")) * 1_000_000 if pricing.get("prompt") else None,
                pricing_output=float(pricing.get("completion")) * 1_000_000 if pricing.get("completion") else None,
            ))

        return all_models

    def list_models(self) -> List[ModelInfo]:
        """
        List available models from the provider API.
        Fetches dynamically, caches result, falls back to minimal list only on network failure.
        """
        # Return cached models if available
        if self._cached_models is not None:
            return self._cached_models

        try:
            models = self._fetch_models_from_api()
            if models:
                self._cached_models = models
                return models
            else:
                raise Exception("No models found in API response")
        except Exception as e:
            # Only fall back on actual network/connectivity failure
            error_str = str(e)
            if "Invalid API key" in error_str or "400" in error_str or "401" in error_str or "403" in error_str:
                raise  # Re-raise auth errors - don't silently fall back

            # Network failure - use fallback with warning
            print(f"Warning: Failed to fetch models from OpenRouter API ({e}), using fallback list")
            return self.FALLBACK_MODELS

    def get_model_by_id(self, model_id: str) -> Optional[ModelInfo]:
        """Get a specific model by ID from the available models list."""
        models = self.list_models()
        for m in models:
            if m.id == model_id:
                return m
        return None

    def validate_model(self, model_id: str) -> tuple[bool, str]:
        """Validate that a model ID is available."""
        model = self.get_model_by_id(model_id)
        if not model:
            available = [m.id for m in self.list_models()]
            return False, f"Model '{model_id}' not available. Available models: {', '.join(available[:20])}{'...' if len(available) > 20 else ''}"
        return True, ""

    def fetch_official_quota(self) -> Dict[str, Any]:
        valid, msg = self.validate_config()
        if not valid:
            return {"quota_source": "UNAVAILABLE", "message": msg}
        try:
            resp = requests.get(
                f"{self._api_base}/auth/key",
                headers=self._get_headers(),
                timeout=self.get_timeout_seconds(),
            )
            if resp.status_code == 200:
                data = (resp.json() or {}).get("data") or {}
                rl = data.get("rate_limit") or {}
                return {
                    "quota_source": "OFFICIAL DATA",
                    "limit": data.get("limit"),
                    "limit_remaining": data.get("limit_remaining"),
                    "usage": data.get("usage"),
                    "usage_daily": data.get("usage_daily"),
                    "usage_weekly": data.get("usage_weekly"),
                    "usage_monthly": data.get("usage_monthly"),
                    "is_free_tier": data.get("is_free_tier"),
                    "rate_limit": rl,
                    "label": data.get("label"),
                }
        except Exception:
            pass
        return {"quota_source": "UNAVAILABLE", "message": "Quota information unavailable through API"}

    def test_connection(self) -> TestResult:
        """
        Test connection by making an authenticated API call.
        Uses /auth/key endpoint if available, otherwise a minimal chat completion.
        This ensures the API key is actually valid, not just that the catalog is public.
        """
        start = time.time()

        # First validate config
        valid, msg = self.validate_config()
        if not valid:
            return TestResult(
                success=False,
                status="invalid_key",
                message=msg,
                error_type="invalid_key",
                latency_ms=int((time.time() - start) * 1000),
            )

        try:
            # Try /auth/key endpoint first (requires authentication, returns key info)
            # If not available, fall back to a minimal chat completion
            url = f"{self._api_base}/auth/key"
            response = requests.get(
                url,
                headers=self._get_headers(),
                timeout=self.get_timeout_seconds(),
            )

            latency = int((time.time() - start) * 1000)

            if response.status_code == 200:
                # Authentication successful - key is valid
                key_data = response.json()
                data = key_data.get("data", {})
                label = data.get("label", "Unknown")
                return TestResult(
                    success=True,
                    status="connected",
                    message=f"Authentication verified. Key: {label}",
                    latency_ms=latency,
                    model_tested=self.config.default_model or self.DEFAULT_MODEL,
                    http_status=200,
                    rate_limit_info=parse_rate_limit_headers(response.headers) or None,
                    quota_info={
                        "quota_source": "OFFICIAL DATA",
                        "limit": data.get("limit"),
                        "limit_remaining": data.get("limit_remaining"),
                        "usage": data.get("usage"),
                        "usage_daily": data.get("usage_daily"),
                        "is_free_tier": data.get("is_free_tier"),
                    },
                )
            elif response.status_code in (401, 403):
                error_msg, error_type = self._handle_error(response)
                return TestResult(
                    success=False,
                    status="invalid_key",
                    message=error_msg,
                    latency_ms=latency,
                    error_type=error_type,
                )
            elif response.status_code == 429:
                error_msg, error_type = self._handle_error(response)
                return TestResult(
                    success=False,
                    status="rate_limited",
                    message=error_msg,
                    latency_ms=latency,
                    error_type=error_type,
                )
            elif response.status_code >= 500:
                error_msg, error_type = self._handle_error(response)
                return TestResult(
                    success=False,
                    status="provider_unavailable",
                    message=error_msg,
                    latency_ms=latency,
                    error_type=error_type,
                )
            elif response.status_code == 404:
                # /auth/key not available, try minimal chat completion
                return self._test_with_completion(start)
            else:
                error_msg, error_type = self._handle_error(response)
                return TestResult(
                    success=False,
                    status="error",
                    message=error_msg,
                    latency_ms=latency,
                    error_type=error_type,
                )

        except requests.exceptions.Timeout:
            return TestResult(
                success=False,
                status="timeout",
                message="Connection timeout",
                latency_ms=int((time.time() - start) * 1000),
                error_type="timeout",
            )
        except requests.exceptions.ConnectionError as e:
            return TestResult(
                success=False,
                status="network_error",
                message=f"Network error: {str(e)}",
                latency_ms=int((time.time() - start) * 1000),
                error_type="network",
            )
        except Exception as e:
            return TestResult(
                success=False,
                status="error",
                message=f"Unexpected error: {str(e)}",
                latency_ms=int((time.time() - start) * 1000),
                error_type="unknown",
            )

    def _test_with_completion(self, start: float) -> TestResult:
        """Fallback test using minimal chat completion"""
        try:
            url = f"{self._api_base}/chat/completions"
            payload = {
                "model": self.config.default_model or self.DEFAULT_MODEL,
                "messages": [{"role": "user", "content": "test"}],
                "max_tokens": 1,
                "stream": False,
            }
            response = requests.post(
                url,
                headers=self._get_headers(),
                json=payload,
                timeout=self.get_timeout_seconds(),
            )

            latency = int((time.time() - start) * 1000)

            if response.status_code == 200:
                return TestResult(
                    success=True,
                    status="connected",
                    message="Authentication verified via chat completion",
                    latency_ms=latency,
                    model_tested=self.config.default_model or self.DEFAULT_MODEL,
                )
            elif response.status_code in (401, 403):
                error_msg, error_type = self._handle_error(response)
                return TestResult(
                    success=False,
                    status="invalid_key",
                    message=error_msg,
                    latency_ms=latency,
                    error_type=error_type,
                )
            elif response.status_code == 429:
                error_msg, error_type = self._handle_error(response)
                return TestResult(
                    success=False,
                    status="rate_limited",
                    message=error_msg,
                    latency_ms=latency,
                    error_type=error_type,
                )
            elif response.status_code >= 500:
                error_msg, error_type = self._handle_error(response)
                return TestResult(
                    success=False,
                    status="provider_unavailable",
                    message=error_msg,
                    latency_ms=latency,
                    error_type=error_type,
                )
            elif response.status_code == 404:
                error_msg, error_type = self._handle_error(response)
                return TestResult(
                    success=False,
                    status="invalid_model",
                    message=error_msg,
                    latency_ms=latency,
                    error_type=error_type,
                )
            else:
                error_msg, error_type = self._handle_error(response)
                return TestResult(
                    success=False,
                    status="error",
                    message=error_msg,
                    latency_ms=latency,
                    error_type=error_type,
                )

        except requests.exceptions.Timeout:
            return TestResult(
                success=False,
                status="timeout",
                message="Connection timeout",
                latency_ms=int((time.time() - start) * 1000),
                error_type="timeout",
            )
        except requests.exceptions.ConnectionError as e:
            return TestResult(
                success=False,
                status="network_error",
                message=f"Network error: {str(e)}",
                latency_ms=int((time.time() - start) * 1000),
                error_type="network",
            )
        except Exception as e:
            return TestResult(
                success=False,
                status="error",
                message=f"Unexpected error: {str(e)}",
                latency_ms=int((time.time() - start) * 1000),
                error_type="unknown",
            )

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        """Generate a completion using OpenRouter API (OpenAI-compatible)."""
        start = time.time()

        # Validate config
        valid, msg = self.validate_config()
        if not valid:
            return CompletionResponse(
                success=False,
                error=msg,
                error_type="invalid_key",
                latency_ms=int((time.time() - start) * 1000),
            )

        # Determine model - use request.model or config.default_model
        model = request.model or self.config.default_model or self.DEFAULT_MODEL

        # Validate the model exists
        model_valid, model_error = self.validate_model(model)
        if not model_valid:
            return CompletionResponse(
                success=False,
                error=model_error,
                error_type="invalid_model",
                latency_ms=int((time.time() - start) * 1000),
            )

        url = f"{self._api_base}/chat/completions"

        # Prepare messages
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})

        payload = {
            "model": model,
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "stream": False,
        }

        # Add optional parameters
        if request.top_p is not None:
            payload["top_p"] = request.top_p
        if request.stop_sequences:
            payload["stop"] = request.stop_sequences

        try:
            response = requests.post(
                url,
                headers=self._get_headers(),
                json=payload,
                timeout=self.get_timeout_seconds(),
            )

            latency = int((time.time() - start) * 1000)

            if response.status_code == 200:
                data = response.json()
                choices = data.get("choices", [])
                if choices:
                    content = choices[0].get("message", {}).get("content", "")

                    usage = data.get("usage", {})
                    pt = usage.get("prompt_tokens")
                    ct = usage.get("completion_tokens")
                    tt = usage.get("total_tokens")
                    usage_avail = pt is not None or ct is not None or tt is not None
                    usage_dict = {
                        "prompt_tokens": int(pt) if pt is not None else 0,
                        "completion_tokens": int(ct) if ct is not None else 0,
                        "total_tokens": int(tt) if tt is not None else 0,
                    } if usage_avail else None
                    p_det = usage.get("prompt_tokens_details") or {}
                    c_det = usage.get("completion_tokens_details") or {}
                    cached_tok = p_det.get("cached_tokens") if isinstance(p_det, dict) else None
                    reason_tok = c_det.get("reasoning_tokens") if isinstance(c_det, dict) else None

                    return CompletionResponse(
                        success=True,
                        content=content,
                        model=model,
                        latency_ms=latency,
                        usage=usage_dict,
                        http_status=response.status_code,
                        cached_tokens=int(cached_tok) if cached_tok is not None else None,
                        reasoning_tokens=int(reason_tok) if reason_tok is not None else None,
                        rate_limit_headers=parse_rate_limit_headers(response.headers) or None,
                        usage_available=usage_avail,
                    )
                else:
                    return CompletionResponse(
                        success=False,
                        error="No response generated",
                        error_type="unknown",
                        latency_ms=latency,
                    )
            else:
                error_msg, error_type = self._handle_error(response)
                # Check for model-specific errors
                if response.status_code == 404:
                    error_type = "invalid_model"
                return CompletionResponse(
                    success=False,
                    error=error_msg,
                    error_type=error_type,
                    latency_ms=latency,
                )

        except requests.exceptions.Timeout:
            return CompletionResponse(
                success=False,
                error="Request timeout",
                error_type="timeout",
                latency_ms=int((time.time() - start) * 1000),
            )
        except requests.exceptions.ConnectionError as e:
            return CompletionResponse(
                success=False,
                error=f"Network error: {str(e)}",
                error_type="network",
                latency_ms=int((time.time() - start) * 1000),
            )
        except Exception as e:
            return CompletionResponse(
                success=False,
                error=f"Unexpected error: {str(e)}",
                error_type="unknown",
                latency_ms=int((time.time() - start) * 1000),
            )


# Register the provider
ProviderRegistry.register(OpenRouterProvider)