"""
Cohere Provider Implementation (v1 models + v2 chat).
"""
from __future__ import annotations

import time
from typing import Dict, List, Optional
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


class CohereProvider(BaseProvider):
    """Cohere REST API Provider"""

    PROVIDER_ID = "cohere"
    PROVIDER_NAME = "Cohere"
    PROVIDER_CATEGORY = "llm"
    DEFAULT_MODEL = "command-r-plus-08-2024"
    DEFAULT_TIMEOUT = 45000
    DEFAULT_BASE_URL = "https://api.cohere.com"
    SUPPORTS_DYNAMIC_MODELS = True

    FALLBACK_MODELS = [
        ModelInfo(id="command-r-plus-08-2024", name="Command R+", max_tokens=4096, context_length=128000),
        ModelInfo(id="command-r-08-2024", name="Command R", max_tokens=4096, context_length=128000),
        ModelInfo(id="command-a-03-2025", name="Command A", max_tokens=8192, context_length=256000),
    ]

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self._cached_models: Optional[List[ModelInfo]] = None

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _fetch_models(self) -> tuple[List[ModelInfo], requests.Response]:
        resp = requests.get(
            f"{self.DEFAULT_BASE_URL}/v1/models",
            headers=self._headers(),
            params={"page_size": 100},
            timeout=self.get_timeout_seconds(),
        )
        if resp.status_code != 200:
            msg = resp.text[:200]
            try:
                msg = resp.json().get("message") or msg
            except Exception:
                pass
            raise RuntimeError(f"{resp.status_code}:{msg}")
        data = resp.json()
        models = []
        for m in data.get("models") or []:
            mid = m.get("name") or ""
            if not mid:
                continue
            endpoints = m.get("endpoints") or []
            if endpoints and "chat" not in endpoints and "generate" not in endpoints:
                continue
            ctx = m.get("context_length")
            models.append(
                ModelInfo(
                    id=mid,
                    name=mid,
                    description=f"Cohere ({', '.join(endpoints) or 'chat'})",
                    max_tokens=4096,
                    context_length=int(ctx) if isinstance(ctx, int) else None,
                    supports_streaming=True,
                )
            )
        return models, resp

    def test_connection(self) -> TestResult:
        if is_placeholder_key(self.config.api_key):
            return TestResult(success=False, status="not_configured", message="API key not configured", error_type="invalid_key")
        t0 = time.time()
        try:
            models, resp = self._fetch_models()
            latency = max(1, int((time.time() - t0) * 1000))
            self._cached_models = models
            rl = parse_rate_limit_headers(resp.headers)
            return TestResult(
                success=True,
                status="connected",
                message=f"Connected to Cohere ({len(models)} chat models)",
                latency_ms=latency,
                model_tested=self.config.default_model or (models[0].id if models else self.DEFAULT_MODEL),
                http_status=resp.status_code,
                rate_limit_info=rl or None,
                models_count=len(models),
            )
        except RuntimeError as e:
            c_str, _, msg = str(e).partition(":")
            code = int(c_str) if c_str.isdigit() else 500
            err_type = "invalid_key" if code in (401, 403) else "rate_limit" if code == 429 else "server"
            status = "auth_error" if err_type == "invalid_key" else "rate_limited" if err_type == "rate_limit" else "error"
            return TestResult(success=False, status=status, message=msg, latency_ms=int((time.time() - t0) * 1000), error_type=err_type, http_status=code)
        except requests.Timeout:
            return TestResult(success=False, status="error", message="Connection timeout", error_type="timeout")
        except requests.RequestException as e:
            return TestResult(success=False, status="error", message=f"Network error: {e}", error_type="network")

    def list_models(self) -> List[ModelInfo]:
        if self._cached_models:
            return self._cached_models
        if is_placeholder_key(self.config.api_key):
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
        model = request.model or self.config.default_model or self.DEFAULT_MODEL
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        t0 = time.time()
        try:
            resp = requests.post(
                f"{self.DEFAULT_BASE_URL}/v2/chat",
                headers=self._headers(),
                json={
                    "model": model,
                    "messages": messages,
                    "temperature": request.temperature,
                    "max_tokens": request.max_tokens,
                },
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            rl = parse_rate_limit_headers(resp.headers)
            data = resp.json() if resp.text else {}
            if resp.status_code != 200:
                msg = data.get("message") or f"HTTP {resp.status_code}"
                err_type = "invalid_key" if resp.status_code in (401, 403) else "rate_limit" if resp.status_code == 429 else "server"
                return CompletionResponse(success=False, model=model, latency_ms=latency, error=msg, error_type=err_type, http_status=resp.status_code, rate_limit_headers=rl or None)

            parts = ((data.get("message") or {}).get("content") or [])
            text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
            tokens = ((data.get("usage") or {}).get("tokens") or {})
            in_tok = tokens.get("input_tokens")
            out_tok = tokens.get("output_tokens")
            usage = None
            usage_available = False
            if in_tok is not None or out_tok is not None:
                usage_available = True
                usage = {
                    "prompt_tokens": int(in_tok) if in_tok is not None else None,
                    "completion_tokens": int(out_tok) if out_tok is not None else None,
                    "total_tokens": (int(in_tok or 0) + int(out_tok or 0)) if (in_tok is not None and out_tok is not None) else None,
                }
            return CompletionResponse(
                success=True,
                content=text,
                model=model,
                latency_ms=latency,
                usage=usage,
                http_status=resp.status_code,
                rate_limit_headers=rl or None,
                usage_available=usage_available,
            )
        except requests.Timeout:
            return CompletionResponse(success=False, model=model, latency_ms=int((time.time() - t0) * 1000), error="Request timeout", error_type="timeout")
        except requests.RequestException as e:
            return CompletionResponse(success=False, model=model, latency_ms=int((time.time() - t0) * 1000), error=f"Network error: {e}", error_type="network")


ProviderRegistry.register(CohereProvider)
