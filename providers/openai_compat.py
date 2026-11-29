"""
Shared OpenAI-Compatible Provider Adapter & Concrete Providers:
- Groq (groq)
- Mistral AI (mistral)
- SambaNova (sambanova)
- Generic Custom OpenAI-Compatible Endpoint (openai_compatible)
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional
import requests

from .base import (
    BaseProvider,
    CompletionRequest,
    CompletionResponse,
    ModelInfo,
    ProviderConfig,
    ProviderRegistry,
    TestResult,
    is_placeholder_key,
    parse_rate_limit_headers,
)


class OpenAICompatibleBaseProvider(BaseProvider):
    """Reusable OpenAI-compatible REST adapter capturing usage, cached/reasoning tokens & rate-limit headers."""

    PROVIDER_ID = "openai_compatible"
    PROVIDER_NAME = "OpenAI-Compatible"
    PROVIDER_CATEGORY = "llm"
    DEFAULT_MODEL = "gpt-4o-mini"
    DEFAULT_TIMEOUT = 45000
    DEFAULT_BASE_URL = ""
    SUPPORTS_DYNAMIC_MODELS = True
    SUPPORTS_QUOTA_API = False
    FALLBACK_MODELS: List[ModelInfo] = []

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        extra_url = (config.extra or {}).get("endpoint") or (config.extra or {}).get("base_url") or ""
        self._api_base = (extra_url or self.DEFAULT_BASE_URL).rstrip("/")
        self._cached_models: Optional[List[ModelInfo]] = None

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _parse_error(self, resp: requests.Response) -> tuple[str, str]:
        msg = f"HTTP {resp.status_code}"
        try:
            data = resp.json()
            if isinstance(data, dict):
                err = data.get("error")
                if isinstance(err, dict):
                    msg = err.get("message") or msg
                elif isinstance(err, str):
                    msg = err
                elif data.get("message"):
                    msg = str(data["message"])
        except Exception:
            if resp.text:
                msg = resp.text[:200]

        if resp.status_code in (401, 403):
            return f"Authentication error: {msg}", "invalid_key"
        if resp.status_code == 402:
            return f"Quota or credits exhausted: {msg}", "quota_exhausted"
        if resp.status_code == 429:
            return f"Rate limit reached: {msg}", "rate_limit"
        if resp.status_code >= 500:
            return f"Server error ({resp.status_code}): {msg}", "server"
        return f"API error ({resp.status_code}): {msg}", "unknown"

    def _fetch_models(self) -> tuple[List[ModelInfo], Optional[requests.Response]]:
        if not self._api_base:
            raise ValueError("Base URL is required for OpenAI-compatible provider")
        resp = requests.get(
            f"{self._api_base}/models",
            headers=self._headers(),
            timeout=self.get_timeout_seconds(),
        )
        if resp.status_code != 200:
            err_msg, err_type = self._parse_error(resp)
            raise RuntimeError(f"{err_type}:{err_msg}")
        payload = resp.json()
        raw_list = payload.get("data", []) if isinstance(payload, dict) else (payload if isinstance(payload, list) else [])
        models: List[ModelInfo] = []
        for m in raw_list:
            if not isinstance(m, dict):
                continue
            mid = m.get("id") or ""
            if not mid:
                continue
            ctx = m.get("context_window") or m.get("max_context_length") or m.get("context_length")
            max_tok = m.get("max_completion_tokens") or (min(int(ctx), 32768) if isinstance(ctx, int) and ctx > 0 else 8192)
            models.append(
                ModelInfo(
                    id=mid,
                    name=m.get("name") or mid,
                    description=m.get("owned_by") or f"{self.PROVIDER_NAME} model",
                    max_tokens=int(max_tok),
                    supports_streaming=True,
                    context_length=int(ctx) if isinstance(ctx, int) else None,
                    category="llm",
                )
            )
        return models, resp

    def test_connection(self) -> TestResult:
        if self.REQUIRES_API_KEY and is_placeholder_key(self.config.api_key):
            return TestResult(success=False, status="not_configured", message="API key not configured", error_type="invalid_key")
        if not self._api_base:
            return TestResult(success=False, status="error", message="Endpoint Base URL is required", error_type="unknown")

        t0 = time.time()
        try:
            models, resp = self._fetch_models()
            latency = max(1, int((time.time() - t0) * 1000))
            self._cached_models = models
            rl = parse_rate_limit_headers(resp.headers)
            return TestResult(
                success=True,
                status="connected",
                message=f"Connected to {self.PROVIDER_NAME} ({len(models)} models discovered)",
                latency_ms=latency,
                model_tested=self.config.default_model or (models[0].id if models else self.DEFAULT_MODEL),
                http_status=resp.status_code,
                rate_limit_info=rl or None,
                models_count=len(models),
            )
        except requests.Timeout:
            return TestResult(success=False, status="error", message="Connection timeout", latency_ms=int((time.time() - t0) * 1000), error_type="timeout")
        except requests.RequestException as e:
            return TestResult(success=False, status="error", message=f"Network error: {e}", error_type="network")
        except RuntimeError as e:
            raw = str(e)
            err_type, _, msg = raw.partition(":")
            status = "auth_error" if err_type == "invalid_key" else "rate_limited" if err_type == "rate_limit" else "quota_exhausted" if err_type == "quota_exhausted" else "error"
            return TestResult(success=False, status=status, message=msg or raw, latency_ms=int((time.time() - t0) * 1000), error_type=err_type)
        except Exception as e:
            return TestResult(success=False, status="error", message=f"Test failed: {e}", error_type="unknown")

    def list_models(self) -> List[ModelInfo]:
        if self._cached_models:
            return self._cached_models
        if self.REQUIRES_API_KEY and is_placeholder_key(self.config.api_key):
            return list(self.FALLBACK_MODELS)
        try:
            models, _ = self._fetch_models()
            if models:
                self._cached_models = models
                return models
        except Exception:
            pass
        return list(self.FALLBACK_MODELS)

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        if not self._api_base:
            return CompletionResponse(success=False, error="Endpoint Base URL is missing", error_type="unknown")
        model = request.model or self.config.default_model or self.DEFAULT_MODEL
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.top_p is not None:
            payload["top_p"] = request.top_p
        if request.stop_sequences:
            payload["stop"] = request.stop_sequences

        t0 = time.time()
        try:
            resp = requests.post(
                f"{self._api_base}/chat/completions",
                headers=self._headers(),
                json=payload,
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            rl = parse_rate_limit_headers(resp.headers)
            if resp.status_code != 200:
                err_msg, err_type = self._parse_error(resp)
                return CompletionResponse(
                    success=False,
                    model=model,
                    latency_ms=latency,
                    error=err_msg,
                    error_type=err_type,
                    http_status=resp.status_code,
                    rate_limit_headers=rl or None,
                )

            data = resp.json()
            choices = data.get("choices") or []
            text = ""
            if choices and isinstance(choices[0], dict):
                text = (choices[0].get("message") or {}).get("content") or ""
            usage_raw = data.get("usage")
            usage = None
            cached_tokens = None
            reasoning_tokens = None
            usage_available = False
            if isinstance(usage_raw, dict):
                pt = usage_raw.get("prompt_tokens")
                ct = usage_raw.get("completion_tokens")
                tt = usage_raw.get("total_tokens")
                if pt is not None or ct is not None or tt is not None:
                    usage_available = True
                    usage = {
                        "prompt_tokens": int(pt) if pt is not None else None,
                        "completion_tokens": int(ct) if ct is not None else None,
                        "total_tokens": int(tt) if tt is not None else ((int(pt or 0) + int(ct or 0)) if (pt is not None and ct is not None) else None),
                    }
                p_det = usage_raw.get("prompt_tokens_details") or {}
                c_det = usage_raw.get("completion_tokens_details") or {}
                if isinstance(p_det, dict) and p_det.get("cached_tokens") is not None:
                    cached_tokens = int(p_det["cached_tokens"])
                if isinstance(c_det, dict) and c_det.get("reasoning_tokens") is not None:
                    reasoning_tokens = int(c_det["reasoning_tokens"])

            return CompletionResponse(
                success=True,
                content=text,
                model=data.get("model") or model,
                latency_ms=latency,
                usage=usage,
                http_status=resp.status_code,
                cached_tokens=cached_tokens,
                reasoning_tokens=reasoning_tokens,
                rate_limit_headers=rl or None,
                usage_available=usage_available,
            )
        except requests.Timeout:
            return CompletionResponse(success=False, model=model, latency_ms=int((time.time() - t0) * 1000), error="Request timeout", error_type="timeout")
        except requests.RequestException as e:
            return CompletionResponse(success=False, model=model, latency_ms=int((time.time() - t0) * 1000), error=f"Network error: {e}", error_type="network")
        except Exception as e:
            return CompletionResponse(success=False, model=model, latency_ms=int((time.time() - t0) * 1000), error=str(e), error_type="unknown")


class GroqProvider(OpenAICompatibleBaseProvider):
    PROVIDER_ID = "groq"
    PROVIDER_NAME = "Groq"
    DEFAULT_MODEL = "openai/gpt-oss-120b"
    DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"
    FALLBACK_MODELS = [
        ModelInfo(id="llama-3.3-70b-versatile", name="Llama 3.3 70B Versatile", max_tokens=32768, supports_streaming=True, context_length=131072),
        ModelInfo(id="llama-3.1-8b-instant", name="Llama 3.1 8B Instant", max_tokens=8192, supports_streaming=True, context_length=131072),
        ModelInfo(id="mixtral-8x7b-32768", name="Mixtral 8x7B", max_tokens=32768, supports_streaming=True, context_length=32768),
    ]


class MistralProvider(OpenAICompatibleBaseProvider):
    PROVIDER_ID = "mistral"
    PROVIDER_NAME = "Mistral AI"
    DEFAULT_MODEL = "mistral-small-latest"
    DEFAULT_BASE_URL = "https://api.mistral.ai/v1"
    FALLBACK_MODELS = [
        ModelInfo(id="mistral-small-latest", name="Mistral Small", max_tokens=32768, supports_streaming=True, context_length=32768),
        ModelInfo(id="mistral-large-latest", name="Mistral Large", max_tokens=32768, supports_streaming=True, context_length=128000),
        ModelInfo(id="codestral-latest", name="Codestral", max_tokens=32768, supports_streaming=True, context_length=256000),
    ]


class SambaNovaProvider(OpenAICompatibleBaseProvider):
    PROVIDER_ID = "sambanova"
    PROVIDER_NAME = "SambaNova Cloud"
    DEFAULT_MODEL = "Meta-Llama-3.3-70B-Instruct"
    DEFAULT_BASE_URL = "https://api.sambanova.ai/v1"
    FALLBACK_MODELS = [
        ModelInfo(id="Meta-Llama-3.3-70B-Instruct", name="Llama 3.3 70B Instruct", max_tokens=8192, supports_streaming=True, context_length=131072),
        ModelInfo(id="Meta-Llama-3.1-8B-Instruct", name="Llama 3.1 8B Instruct", max_tokens=8192, supports_streaming=True, context_length=16384),
        ModelInfo(id="Qwen2.5-Coder-32B-Instruct", name="Qwen 2.5 Coder 32B", max_tokens=8192, supports_streaming=True, context_length=16384),
    ]


ProviderRegistry.register(OpenAICompatibleBaseProvider)
ProviderRegistry.register(GroqProvider)
ProviderRegistry.register(MistralProvider)
ProviderRegistry.register(SambaNovaProvider)
