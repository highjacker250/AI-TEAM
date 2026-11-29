"""
Web Search & Scraping API Providers:
- Tavily (tavily)
- SerpApi (serpapi) — supports official /account.json quota check!
- Geekflare (geekflare)
- Exa (exa)
- Firecrawl (firecrawl)
"""
from __future__ import annotations

import json
import time
from typing import Any, Dict, List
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


class TavilyProvider(BaseProvider):
    PROVIDER_ID = "tavily"
    PROVIDER_NAME = "Tavily Search"
    PROVIDER_CATEGORY = "search"
    DEFAULT_MODEL = "tavily-search-basic"
    DEFAULT_BASE_URL = "https://api.tavily.com"
    SUPPORTS_QUOTA_API = True

    SUPPORTED_MODELS = [
        ModelInfo(id="tavily-search-basic", name="Tavily Basic Search", description="Fast AI search results", category="search"),
        ModelInfo(id="tavily-search-advanced", name="Tavily Advanced Search", description="Deep search with richer content", category="search"),
    ]

    def fetch_official_quota(self) -> Dict[str, Any]:
        if is_placeholder_key(self.config.api_key):
            return {"quota_source": "UNAVAILABLE", "message": "API key not configured"}
        try:
            resp = requests.get(
                f"{self.DEFAULT_BASE_URL}/usage",
                headers={"Authorization": f"Bearer {self.config.api_key}"},
                timeout=self.get_timeout_seconds(),
            )
            if resp.status_code == 200:
                data = resp.json()
                key_info = data.get("key") or {}
                acc_info = data.get("account") or {}
                limit_val = key_info.get("limit") or acc_info.get("plan_limit")
                used_val = key_info.get("usage") or acc_info.get("plan_usage")
                return {
                    "quota_source": "OFFICIAL DATA",
                    "monthly_limit": limit_val,
                    "monthly_used": used_val,
                    "raw": data,
                }
        except Exception:
            pass
        return {"quota_source": "UNAVAILABLE", "message": "Quota information unavailable through API"}

    def test_connection(self) -> TestResult:
        if is_placeholder_key(self.config.api_key):
            return TestResult(success=False, status="not_configured", message="API key not configured", error_type="invalid_key")
        t0 = time.time()
        try:
            # Prefer zero-credit /usage check first
            resp = requests.get(
                f"{self.DEFAULT_BASE_URL}/usage",
                headers={"Authorization": f"Bearer {self.config.api_key}"},
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            if resp.status_code == 200:
                data = resp.json()
                return TestResult(
                    success=True,
                    status="connected",
                    message="Connected to Tavily (/usage verified)",
                    latency_ms=latency,
                    model_tested="tavily-search-basic",
                    http_status=200,
                    quota_info=self.fetch_official_quota(),
                    models_count=len(self.SUPPORTED_MODELS),
                )
            if resp.status_code in (401, 403):
                return TestResult(success=False, status="auth_error", message="Invalid Tavily API key", latency_ms=latency, error_type="invalid_key", http_status=resp.status_code)
            if resp.status_code == 429:
                return TestResult(success=False, status="rate_limited", message="Tavily rate limit reached", latency_ms=latency, error_type="rate_limit", http_status=429)
            return TestResult(success=False, status="error", message=f"Tavily HTTP {resp.status_code}", latency_ms=latency, error_type="server", http_status=resp.status_code)
        except requests.Timeout:
            return TestResult(success=False, status="error", message="Tavily timeout", error_type="timeout")
        except requests.RequestException as e:
            return TestResult(success=False, status="error", message=f"Network error: {e}", error_type="network")

    def list_models(self) -> List[ModelInfo]:
        return list(self.SUPPORTED_MODELS)

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        depth = "advanced" if "advanced" in (request.model or "") else "basic"
        t0 = time.time()
        try:
            resp = requests.post(
                f"{self.DEFAULT_BASE_URL}/search",
                headers={"Content-Type": "application/json"},
                json={"api_key": self.config.api_key, "query": request.prompt, "search_depth": depth, "max_results": 5},
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            rl = parse_rate_limit_headers(resp.headers)
            data = resp.json() if resp.text else {}
            if resp.status_code != 200:
                err_type = "invalid_key" if resp.status_code in (401, 403) else "rate_limit" if resp.status_code == 429 else "server"
                return CompletionResponse(success=False, model=request.model or depth, latency_ms=latency, error=data.get("detail") or f"HTTP {resp.status_code}", error_type=err_type, http_status=resp.status_code, rate_limit_headers=rl or None)
            return CompletionResponse(
                success=True,
                content=json.dumps(data.get("results") or [], indent=2),
                model=f"tavily-search-{depth}",
                latency_ms=latency,
                usage=None,
                usage_available=False,
                http_status=resp.status_code,
                rate_limit_headers=rl or None,
            )
        except requests.RequestException as e:
            return CompletionResponse(success=False, model=depth, latency_ms=int((time.time() - t0) * 1000), error=str(e), error_type="network")


class SerpApiProvider(BaseProvider):
    PROVIDER_ID = "serpapi"
    PROVIDER_NAME = "SerpApi Search"
    PROVIDER_CATEGORY = "search"
    DEFAULT_MODEL = "google"
    DEFAULT_BASE_URL = "https://serpapi.com"
    SUPPORTS_QUOTA_API = True

    SUPPORTED_MODELS = [
        ModelInfo(id="google", name="Google Search Engine", description="SerpApi Google search", category="search"),
        ModelInfo(id="bing", name="Bing Search Engine", description="SerpApi Bing search", category="search"),
        ModelInfo(id="duckduckgo", name="DuckDuckGo Engine", description="SerpApi DuckDuckGo search", category="search"),
    ]

    def fetch_official_quota(self) -> Dict[str, Any]:
        if is_placeholder_key(self.config.api_key):
            return {"quota_source": "UNAVAILABLE", "message": "API key not configured"}
        try:
            resp = requests.get(
                f"{self.DEFAULT_BASE_URL}/account.json",
                params={"api_key": self.config.api_key},
                timeout=self.get_timeout_seconds(),
            )
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "quota_source": "OFFICIAL DATA",
                    "monthly_limit": data.get("searches_per_month"),
                    "monthly_used": data.get("this_month_usage"),
                    "rate_limit_remaining": data.get("total_searches_left"),
                    "rpm_limit": data.get("account_rate_limit_per_hour"),
                    "plan_name": data.get("plan_name"),
                    "raw": {k: v for k, v in data.items() if k != "api_key"},
                }
        except Exception:
            pass
        return {"quota_source": "UNAVAILABLE", "message": "Quota information unavailable through API"}

    def test_connection(self) -> TestResult:
        if is_placeholder_key(self.config.api_key):
            return TestResult(success=False, status="not_configured", message="API key not configured", error_type="invalid_key")
        t0 = time.time()
        try:
            resp = requests.get(
                f"{self.DEFAULT_BASE_URL}/account.json",
                params={"api_key": self.config.api_key},
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            if resp.status_code == 200:
                data = resp.json()
                left = data.get("total_searches_left")
                plan = data.get("plan_name", "")
                return TestResult(
                    success=True,
                    status="connected",
                    message=f"Connected to SerpApi ({plan}, {left} searches left)",
                    latency_ms=latency,
                    model_tested="google",
                    http_status=200,
                    quota_info={
                        "quota_source": "OFFICIAL DATA",
                        "monthly_limit": data.get("searches_per_month"),
                        "monthly_used": data.get("this_month_usage"),
                        "rate_limit_remaining": left,
                        "plan_name": plan,
                    },
                    models_count=len(self.SUPPORTED_MODELS),
                )
            if resp.status_code in (401, 403):
                return TestResult(success=False, status="auth_error", message="Invalid SerpApi key", latency_ms=latency, error_type="invalid_key", http_status=resp.status_code)
            return TestResult(success=False, status="error", message=f"SerpApi HTTP {resp.status_code}", latency_ms=latency, error_type="server", http_status=resp.status_code)
        except requests.Timeout:
            return TestResult(success=False, status="error", message="SerpApi timeout", error_type="timeout")
        except requests.RequestException as e:
            return TestResult(success=False, status="error", message=f"Network error: {e}", error_type="network")

    def list_models(self) -> List[ModelInfo]:
        return list(self.SUPPORTED_MODELS)

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        engine = request.model or self.config.default_model or "google"
        t0 = time.time()
        try:
            resp = requests.get(
                f"{self.DEFAULT_BASE_URL}/search.json",
                params={"api_key": self.config.api_key, "engine": engine, "q": request.prompt},
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            if resp.status_code != 200:
                err_type = "invalid_key" if resp.status_code in (401, 403) else "rate_limit" if resp.status_code == 429 else "server"
                return CompletionResponse(success=False, model=engine, latency_ms=latency, error=f"HTTP {resp.status_code}", error_type=err_type, http_status=resp.status_code)
            data = resp.json()
            return CompletionResponse(
                success=True,
                content=json.dumps(data.get("organic_results") or [], indent=2),
                model=engine,
                latency_ms=latency,
                usage=None,
                usage_available=False,
                http_status=200,
            )
        except requests.RequestException as e:
            return CompletionResponse(success=False, model=engine, latency_ms=int((time.time() - t0) * 1000), error=str(e), error_type="network")


class GeekflareProvider(BaseProvider):
    PROVIDER_ID = "geekflare"
    PROVIDER_NAME = "Geekflare API"
    PROVIDER_CATEGORY = "web"
    DEFAULT_MODEL = "dns-lookup"
    DEFAULT_BASE_URL = "https://api.geekflare.com"

    SUPPORTED_MODELS = [
        ModelInfo(id="dns-lookup", name="DNS Lookup", description="Geekflare DNS lookup API", category="web"),
        ModelInfo(id="screenshot", name="Website Screenshot", description="Geekflare webpage capture", category="web"),
        ModelInfo(id="broken-link", name="Broken Link Checker", description="Geekflare link audit", category="web"),
    ]

    def test_connection(self) -> TestResult:
        if is_placeholder_key(self.config.api_key):
            return TestResult(success=False, status="not_configured", message="API key not configured", error_type="invalid_key")
        t0 = time.time()
        try:
            resp = requests.post(
                f"{self.DEFAULT_BASE_URL}/dnsrecord",
                headers={"x-api-key": self.config.api_key, "Content-Type": "application/json"},
                json={"url": "example.com"},
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            rl = parse_rate_limit_headers(resp.headers)
            if 200 <= resp.status_code < 300:
                return TestResult(success=True, status="connected", message=f"Connected to Geekflare API (HTTP {resp.status_code})", latency_ms=latency, model_tested="dns-lookup", http_status=resp.status_code, rate_limit_info=rl or None, models_count=len(self.SUPPORTED_MODELS))
            if resp.status_code in (401, 403):
                return TestResult(success=False, status="auth_error", message="Invalid Geekflare x-api-key", latency_ms=latency, error_type="invalid_key", http_status=resp.status_code)
            if resp.status_code == 429:
                return TestResult(success=False, status="rate_limited", message="Geekflare rate limit reached", latency_ms=latency, error_type="rate_limit", http_status=429, rate_limit_info=rl or None)
            return TestResult(success=False, status="error", message=f"Geekflare HTTP {resp.status_code}", latency_ms=latency, error_type="server", http_status=resp.status_code)
        except requests.Timeout:
            return TestResult(success=False, status="error", message="Geekflare timeout", error_type="timeout")
        except requests.RequestException as e:
            return TestResult(success=False, status="error", message=f"Network error: {e}", error_type="network")

    def list_models(self) -> List[ModelInfo]:
        return list(self.SUPPORTED_MODELS)

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        endpoint = "dnsrecord" if "dns" in (request.model or "") else "dnsrecord"
        t0 = time.time()
        try:
            resp = requests.post(
                f"{self.DEFAULT_BASE_URL}/{endpoint}",
                headers={"x-api-key": self.config.api_key, "Content-Type": "application/json"},
                json={"url": request.prompt.strip()},
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            if not (200 <= resp.status_code < 300):
                return CompletionResponse(success=False, model=endpoint, latency_ms=latency, error=f"HTTP {resp.status_code}", error_type="invalid_key" if resp.status_code in (401, 403) else "server", http_status=resp.status_code)
            return CompletionResponse(success=True, content=resp.text, model=endpoint, latency_ms=latency, usage=None, usage_available=False, http_status=resp.status_code)
        except requests.RequestException as e:
            return CompletionResponse(success=False, model=endpoint, latency_ms=int((time.time() - t0) * 1000), error=str(e), error_type="network")


class ExaProvider(BaseProvider):
    PROVIDER_ID = "exa"
    PROVIDER_NAME = "Exa Search"
    PROVIDER_CATEGORY = "search"
    DEFAULT_MODEL = "exa-search-auto"
    DEFAULT_BASE_URL = "https://api.exa.ai"

    SUPPORTED_MODELS = [
        ModelInfo(id="exa-search-auto", name="Exa Auto Search", description="Semantic + keyword web search", category="search"),
    ]

    def test_connection(self) -> TestResult:
        if is_placeholder_key(self.config.api_key):
            return TestResult(success=False, status="not_configured", message="API key not configured", error_type="invalid_key")
        t0 = time.time()
        try:
            resp = requests.post(
                f"{self.DEFAULT_BASE_URL}/search",
                headers={"x-api-key": self.config.api_key, "Content-Type": "application/json"},
                json={"query": "python", "numResults": 1},
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            if resp.status_code == 200:
                return TestResult(success=True, status="connected", message="Connected to Exa Search", latency_ms=latency, model_tested="exa-search-auto", http_status=200, models_count=1)
            if resp.status_code in (401, 403):
                return TestResult(success=False, status="auth_error", message="Invalid Exa API key", latency_ms=latency, error_type="invalid_key", http_status=resp.status_code)
            return TestResult(success=False, status="error", message=f"Exa HTTP {resp.status_code}", latency_ms=latency, error_type="server", http_status=resp.status_code)
        except requests.RequestException as e:
            return TestResult(success=False, status="error", message=str(e), error_type="network")

    def list_models(self) -> List[ModelInfo]:
        return list(self.SUPPORTED_MODELS)

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        t0 = time.time()
        try:
            resp = requests.post(
                f"{self.DEFAULT_BASE_URL}/search",
                headers={"x-api-key": self.config.api_key, "Content-Type": "application/json"},
                json={"query": request.prompt, "numResults": 5},
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            if resp.status_code != 200:
                return CompletionResponse(success=False, model="exa-search-auto", latency_ms=latency, error=f"HTTP {resp.status_code}", http_status=resp.status_code)
            return CompletionResponse(success=True, content=resp.text, model="exa-search-auto", latency_ms=latency, usage_available=False, http_status=200)
        except requests.RequestException as e:
            return CompletionResponse(success=False, model="exa-search-auto", latency_ms=int((time.time() - t0) * 1000), error=str(e), error_type="network")


class FirecrawlProvider(BaseProvider):
    PROVIDER_ID = "firecrawl"
    PROVIDER_NAME = "Firecrawl"
    PROVIDER_CATEGORY = "web"
    DEFAULT_MODEL = "firecrawl-scrape"
    DEFAULT_BASE_URL = "https://api.firecrawl.dev/v1"
    SUPPORTS_QUOTA_API = True

    SUPPORTED_MODELS = [
        ModelInfo(id="firecrawl-scrape", name="Firecrawl Scrape", description="Clean Markdown web scraping", category="web"),
    ]

    def test_connection(self) -> TestResult:
        if is_placeholder_key(self.config.api_key):
            return TestResult(success=False, status="not_configured", message="API key not configured", error_type="invalid_key")
        t0 = time.time()
        try:
            resp = requests.get(
                f"{self.DEFAULT_BASE_URL}/team/credit-usage",
                headers={"Authorization": f"Bearer {self.config.api_key}"},
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            if resp.status_code == 200:
                return TestResult(success=True, status="connected", message="Connected to Firecrawl", latency_ms=latency, model_tested="firecrawl-scrape", http_status=200, models_count=1)
            if resp.status_code in (401, 403):
                return TestResult(success=False, status="auth_error", message="Invalid Firecrawl API key", latency_ms=latency, error_type="invalid_key", http_status=resp.status_code)
            return TestResult(success=False, status="error", message=f"Firecrawl HTTP {resp.status_code}", latency_ms=latency, error_type="server", http_status=resp.status_code)
        except requests.RequestException as e:
            return TestResult(success=False, status="error", message=str(e), error_type="network")

    def list_models(self) -> List[ModelInfo]:
        return list(self.SUPPORTED_MODELS)

    def complete(self, request: CompletionRequest) -> CompletionResponse:
        t0 = time.time()
        try:
            resp = requests.post(
                f"{self.DEFAULT_BASE_URL}/scrape",
                headers={"Authorization": f"Bearer {self.config.api_key}", "Content-Type": "application/json"},
                json={"url": request.prompt.strip()},
                timeout=self.get_timeout_seconds(),
            )
            latency = max(1, int((time.time() - t0) * 1000))
            if resp.status_code != 200:
                return CompletionResponse(success=False, model="firecrawl-scrape", latency_ms=latency, error=f"HTTP {resp.status_code}", http_status=resp.status_code)
            return CompletionResponse(success=True, content=resp.text, model="firecrawl-scrape", latency_ms=latency, usage_available=False, http_status=200)
        except requests.RequestException as e:
            return CompletionResponse(success=False, model="firecrawl-scrape", latency_ms=int((time.time() - t0) * 1000), error=str(e), error_type="network")


ProviderRegistry.register(TavilyProvider)
ProviderRegistry.register(SerpApiProvider)
ProviderRegistry.register(GeekflareProvider)
ProviderRegistry.register(ExaProvider)
ProviderRegistry.register(FirecrawlProvider)
