"""
Gemini Provider Implementation
Uses Google Generative AI REST API for API communication.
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


class GeminiProvider(BaseProvider):
    """Google Gemini API Provider"""

    PROVIDER_ID = "gemini"
    PROVIDER_NAME = "Google Gemini"
    PROVIDER_CATEGORY = "llm"
    DEFAULT_MODEL = "gemini-1.5-flash"
    DEFAULT_TIMEOUT = 30000
    DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
    SUPPORTS_DYNAMIC_MODELS = True

    # Minimal fallback for when API is unreachable - only currently verified models
    # This is NOT a comprehensive list, only a safety net
    FALLBACK_MODELS = [
        ModelInfo(
            id="gemini-1.5-flash",
            name="Gemini 1.5 Flash",
            description="Fast, versatile multimodal model",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="gemini-1.5-pro",
            name="Gemini 1.5 Pro",
            description="Most capable multimodal model",
            max_tokens=8192,
            supports_streaming=True,
        ),
        ModelInfo(
            id="gemini-2.0-flash-exp",
            name="Gemini 2.0 Flash (Experimental)",
            description="Next-gen experimental flash model",
            max_tokens=8192,
            supports_streaming=True,
        ),
    ]

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self._api_base = "https://generativelanguage.googleapis.com/v1beta"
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
            return False, "API key appears to be a placeholder. Please enter a valid API key from https://aistudio.google.com/apikey"

        # Basic format validation for Gemini API keys
        # Support both old format (AIza...) and new format (AQ...)
        if not (key.startswith("AIza") or key.startswith("AQ.")) or len(key) < 30:
            return False, "Invalid Gemini API key format. Keys should start with 'AIza' or 'AQ.' and be at least 30 characters."

        return True, "Valid"

    def _get_headers(self) -> Dict[str, str]:
        """Get request headers with API key"""
        return {
            "Content-Type": "application/json",
            "x-goog-api-key": self.config.api_key,
        }

    def _handle_error(self, response: requests.Response) -> tuple[str, str]:
        """Parse error response and return (error_message, error_type)"""
        try:
            error_data = response.json()
            error_msg = error_data.get("error", {}).get("message", "Unknown error")
            error_code = error_data.get("error", {}).get("code", response.status_code)
        except:
            error_msg = response.text[:200] if response.text else "Unknown error"
            error_code = response.status_code

        # Check for invalid API key (can be 400 or 401 depending on API)
        if response.status_code in (400, 401) or error_code in (400, 401):
            if "API key" in error_msg or "invalid" in error_msg.lower():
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
        Fetch available models from the Gemini API with pagination support.
        Filters for models supporting text generation (generateContent).
        """
        all_models = []
        page_token = None

        while True:
            url = f"{self._api_base}/models"
            params = {}
            if page_token:
                params["pageToken"] = page_token

            response = requests.get(
                url,
                headers=self._get_headers(),
                params=params,
                timeout=self.get_timeout_seconds(),
            )

            if response.status_code != 200:
                error_msg, error_type = self._handle_error(response)
                raise Exception(f"Failed to fetch models: {error_msg}")

            data = response.json()
            models_data = data.get("models", [])

            for m in models_data:
                model_name = m.get("name", "")
                model_id = model_name.replace("models/", "")

                # Filter: only include models that support generateContent (text generation)
                supported_methods = m.get("supportedGenerationMethods", [])
                if "generateContent" not in supported_methods:
                    continue

                # Skip embedding models
                if "embedding" in model_id.lower() or "embed" in model_id.lower():
                    continue

                # Skip image-only generation models (Imagen, etc.)
                if any(x in model_id.lower() for x in ["imagen", "image-generation", "imagegen"]):
                    continue

                all_models.append(ModelInfo(
                    id=model_id,
                    name=m.get("displayName", model_id.replace("-", " ").title()),
                    description=m.get("description", ""),
                    max_tokens=m.get("outputTokenLimit", 8192),
                    supports_streaming="generateContent" in supported_methods,
                ))

            # Check for pagination
            page_token = data.get("nextPageToken")
            if not page_token:
                break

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
                # API returned no usable models - this is unexpected
                raise Exception("No text-generation models found in API response")
        except Exception as e:
            # Only fall back on actual network/connectivity failure
            # If API returns 400/401/403, that's a config error, not a fallback case
            error_str = str(e)
            if "Invalid API key" in error_str or "400" in error_str or "401" in error_str or "403" in error_str:
                raise  # Re-raise auth errors - don't silently fall back

            # Network failure - use fallback with warning
            print(f"Warning: Failed to fetch models from API ({e}), using fallback list")
            return self.FALLBACK_MODELS

    def get_model_by_id(self, model_id: str) -> Optional[ModelInfo]:
        """Get a specific model by ID from the available models list."""
        models = self.list_models()
        for m in models:
            if m.id == model_id:
                return m
        return None

    def validate_model(self, model_id: str) -> tuple[bool, str]:
        """Validate that a model ID is available and supports text generation."""
        model = self.get_model_by_id(model_id)
        if not model:
            available = [m.id for m in self.list_models()]
            return False, f"Model '{model_id}' not available. Available models: {', '.join(available)}"
        return True, ""

    def test_connection(self) -> TestResult:
        """Test connection by listing models."""
        start = time.time()

        # First validate config
        valid, msg = self.validate_config()
        if not valid:
            return TestResult(
                success=False,
                status="error",
                message=msg,
                error_type="invalid_key",
                latency_ms=int((time.time() - start) * 1000),
            )

        try:
            # Use models endpoint to test - it's lightweight
            url = f"{self._api_base}/models"
            response = requests.get(
                url,
                headers=self._get_headers(),
                timeout=self.get_timeout_seconds(),
            )

            latency = int((time.time() - start) * 1000)

            if response.status_code == 200:
                models_data = response.json()
                available_models = [
                    m.get("name", "").replace("models/", "")
                    for m in models_data.get("models", [])
                    if "generateContent" in m.get("supportedGenerationMethods", [])
                ]
                return TestResult(
                    success=True,
                    status="connected",
                    message=f"Connected successfully. {len(available_models)} text-generation models available.",
                    latency_ms=latency,
                    model_tested=self.config.default_model or self.DEFAULT_MODEL,
                    http_status=200,
                    rate_limit_info=parse_rate_limit_headers(response.headers) or None,
                    models_count=len(available_models),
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
                status="error",
                message="Connection timeout",
                latency_ms=int((time.time() - start) * 1000),
                error_type="timeout",
            )
        except requests.exceptions.ConnectionError as e:
            return TestResult(
                success=False,
                status="error",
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
        """Generate a completion using Gemini API."""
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

        # Determine model - use request.model or config.default_model, but validate it
        model = request.model or self.config.default_model or self.DEFAULT_MODEL

        # Validate the model exists and supports text generation
        model_valid, model_error = self.validate_model(model)
        if not model_valid:
            return CompletionResponse(
                success=False,
                error=model_error,
                error_type="invalid_model",
                latency_ms=int((time.time() - start) * 1000),
            )

        url = f"{self._api_base}/models/{model}:generateContent"

        # Prepare content parts
        parts = []
        if request.system_prompt:
            parts.append({"text": f"System: {request.system_prompt}\n\n"})
        parts.append({"text": request.prompt})

        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens,
                "topP": 0.95,
                "topK": 40,
            },
        }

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
                candidates = data.get("candidates", [])
                if candidates:
                    content_parts = candidates[0].get("content", {}).get("parts", [])
                    content = "".join(p.get("text", "") for p in content_parts)

                    usage = data.get("usageMetadata", {})
                    pt = usage.get("promptTokenCount")
                    ct = usage.get("candidatesTokenCount")
                    tt = usage.get("totalTokenCount")
                    usage_avail = pt is not None or ct is not None or tt is not None
                    usage_dict = {
                        "prompt_tokens": int(pt) if pt is not None else 0,
                        "completion_tokens": int(ct) if ct is not None else 0,
                        "total_tokens": int(tt) if tt is not None else 0,
                    } if usage_avail else None
                    cached_tok = usage.get("cachedContentTokenCount")
                    reason_tok = usage.get("thoughtsTokenCount")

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
ProviderRegistry.register(GeminiProvider)