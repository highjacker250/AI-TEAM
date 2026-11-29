"""
Unified Provider Manager
Handles encrypted API key storage, multi-key rotation, lightweight health & quota checks,
rate-limit/retry handling, usage telemetry, and health/quota-aware routing for AI agents.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .base import (
    BaseProvider,
    CompletionRequest,
    CompletionResponse,
    ProviderConfig,
    ProviderRegistry,
    TestResult,
    get_provider_status,
    is_placeholder_key,
)
from .crypto import (
    decrypt_backup_keys,
    decrypt_secret,
    encrypt_backup_keys,
    encrypt_secret,
    mask_secret,
)
from .telemetry import (
    _ensure_column,
    get_quota_snapshot,
    get_routing_config,
    init_telemetry_tables,
    iso_today_prefix,
    record_api_usage,
    update_quota_snapshot,
)

ROOT = Path(__file__).parent.parent
DB = ROOT / "database.sqlite"

# Providers with free/local usage vs credit/paid usage (used only as explicit fallback guard)
PAID_ONLY_PROVIDERS = {"anthropic", "openai", "deepseek", "xai"}


def _db_path() -> Path:
    if DB != (ROOT / "database.sqlite"):
        return Path(DB)
    env_path = os.environ.get("DATABASE_PATH")
    return Path(env_path) if env_path else DB


def db() -> sqlite3.Connection:
    """Get database connection honoring DATABASE_PATH overrides."""
    conn = sqlite3.connect(_db_path(), timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn


def now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


def init_provider_tables() -> None:
    """Initialize & safely migrate provider tables without deleting existing rows."""
    with db() as c:
        existing_tables = {
            r["name"] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if {"providers", "provider_tests", "agent_provider"}.issubset(existing_tables):
            p_cols = {r["name"] for r in c.execute("PRAGMA table_info(providers)").fetchall()}
            if "daily_request_limit" in p_cols:
                init_telemetry_tables()
                return

        c.execute("""CREATE TABLE IF NOT EXISTS providers(
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            provider_type TEXT NOT NULL,
            api_key TEXT NOT NULL,
            default_model TEXT DEFAULT '',
            timeout INTEGER DEFAULT 30000,
            extra TEXT DEFAULT '{}',
            created TEXT DEFAULT CURRENT_TIMESTAMP,
            updated TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        _ensure_column(c, "providers", "enabled", "INTEGER DEFAULT 1")
        _ensure_column(c, "providers", "category", "TEXT DEFAULT 'llm'")
        _ensure_column(c, "providers", "priority", "INTEGER DEFAULT 100")
        _ensure_column(c, "providers", "backup_keys", "TEXT DEFAULT '[]'")
        _ensure_column(c, "providers", "routing_tags", "TEXT DEFAULT '[]'")
        _ensure_column(c, "providers", "daily_token_limit", "INTEGER")
        _ensure_column(c, "providers", "daily_request_limit", "INTEGER")

        c.execute("""CREATE TABLE IF NOT EXISTS provider_tests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider_id TEXT NOT NULL,
            status TEXT NOT NULL,
            message TEXT,
            latency_ms INTEGER,
            model_tested TEXT,
            error_type TEXT,
            http_status INTEGER,
            models_count INTEGER,
            success INTEGER DEFAULT 0,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        _ensure_column(c, "provider_tests", "http_status", "INTEGER")
        _ensure_column(c, "provider_tests", "models_count", "INTEGER")

        c.execute("""CREATE TABLE IF NOT EXISTS agent_provider(
            agent_id TEXT PRIMARY KEY,
            provider_id TEXT NOT NULL,
            model TEXT DEFAULT '',
            created TEXT DEFAULT CURRENT_TIMESTAMP,
            updated TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
    init_telemetry_tables()


def save_provider(config: ProviderConfig) -> bool:
    """Save or update provider configuration with Fernet-encrypted API keys."""
    init_provider_tables()
    ptype = (config.provider_type or "").strip()
    if not ptype:
        pclass = ProviderRegistry.get(config.provider_id)
        ptype = pclass.PROVIDER_ID if pclass else config.provider_id
    pclass = ProviderRegistry.get(ptype) or ProviderRegistry.get(config.provider_id)
    category = config.category or (getattr(pclass, "PROVIDER_CATEGORY", "llm") if pclass else "llm")

    with db() as c:
        existing = c.execute("SELECT * FROM providers WHERE id=?", (config.provider_id,)).fetchone()
        ex = dict(existing) if existing else {}

        api_key_stored = encrypt_secret(config.api_key) if config.api_key else (ex.get("api_key") or "")
        if config.backup_keys:
            backup_stored = encrypt_backup_keys(config.backup_keys)
        else:
            backup_stored = ex.get("backup_keys") or "[]"

        enabled_val = 1 if (config.enabled if existing is None or config.enabled is not None else ex.get("enabled", 1)) else 0
        priority_val = int(config.priority if config.priority is not None else (ex.get("priority") or 100))
        tags_val = json.dumps(config.routing_tags if config.routing_tags is not None else json.loads(ex.get("routing_tags") or "[]"))

        c.execute(
            """INSERT OR REPLACE INTO providers
               (id, name, provider_type, api_key, default_model, timeout, extra,
                enabled, category, priority, backup_keys, routing_tags,
                daily_token_limit, daily_request_limit, created, updated)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                config.provider_id,
                config.name,
                ptype,
                api_key_stored,
                config.default_model or "",
                int(config.timeout or 30000),
                json.dumps(config.extra or {}),
                enabled_val,
                category,
                priority_val,
                backup_stored,
                tags_val,
                config.daily_token_limit,
                config.daily_request_limit,
                ex.get("created") or now(),
                now(),
            ),
        )
    return True


def _row_to_config(row: sqlite3.Row) -> ProviderConfig:
    d = dict(row)
    extra_raw = d.get("extra")
    try:
        extra = json.loads(extra_raw) if extra_raw else {}
    except Exception:
        extra = {}
    try:
        tags = json.loads(d.get("routing_tags") or "[]")
    except Exception:
        tags = []

    return ProviderConfig(
        provider_id=d["id"],
        name=d["name"],
        api_key=decrypt_secret(d.get("api_key") or ""),
        default_model=d.get("default_model") or "",
        timeout=int(d.get("timeout") or 30000),
        extra=extra if isinstance(extra, dict) else {},
        provider_type=d.get("provider_type") or d["id"],
        enabled=bool(d.get("enabled", 1)),
        category=d.get("category") or "llm",
        priority=int(d.get("priority") or 100),
        backup_keys=decrypt_backup_keys(d.get("backup_keys") or "[]"),
        routing_tags=tags if isinstance(tags, list) else [],
        daily_token_limit=d.get("daily_token_limit"),
        daily_request_limit=d.get("daily_request_limit"),
    )


def get_provider(provider_id: str) -> Optional[ProviderConfig]:
    """Get decrypted provider configuration by ID (never expose directly to frontend)."""
    init_provider_tables()
    with db() as c:
        row = c.execute("SELECT * FROM providers WHERE id=?", (provider_id,)).fetchone()
        if not row:
            return None
        return _row_to_config(row)


def _derive_health_status(config: ProviderConfig, test_row: Optional[sqlite3.Row]) -> str:
    base_status = get_provider_status(config)
    if base_status == "not_configured":
        return "not_configured"
    if not test_row:
        return "unknown"
    st = str(test_row["status"] or "unknown").lower()
    et = str(test_row["error_type"] or "").lower()
    if st == "connected":
        return "online"
    if st in ("invalid_key", "auth_error") or et == "invalid_key":
        return "auth_error"
    if st == "rate_limited" or et == "rate_limit":
        return "rate_limited"
    if st == "quota_exhausted" or et == "quota_exhausted":
        return "quota_exhausted"
    if st == "degraded":
        return "degraded"
    return "offline"


def get_provider_for_frontend(provider_id: str) -> Optional[Dict[str, Any]]:
    """Get provider configuration safe for frontend (masked keys only)."""
    config = get_provider(provider_id)
    if not config:
        return None

    provider_class = ProviderRegistry.get(config.provider_type or provider_id) or ProviderRegistry.get(provider_id)
    mask_fn = mask_secret
    if provider_class:
        temp_provider = provider_class(config)
        mask_fn = temp_provider.mask_api_key

    with db() as c:
        test_row = c.execute(
            "SELECT * FROM provider_tests WHERE provider_id=? ORDER BY id DESC LIMIT 1",
            (provider_id,),
        ).fetchone()

    last_test = None
    if test_row:
        last_test = TestResult(
            success=test_row["status"] == "connected",
            status=test_row["status"],
            message=test_row["message"],
            latency_ms=test_row["latency_ms"],
            model_tested=test_row["model_tested"],
            error_type=test_row["error_type"],
            http_status=test_row["http_status"] if "http_status" in test_row.keys() else None,
            models_count=test_row["models_count"] if "models_count" in test_row.keys() else None,
        )

    safe_extra = dict(config.extra or {})
    for sensitive in ("api_key", "token", "secret"):
        if sensitive in safe_extra:
            safe_extra[sensitive] = mask_secret(str(safe_extra[sensitive]))

    health_state = _derive_health_status(config, test_row)
    return {
        "id": config.provider_id,
        "name": config.name,
        "provider_type": config.provider_type or config.provider_id,
        "category": config.category or (getattr(provider_class, "PROVIDER_CATEGORY", "llm") if provider_class else "llm"),
        "api_key_masked": mask_fn(config.api_key) if config.api_key else "",
        "has_key": bool(config.api_key and not is_placeholder_key(config.api_key)),
        "backup_keys_masked": [mask_fn(k) for k in config.backup_keys],
        "backup_keys_count": len(config.backup_keys),
        "default_model": config.default_model,
        "timeout": config.timeout,
        "enabled": config.enabled,
        "priority": config.priority,
        "routing_tags": config.routing_tags,
        "daily_token_limit": config.daily_token_limit,
        "daily_request_limit": config.daily_request_limit,
        "extra": safe_extra,
        "supports_quota_api": bool(getattr(provider_class, "SUPPORTS_QUOTA_API", False)) if provider_class else False,
        "supports_dynamic_models": bool(getattr(provider_class, "SUPPORTS_DYNAMIC_MODELS", False)) if provider_class else False,
        "requires_api_key": bool(getattr(provider_class, "REQUIRES_API_KEY", True)) if provider_class else True,
        "is_paid_only": config.provider_id in PAID_ONLY_PROVIDERS or (config.provider_type in PAID_ONLY_PROVIDERS),
        "status": get_provider_status(config, last_test),
        "health_state": health_state,
        "last_test": {
            "status": last_test.status,
            "message": last_test.message,
            "latency_ms": last_test.latency_ms,
            "model_tested": last_test.model_tested,
            "error_type": last_test.error_type,
            "http_status": last_test.http_status,
            "models_count": last_test.models_count,
            "created": test_row["created"],
        } if test_row and last_test else None,
    }


def list_providers() -> List[Dict[str, Any]]:
    init_provider_tables()
    with db() as c:
        rows = c.execute("SELECT id FROM providers ORDER BY priority ASC, created ASC").fetchall()
    return [p for p in (get_provider_for_frontend(r["id"]) for r in rows) if p]


def set_provider_enabled(provider_id: str, enabled: bool) -> bool:
    init_provider_tables()
    with db() as c:
        cur = c.execute("UPDATE providers SET enabled=?, updated=? WHERE id=?", (1 if enabled else 0, now(), provider_id))
        return cur.rowcount > 0


def delete_provider(provider_id: str) -> bool:
    init_provider_tables()
    with db() as c:
        c.execute("DELETE FROM providers WHERE id=?", (provider_id,))
        c.execute("DELETE FROM provider_tests WHERE provider_id=?", (provider_id,))
        c.execute("DELETE FROM agent_provider WHERE provider_id=?", (provider_id,))
        c.execute("DELETE FROM provider_quota WHERE provider_id=?", (provider_id,))
    return True


def save_test_result(provider_id: str, result: TestResult) -> None:
    init_provider_tables()
    with db() as c:
        c.execute(
            """INSERT INTO provider_tests
               (provider_id, status, message, latency_ms, model_tested, error_type, http_status, models_count, created)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                provider_id,
                result.status,
                result.message,
                result.latency_ms,
                result.model_tested,
                result.error_type,
                result.http_status,
                result.models_count,
                now(),
            ),
        )
    if result.rate_limit_info or result.quota_info:
        update_quota_snapshot(provider_id, result.rate_limit_info, result.quota_info)


def test_provider(provider_id: str) -> TestResult:
    """Lightweight connection + official quota check without wasting completion tokens."""
    config = get_provider(provider_id)
    if not config:
        return TestResult(success=False, status="error", message="Provider not configured", error_type="unknown")

    provider = ProviderRegistry.create_instance(config)
    if not provider:
        return TestResult(success=False, status="error", message=f"Unknown provider type: {config.provider_type or provider_id}", error_type="unknown")

    result = provider.test_connection()
    # Try primary backup key automatically if primary fails auth or rate limit
    if not result.success and result.error_type in ("invalid_key", "rate_limit") and config.backup_keys:
        for bk in config.backup_keys:
            alt_cfg = ProviderConfig(**{**config.__dict__, "api_key": bk})
            alt_inst = ProviderRegistry.create_instance(alt_cfg)
            if alt_inst:
                alt_res = alt_inst.test_connection()
                if alt_res.success:
                    result = alt_res
                    result.message = f"{alt_res.message} (via backup key)"
                    break

    save_test_result(provider_id, result)
    # Record zero-token health check result into telemetry alerts (do NOT skew token stats)
    from .telemetry import evaluate_alerts_for_provider
    evaluate_alerts_for_provider(provider_id, success=result.success, error_type=result.error_type, error_details=result.message)
    return result


def refresh_provider_quota(provider_id: str) -> Dict[str, Any]:
    config = get_provider(provider_id)
    if not config:
        return {"quota_source": "UNAVAILABLE", "message": "Provider not found"}
    provider = ProviderRegistry.create_instance(config)
    if not provider:
        return {"quota_source": "UNAVAILABLE", "message": "Unsupported provider"}
    quota = provider.fetch_official_quota()
    if quota and quota.get("quota_source") != "UNAVAILABLE":
        update_quota_snapshot(provider_id, None, quota)
    return get_quota_snapshot(provider_id)


def _check_provider_daily_budget(config: ProviderConfig) -> Optional[str]:
    if not config.daily_request_limit and not config.daily_token_limit:
        return None
    today = iso_today_prefix()
    with db() as c:
        row = c.execute(
            """SELECT COUNT(*) as reqs, COALESCE(SUM(total_tokens), 0) as toks
               FROM provider_usage WHERE provider_id=? AND created LIKE ?""",
            (config.provider_id, f"{today}%"),
        ).fetchone()
    if config.daily_request_limit and int(row["reqs"] or 0) >= int(config.daily_request_limit):
        return f"Daily request limit ({config.daily_request_limit}) reached for {config.name}"
    if config.daily_token_limit and int(row["toks"] or 0) >= int(config.daily_token_limit):
        return f"Daily token limit ({config.daily_token_limit}) reached for {config.name}"
    return None


def complete_with_provider(provider_id: str, request: CompletionRequest, routing_reason: str = "direct") -> CompletionResponse:
    """Unified provider call with enablement, budget, retry/rate-limit, key rotation & telemetry."""
    config = get_provider(provider_id)
    if not config:
        return CompletionResponse(success=False, error="Provider not configured", error_type="unknown")
    if not config.enabled:
        return CompletionResponse(success=False, error=f"Provider '{config.name}' is disabled", error_type="disabled")

    budget_err = _check_provider_daily_budget(config)
    if budget_err:
        return CompletionResponse(success=False, error=budget_err, error_type="quota_exhausted")

    pclass = ProviderRegistry.get(config.provider_type or provider_id) or ProviderRegistry.get(provider_id)
    if not pclass:
        return CompletionResponse(success=False, error=f"Unknown provider type: {config.provider_type or provider_id}", error_type="unknown")

    keys_to_try = [(0, config.api_key)] + [(idx + 1, bk) for idx, bk in enumerate(config.backup_keys or []) if bk]
    last_resp = CompletionResponse(success=False, error="No credentials configured", error_type="invalid_key")

    for slot, key_val in keys_to_try:
        attempt_cfg = ProviderConfig(**{**config.__dict__, "api_key": key_val})
        provider = pclass(attempt_cfg)

        # Up to 2 attempts on transient rate_limit/server errors respecting Retry-After (<= 3s cap)
        for retry_idx in range(2):
            resp = provider.complete(request)
            last_resp = resp

            usage = resp.usage or {}
            record_api_usage(
                provider_id=provider_id,
                model=resp.model or request.model or config.default_model,
                latency_ms=resp.latency_ms,
                success=resp.success,
                prompt_tokens=usage.get("prompt_tokens") if resp.usage_available else None,
                completion_tokens=usage.get("completion_tokens") if resp.usage_available else None,
                total_tokens=usage.get("total_tokens") if resp.usage_available else None,
                cached_tokens=resp.cached_tokens,
                reasoning_tokens=resp.reasoning_tokens,
                error_type=resp.error_type,
                error_details=resp.error or "",
                http_status=resp.http_status,
                agent_id=request.agent_id,
                task_id=request.task_id,
                estimated_cost=resp.estimated_cost,
                cost_source=resp.cost_source,
                usage_available=resp.usage_available,
                routing_reason=routing_reason,
                key_slot=slot,
            )
            if resp.rate_limit_headers or resp.quota_metadata:
                update_quota_snapshot(provider_id, resp.rate_limit_headers, resp.quota_metadata)

            if resp.success:
                return resp

            if resp.error_type in ("rate_limit", "server") and retry_idx == 0:
                retry_sec = 0.5
                if resp.rate_limit_headers and resp.rate_limit_headers.get("retry_after_sec"):
                    retry_sec = min(3.0, float(resp.rate_limit_headers["retry_after_sec"]))
                time.sleep(retry_sec)
                continue
            break

        # Only rotate key on key auth / rate-limit errors
        if last_resp.error_type not in ("rate_limit", "invalid_key", "quota_exhausted"):
            break

    return last_resp


def select_route(
    preferred_provider: Optional[str] = None,
    agent_id: str = "",
    task_type: str = "general",
    min_context_tokens: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Choose an approved, healthy, enabled provider + model with full routing explanation.
    Never silently routes to unapproved paid-only APIs.
    """
    rc = get_routing_config()
    approved = set(rc.get("approved_providers") or [])
    allow_paid = bool(rc.get("allow_paid_fallback"))
    fallback_chain = rc.get("fallback_chain") or []
    strategy = rc.get("strategy") or "health_latency"

    all_providers = list_providers()
    by_id = {p["id"]: p for p in all_providers}

    # Resolve agent preferred provider if omitted
    if not preferred_provider and agent_id:
        assign = get_agent_provider(agent_id)
        if assign:
            preferred_provider = assign.get("provider_id")

    def is_eligible(p: Dict[str, Any], is_preferred: bool = False) -> tuple[bool, str]:
        if not p.get("enabled", True):
            return False, "provider disabled"
        if p.get("category") != "llm" and task_type not in ("search", "web"):
            return False, f"category '{p.get('category')}' not eligible for LLM completion"
        if p.get("requires_api_key", True) and not p.get("has_key"):
            return False, "API key not configured"
        if not is_preferred:
            if approved and p["id"] not in approved:
                return False, "not in approved fallback providers"
            if p.get("is_paid_only") and not allow_paid and p["id"] not in approved:
                return False, "paid-only provider blocked for silent fallback"
        hs = p.get("health_state") or "unknown"
        if hs in ("auth_error", "quota_exhausted", "offline"):
            return False, f"health state is {hs}"
        q = get_quota_snapshot(p["id"])
        if q.get("rpm_remaining") == 0 or q.get("rpd_remaining") == 0 or q.get("rate_limit_remaining") == 0:
            return False, "remaining quota/rate limit is 0"
        return True, "eligible"

    def pick_model_for(p: Dict[str, Any]) -> str:
        if agent_id:
            assign = get_agent_provider(agent_id)
            if assign and assign.get("provider_id") == p["id"] and assign.get("model"):
                return assign["model"]
        if p.get("default_model"):
            return p["default_model"]
        models = get_available_models(p["id"])
        if min_context_tokens:
            sized = [m for m in models if (m.get("context_length") or 0) >= min_context_tokens]
            if sized:
                return sized[0]["id"]
        return models[0]["id"] if models else ""

    # 1. Try preferred provider first when eligible
    evaluated: List[Dict[str, Any]] = []
    if preferred_provider and preferred_provider in by_id:
        pref = by_id[preferred_provider]
        ok, reason = is_eligible(pref, is_preferred=True)
        evaluated.append({"provider_id": pref["id"], "eligible": ok, "reason": reason})
        if ok:
            model = pick_model_for(pref)
            return {
                "success": True,
                "provider_id": pref["id"],
                "provider_name": pref["name"],
                "model": model,
                "fallback_used": False,
                "reason": f"Selected preferred provider '{pref['name']}' (health={pref['health_state']}, strategy={strategy})",
                "candidates": evaluated,
            }

    # 2. Evaluate ordered fallback candidates
    ordered_ids = [pid for pid in fallback_chain if pid in by_id] + [p["id"] for p in all_providers if p["id"] not in fallback_chain]
    eligible_list = []
    for pid in ordered_ids:
        if pid == preferred_provider:
            continue
        p = by_id[pid]
        ok, reason = is_eligible(p, is_preferred=False)
        q = get_quota_snapshot(pid)
        lat = (p.get("last_test") or {}).get("latency_ms") or 9999
        is_online = 0 if p.get("health_state") == "online" else (1 if p.get("health_state") in ("unknown", "configured") else 2)
        evaluated.append({"provider_id": pid, "eligible": ok, "reason": reason, "latency_ms": lat, "health": p.get("health_state")})
        if ok:
            eligible_list.append((is_online, p.get("priority", 100), lat, -(q.get("rate_limit_remaining") or 0), p))

    if not eligible_list:
        return {
            "success": False,
            "provider_id": None,
            "model": None,
            "fallback_used": False,
            "reason": "No eligible, healthy, enabled, and approved providers available",
            "candidates": evaluated,
        }

    if strategy == "priority":
        eligible_list.sort(key=lambda item: (item[0], item[1], item[2]))
    elif strategy == "quota_aware":
        eligible_list.sort(key=lambda item: (item[0], item[3], item[2]))
    else:  # health_latency / preferred_first
        eligible_list.sort(key=lambda item: (item[0], item[2], item[1]))

    chosen = eligible_list[0][4]
    model = pick_model_for(chosen)
    return {
        "success": True,
        "provider_id": chosen["id"],
        "provider_name": chosen["name"],
        "model": model,
        "fallback_used": bool(preferred_provider and chosen["id"] != preferred_provider),
        "reason": f"Selected '{chosen['name']}' via {strategy} (health={chosen['health_state']}, latency={(chosen.get('last_test') or {}).get('latency_ms', 'n/a')}ms)",
        "candidates": evaluated,
    }


def complete_for_agent(
    agent_id: str,
    request: CompletionRequest,
    task_id: str = "",
    preferred_provider: Optional[str] = None,
    task_type: str = "general",
) -> CompletionResponse:
    """Unified agent completion entry point enforcing routing, budgets, and per-agent tracking."""
    request.agent_id = agent_id or request.agent_id
    request.task_id = str(task_id or request.task_id or "")
    request.task_type = task_type or request.task_type

    route = select_route(preferred_provider=preferred_provider, agent_id=request.agent_id, task_type=task_type)
    if not route.get("success") or not route.get("provider_id"):
        return CompletionResponse(
            success=False,
            error=route.get("reason") or "No approved healthy provider available for agent",
            error_type="routing_unavailable",
        )

    if not request.model:
        request.model = route.get("model") or ""
    return complete_with_provider(route["provider_id"], request, routing_reason=route.get("reason", "routed"))


def get_available_models(provider_id: str) -> List[Dict[str, Any]]:
    config = get_provider(provider_id)
    if not config:
        return []
    provider = ProviderRegistry.create_instance(config)
    if not provider:
        return []
    models = provider.list_models()
    return [
        {
            "id": m.id,
            "name": m.name,
            "description": m.description,
            "max_tokens": m.max_tokens,
            "supports_streaming": m.supports_streaming,
            "context_length": m.context_length,
            "pricing_input": m.pricing_input,
            "pricing_output": m.pricing_output,
            "category": m.category,
        }
        for m in models
    ]


def assign_agent_provider(agent_id: str, provider_id: str, model: str = "") -> bool:
    init_provider_tables()
    config = get_provider(provider_id)
    if not config:
        return False
    with db() as c:
        agent = c.execute("SELECT id FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not agent:
            return False
        c.execute(
            """INSERT OR REPLACE INTO agent_provider
               (agent_id, provider_id, model, updated)
               VALUES(?,?,?,?)""",
            (agent_id, provider_id, model, now()),
        )
    return True


def get_agent_provider(agent_id: str) -> Optional[Dict[str, Any]]:
    init_provider_tables()
    with db() as c:
        row = c.execute("SELECT * FROM agent_provider WHERE agent_id=?", (agent_id,)).fetchone()
        if not row:
            return None
        provider_info = get_provider_for_frontend(row["provider_id"])
        return {
            "agent_id": row["agent_id"],
            "provider_id": row["provider_id"],
            "model": row["model"],
            "provider": provider_info,
        }


def get_all_agent_providers() -> List[Dict[str, Any]]:
    init_provider_tables()
    with db() as c:
        rows = c.execute("SELECT * FROM agent_provider").fetchall()
    return [a for a in (get_agent_provider(r["agent_id"]) for r in rows) if a]


def remove_agent_provider(agent_id: str) -> bool:
    init_provider_tables()
    with db() as c:
        c.execute("DELETE FROM agent_provider WHERE agent_id=?", (agent_id,))
    return True


def get_provider_instance(provider_id: str) -> Optional[BaseProvider]:
    config = get_provider(provider_id)
    if not config:
        return None
    return ProviderRegistry.create_instance(config)
