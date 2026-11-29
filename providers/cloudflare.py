"""
Cloudflare Workers AI Provider Implementation.
Uses Cloudflare REST API with API Token + Account ID.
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


class CloudflareWorkersAIProvider(BaseProvider):
    """Cloudflare Workers AI Provider"""

    PROVIDER_ID = "cloudflare"
    PROVIDER_NAME = "Cloudflare Workers AI"
    PROVIDER_CATEGORY = "llm"
    DEFAULT_MODEL = "@cf/meta/llama-3.1-8b-instruct"
    DEFAULT_TIMEOUT = 45000
    DEFAULT_BASE_URL = "https://api.cloudflare.com/client/v4"
    SUPPORTS_DYNAMIC_MODELS = True

    FALLBACK_MODELS = [
        ModelInfo(id="@cf/meta/llama-3.1-8b-instruct", name="Llama 3.1 8B Instruct", max_tokens=4096),
        ModelInfo(id="@cf/meta/llama-3.3-70b-instruct-fp8-fast", name="Llama 3.3 70B FP8 Fast", max_tokens=4096),
        ModelInfo(id="@cf/qwen/qwen2.5-coder-32b-instruct", name="Qwen 2.5 Coder 32B", max_tokens=4096),
    ]

    def __init__(self, config: ProviderConfig):
        super().__init__(config)
        self._account_id = ((config.extra or {}).get("account_id") or "").strip()
        self._cached_models: Optional[List[ModelInfo]] = None

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

    def validate_config(self) -> tuple[bool, str]:
        ok, msg = super().validate_config()
        if not ok:
            return ok, msg
        if not self._account_id:
            return False, "Cloudflare Account ID is required in provider settings"
        return True, "Valid"

    def _fetch_models(self) -> tuple[List[ModelInfo], Optional[requests.Response]]:
        if not self._account_id:
            raise ValueError("Cloudflare Account ID is required")
        resp = requests.get(
            f"{self.DEFAULT_BASE_URL}/accounts/{self._account_id}/ai/models/search",
            headers=self._headers(),
            params={"per_page": 100},
            timeout=self.get_timeout_seconds(),
        )
        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code != 200 or not data.get("success", False):
            errs = data.get("errors") or []
            err_msg = errs[0].get("message") if errs and isinstance(errs[0], dict) else f"HTTP {resp.status_code}"
            raise RuntimeError(f"{resp.status_code}:{err_msg}")
        models = []
        for item in data.get("result") or []:
            if not isinstance(item, dict):
                continue
            mid = item.get("name") or item.get("id") or ""
            if not mid:
                continue
            task_info = (item.get("task") or {}).get("name", "") if isinstance(item.get("task"), dict) else ""
            if task_info and "Text Generation" not in task_info and "Embeddings" not in task_info:
                continue
            models.append(
                ModelInfo(
                    id=mid,
                    name=mid.split("/")[-1],
                    description=item.get("description") or task_info or "Cloudflare Workers AI model",
                    max_tokens=4096,
                    category="llm",
                )
            )
        return models, resp

    def test_connection(self) -> TestResult:
        if is_placeholder_key(self.config.api_key):
            return TestResult(success=False, status="not_configured", message="API token not configured", error_type="invalid_key")
        if not self._account_id:
            return TestResult(success=False, status="error", message="Cloudflare Account ID missing", error_type="unknown")

        t0 = time.time()
        try:
            models, resp = self._fetch_models()
            latency = max(1, int((time.time() - t0) * 1000))
            self._cached_models = models
            rl = parse_rate_limit_headers(resp.headers)
            return TestResult(
                success=True,
                status="connected",
                message=f"Connected to Cloudflare Workers AI ({len(models)} models)",
                latency_ms=latency,
                model_tested=self.config.default_model or self.DEFAULT_MODEL,
                http_status=resp.status_code,
                rate_limit_info=rl or None,
                models_count=len(models),
            )
        except RuntimeError as e:
            code_str, _, msg = str(e).partition(":")
            code = int(code_str) if code_str.isdigit() else 500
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
        if is_placeholder_key(self.config.api_key) or not self._account_id:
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
        if not self._account_id:
            return CompletionResponse(success=False, error="Cloudflare Account ID missing", error_type="unknown")
        model = request.model or self.config.default_model or self.DEFAULT_MODEL
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        t0 = time.time()
        try:
            resp = requests.post(
                f"{self.DEFAULT_BASE_URL}/accounts/{self._account_id}/ai/run/{model}",
                headers=self._headers(),
                json={"messages": messages, "max_tokens": request.max_tokens, "temperature": request.temperature},
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            rl = parse_rate_limit_headers(resp.headers)
            data = resp.json() if resp.text else {}
            if resp.status_code != 200 or not data.get("success", False):
                errs = data.get("errors") or []
                msg = errs[0].get("message") if errs and isinstance(errs[0], dict) else f"HTTP {resp.status_code}"
                err_type = "invalid_key" if resp.status_code in (401, 403) else "rate_limit" if resp.status_code == 429 else "server"
                return CompletionResponse(success=False, model=model, latency_ms=latency, error=msg, error_type=err_type, http_status=resp.status_code, rate_limit_headers=rl or None)

            result = data.get("result") or {}
            text = result.get("response") or ""
            usage_raw = result.get("usage")
            usage = None
            usage_available = False
            if isinstance(usage_raw, dict):
                pt = usage_raw.get("prompt_tokens")
                ct = usage_raw.get("completion_tokens")
                tt = usage_raw.get("total_tokens")
                if pt is not None or ct is not None:
                    usage_available = True
                    usage = {
                        "prompt_tokens": int(pt) if pt is not None else None,
                        "completion_tokens": int(ct) if ct is not None else None,
                        "total_tokens": int(tt) if tt is not None else (int(pt or 0) + int(ct or 0)),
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


ProviderRegistry.register(CloudflareWorkersAIProvider)
