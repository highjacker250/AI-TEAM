"""
Provider API - Unified API Control Center Blueprint
Real health monitoring, token/request analytics, quota & rate-limit tracking,
alerts & Telegram settings, and health/quota-aware routing.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from flask import Blueprint, jsonify, request

from .base import CompletionRequest, ProviderConfig, ProviderRegistry
from .manager import (
    complete_with_provider,
    delete_provider,
    get_available_models,
    get_provider,
    get_provider_for_frontend,
    list_providers,
    refresh_provider_quota,
    save_provider,
    select_route,
    set_provider_enabled,
    test_provider,
)
from .telemetry import (
    _send_telegram_notification,
    get_alert_settings,
    get_conn,
    get_quota_snapshot,
    get_routing_config,
    init_telemetry_tables,
    iso_today_prefix,
    record_api_usage,
    save_alert_settings,
    save_routing_config,
)

provider_api = Blueprint("provider_api", __name__, url_prefix="/api/providers")


def _compute_health_summary(provider_id: str, p_frontend: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Compute truthful health state from configured state and provider_tests history."""
    pf = p_frontend or get_provider_for_frontend(provider_id)
    with get_conn() as c:
        tests = c.execute(
            "SELECT status, message, latency_ms, error_type, created FROM provider_tests WHERE provider_id=? ORDER BY id DESC LIMIT 10",
            (provider_id,),
        ).fetchall()

    consecutive_failures = 0
    for t in tests:
        if t["status"] == "connected":
            break
        consecutive_failures += 1

    last_test = dict(tests[0]) if tests else None
    health_state = (pf or {}).get("health_state") or "unknown"
    if consecutive_failures >= 3 and health_state not in ("auth_error", "quota_exhausted", "not_configured"):
        health_state = "degraded" if last_test and last_test["status"] == "connected" else "offline"

    return {
        "provider_id": provider_id,
        "status": health_state,
        "latency_ms": last_test["latency_ms"] if last_test and last_test["latency_ms"] is not None else None,
        "last_check": last_test["created"] if last_test else None,
        "consecutive_failures": consecutive_failures,
        "last_error": last_test["message"] if last_test and last_test["status"] != "connected" else None,
    }


def _provider_usage_metrics(provider_id: str) -> Dict[str, Any]:
    """Aggregate real request, token, latency & error metrics; keep missing metadata distinct from 0."""
    init_telemetry_tables()
    today = iso_today_prefix()
    with get_conn() as c:
        tot = c.execute(
            """SELECT
                 COUNT(*) as total_requests,
                 SUM(CASE WHEN created LIKE ? THEN 1 ELSE 0 END) as today_requests,
                 SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) as total_errors,
                 AVG(CASE WHEN success = 1 AND latency_ms IS NOT NULL THEN latency_ms END) as avg_latency_ms,
                 SUM(CASE WHEN usage_available = 1 THEN 1 ELSE 0 END) as usage_rows,
                 SUM(prompt_tokens) as input_tokens,
                 SUM(completion_tokens) as output_tokens,
                 SUM(total_tokens) as total_tokens,
                 SUM(cached_tokens) as cached_tokens,
                 SUM(reasoning_tokens) as reasoning_tokens,
                 SUM(CASE WHEN created LIKE ? THEN total_tokens END) as today_tokens,
                 SUM(CASE WHEN estimated_cost IS NOT NULL THEN estimated_cost END) as total_cost,
                 SUM(CASE WHEN estimated_cost IS NOT NULL THEN 1 ELSE 0 END) as cost_rows,
                 MAX(CASE WHEN success = 1 THEN created END) as last_success_at,
                 MAX(CASE WHEN success = 0 THEN created END) as last_error_at
               FROM provider_usage
               WHERE provider_id = ?""",
            (f"{today}%", f"{today}%", provider_id),
        ).fetchone()

        last_err_row = c.execute(
            "SELECT error_type, error_details, http_status, created FROM provider_usage WHERE provider_id=? AND success=0 ORDER BY id DESC LIMIT 1",
            (provider_id,),
        ).fetchone()

    total_reqs = int(tot["total_requests"] or 0)
    today_reqs = int(tot["today_requests"] or 0)
    errors = int(tot["total_errors"] or 0)
    usage_rows = int(tot["usage_rows"] or 0)
    cost_rows = int(tot["cost_rows"] or 0)

    return {
        "total_requests": total_reqs,
        "requests_today": today_reqs,
        "errors": errors,
        "error_rate": round((errors / total_reqs) * 100, 2) if total_reqs > 0 else 0.0,
        "avg_latency_ms": round(float(tot["avg_latency_ms"]), 1) if tot["avg_latency_ms"] is not None else None,
        "usage_available": usage_rows > 0,
        "input_tokens": int(tot["input_tokens"]) if tot["input_tokens"] is not None else None,
        "output_tokens": int(tot["output_tokens"]) if tot["output_tokens"] is not None else None,
        "total_tokens": int(tot["total_tokens"]) if tot["total_tokens"] is not None else None,
        "cached_tokens": int(tot["cached_tokens"]) if tot["cached_tokens"] is not None else None,
        "reasoning_tokens": int(tot["reasoning_tokens"]) if tot["reasoning_tokens"] is not None else None,
        "tokens_today": int(tot["today_tokens"]) if tot["today_tokens"] is not None else None,
        "estimated_cost": round(float(tot["total_cost"]), 6) if cost_rows > 0 and tot["total_cost"] is not None else None,
        "last_success_at": tot["last_success_at"],
        "last_error_at": tot["last_error_at"],
        "last_error": dict(last_err_row) if last_err_row else None,
    }


def _model_count_for_card(p_frontend: Dict[str, Any]) -> int:
    last_cnt = (p_frontend.get("last_test") or {}).get("models_count")
    if isinstance(last_cnt, int) and last_cnt > 0:
        return last_cnt
    pclass = ProviderRegistry.get(p_frontend.get("provider_type") or p_frontend["id"])
    if pclass:
        return len(getattr(pclass, "SUPPORTED_MODELS", []) or getattr(pclass, "FALLBACK_MODELS", []) or [])
    return 0


# ============================================================================
# Control Center Unified Endpoints
# ============================================================================

@provider_api.get("/control-center/overview")
def api_control_center_overview():
    """Complete API Control Center dashboard overview, provider cards & agent consumption."""
    init_telemetry_tables()
    providers = list_providers()
    today = iso_today_prefix()

    cards = []
    healthy_count = 0
    offline_error_count = 0
    enabled_count = 0

    for p in providers:
        pid = p["id"]
        health = _compute_health_summary(pid, p)
        usage = _provider_usage_metrics(pid)
        quota = get_quota_snapshot(pid)
        models_count = _model_count_for_card(p)

        if p.get("enabled"):
            enabled_count += 1
        hs = health["status"]
        if hs == "online":
            healthy_count += 1
        elif hs in ("offline", "auth_error", "quota_exhausted", "degraded", "rate_limited"):
            offline_error_count += 1

        last_err_msg = (usage.get("last_error") or {}).get("error_details") or health.get("last_error")
        cards.append({
            **p,
            "health": health,
            "models_count": models_count,
            "usage": usage,
            "quota": quota,
            "last_success_at": usage["last_success_at"] or (p["last_test"]["created"] if p.get("last_test") and p["last_test"]["status"] == "connected" else None),
            "last_error": last_err_msg,
            "last_error_at": usage["last_error_at"] or (p["last_test"]["created"] if p.get("last_test") and p["last_test"]["status"] != "connected" else None),
            "latency_ms": health["latency_ms"],
        })

    with get_conn() as c:
        agg = c.execute(
            """SELECT
                 COUNT(*) as total_requests,
                 SUM(CASE WHEN created LIKE ? THEN 1 ELSE 0 END) as today_requests,
                 SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) as total_errors,
                 AVG(CASE WHEN success = 1 AND latency_ms IS NOT NULL THEN latency_ms END) as avg_latency,
                 SUM(prompt_tokens) as input_tokens,
                 SUM(completion_tokens) as output_tokens,
                 SUM(cached_tokens) as cached_tokens,
                 SUM(reasoning_tokens) as reasoning_tokens,
                 SUM(total_tokens) as total_tokens,
                 SUM(CASE WHEN estimated_cost IS NOT NULL THEN estimated_cost END) as total_cost,
                 SUM(CASE WHEN estimated_cost IS NOT NULL THEN 1 ELSE 0 END) as cost_rows,
                 SUM(CASE WHEN usage_available = 1 THEN 1 ELSE 0 END) as usage_rows
               FROM provider_usage""",
            (f"{today}%",),
        ).fetchone()

        top_prov_row = c.execute(
            "SELECT provider_id, COUNT(*) as cnt FROM provider_usage GROUP BY provider_id ORDER BY cnt DESC LIMIT 1"
        ).fetchone()
        top_model_row = c.execute(
            "SELECT model, COUNT(*) as cnt FROM provider_usage WHERE model != '' GROUP BY model ORDER BY cnt DESC LIMIT 1"
        ).fetchone()
        agent_rows = c.execute(
            """SELECT
                 COALESCE(NULLIF(agent_id, ''), 'direct/system') as agent_id,
                 provider_id,
                 COUNT(*) as requests,
                 SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) as errors,
                 SUM(total_tokens) as total_tokens,
                 SUM(prompt_tokens) as input_tokens,
                 SUM(completion_tokens) as output_tokens,
                 AVG(latency_ms) as avg_latency_ms,
                 MAX(created) as last_used
               FROM provider_usage
               GROUP BY COALESCE(NULLIF(agent_id, ''), 'direct/system'), provider_id
               ORDER BY requests DESC"""
        ).fetchall()
        open_alerts_count = c.execute("SELECT COUNT(*) as cnt FROM api_alerts WHERE resolved=0").fetchone()["cnt"]

    total_reqs = int(agg["total_requests"] or 0)
    total_errs = int(agg["total_errors"] or 0)
    cost_rows = int(agg["cost_rows"] or 0)

    return jsonify({
        "overview": {
            "total_configured": len(providers),
            "healthy_providers": healthy_count,
            "offline_error_providers": offline_error_count,
            "enabled_providers": enabled_count,
            "total_requests": total_reqs,
            "today_requests": int(agg["today_requests"] or 0),
            "total_tokens": int(agg["total_tokens"]) if agg["total_tokens"] is not None else None,
            "input_tokens": int(agg["input_tokens"]) if agg["input_tokens"] is not None else None,
            "output_tokens": int(agg["output_tokens"]) if agg["output_tokens"] is not None else None,
            "cached_tokens": int(agg["cached_tokens"]) if agg["cached_tokens"] is not None else None,
            "reasoning_tokens": int(agg["reasoning_tokens"]) if agg["reasoning_tokens"] is not None else None,
            "usage_available_requests": int(agg["usage_rows"] or 0),
            "estimated_cost": round(float(agg["total_cost"]), 6) if cost_rows > 0 and agg["total_cost"] is not None else None,
            "cost_note": "Official / reported pricing" if cost_rows > 0 else "Pricing unavailable",
            "error_rate": round((total_errs / total_reqs) * 100, 2) if total_reqs > 0 else 0.0,
            "avg_latency_ms": round(float(agg["avg_latency"]), 1) if agg["avg_latency"] is not None else None,
            "most_used_provider": top_prov_row["provider_id"] if top_prov_row else None,
            "most_used_model": top_model_row["model"] if top_model_row else None,
            "open_alerts": int(open_alerts_count or 0),
        },
        "providers": cards,
        "agent_consumption": [dict(r) for r in agent_rows],
        "catalog": ProviderRegistry.list_providers(),
        "routing": get_routing_config(),
    })


@provider_api.get("/control-center/provider/<provider_id>")
def api_control_center_provider_detail(provider_id: str):
    """Detailed monitoring payload for a single provider."""
    init_telemetry_tables()
    p = get_provider_for_frontend(provider_id)
    if not p:
        return jsonify({"error": "Provider not found", "code": "NOT_FOUND"}), 404

    discover = request.args.get("discover", "0") == "1"
    health = _compute_health_summary(provider_id, p)
    usage = _provider_usage_metrics(provider_id)
    quota = refresh_provider_quota(provider_id) if discover else get_quota_snapshot(provider_id)

    models_list: List[Dict[str, Any]] = []
    models_error = None
    if discover or p.get("has_key") or not p.get("requires_api_key", True):
        try:
            models_list = get_available_models(provider_id)
        except Exception as e:
            models_error = str(e)

    with get_conn() as c:
        daily = c.execute(
            """SELECT
                 substr(created, 1, 10) as day,
                 COUNT(*) as requests,
                 SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) as errors,
                 SUM(prompt_tokens) as input_tokens,
                 SUM(completion_tokens) as output_tokens,
                 SUM(cached_tokens) as cached_tokens,
                 SUM(reasoning_tokens) as reasoning_tokens,
                 SUM(total_tokens) as total_tokens,
                 AVG(latency_ms) as avg_latency_ms
               FROM provider_usage
               WHERE provider_id = ?
               GROUP BY substr(created, 1, 10)
               ORDER BY day DESC
               LIMIT 30""",
            (provider_id,),
        ).fetchall()

        failures = c.execute(
            """SELECT id, model, error_type, error_details, http_status, latency_ms, agent_id, task_id, created
               FROM provider_usage
               WHERE provider_id = ? AND success = 0
               ORDER BY id DESC
               LIMIT 50""",
            (provider_id,),
        ).fetchall()

        rate_limits = c.execute(
            """SELECT id, model, http_status, error_details, created
               FROM provider_usage
               WHERE provider_id = ? AND (error_type = 'rate_limit' OR http_status = 429)
               ORDER BY id DESC
               LIMIT 30""",
            (provider_id,),
        ).fetchall()

        health_hist = c.execute(
            """SELECT status, message, latency_ms, model_tested, error_type, http_status, models_count, created
               FROM provider_tests
               WHERE provider_id = ?
               ORDER BY id DESC
               LIMIT 40""",
            (provider_id,),
        ).fetchall()

        top_models = c.execute(
            """SELECT model, COUNT(*) as requests, SUM(total_tokens) as total_tokens,
                 SUM(CASE WHEN success=0 THEN 1 ELSE 0 END) as errors, AVG(latency_ms) as avg_latency_ms
               FROM provider_usage
               WHERE provider_id = ? AND model != ''
               GROUP BY model
               ORDER BY requests DESC
               LIMIT 15""",
            (provider_id,),
        ).fetchall()

    return jsonify({
        "provider": p,
        "health": health,
        "usage": usage,
        "quota": quota,
        "models": models_list,
        "models_error": models_error,
        "daily_history": list(reversed([dict(r) for r in daily])),
        "failures": [dict(r) for r in failures],
        "rate_limit_history": [dict(r) for r in rate_limits],
        "health_history": [dict(r) for r in health_hist],
        "top_models": [dict(r) for r in top_models],
    })


@provider_api.get("/control-center/analytics")
def api_control_center_analytics():
    """Full daily/weekly/monthly usage analytics across providers, models, and agents."""
    init_telemetry_tables()
    days = min(max(int(request.args.get("days", 30)), 1), 365)
    provider_filter = (request.args.get("provider_id") or "").strip()
    cutoff_day = (datetime.now().astimezone() - timedelta(days=days)).strftime("%Y-%m-%d")
    cutoff_7d = (datetime.now().astimezone() - timedelta(days=7)).strftime("%Y-%m-%d")
    cutoff_30d = (datetime.now().astimezone() - timedelta(days=30)).strftime("%Y-%m-%d")
    today = iso_today_prefix()

    where_extra = " AND provider_id = ?" if provider_filter else ""
    base_params: tuple = (provider_filter,) if provider_filter else ()

    with get_conn() as c:
        daily = c.execute(
            f"""SELECT
                  substr(created, 1, 10) as day,
                  COUNT(*) as requests,
                  SUM(CASE WHEN success=0 THEN 1 ELSE 0 END) as errors,
                  SUM(prompt_tokens) as input_tokens,
                  SUM(completion_tokens) as output_tokens,
                  SUM(cached_tokens) as cached_tokens,
                  SUM(reasoning_tokens) as reasoning_tokens,
                  SUM(total_tokens) as total_tokens,
                  AVG(latency_ms) as avg_latency_ms
                FROM provider_usage
                WHERE substr(created, 1, 10) >= ? {where_extra}
                GROUP BY substr(created, 1, 10)
                ORDER BY day ASC""",
            (cutoff_day, *base_params),
        ).fetchall()

        windows = {}
        for label, since in (("daily", today), ("weekly", cutoff_7d), ("monthly", cutoff_30d)):
            row = c.execute(
                f"""SELECT
                      COUNT(*) as requests,
                      SUM(CASE WHEN success=0 THEN 1 ELSE 0 END) as errors,
                      SUM(prompt_tokens) as input_tokens,
                      SUM(completion_tokens) as output_tokens,
                      SUM(cached_tokens) as cached_tokens,
                      SUM(reasoning_tokens) as reasoning_tokens,
                      SUM(total_tokens) as total_tokens,
                      AVG(latency_ms) as avg_latency_ms
                    FROM provider_usage
                    WHERE substr(created, 1, 10) >= ? {where_extra}""",
                (since, *base_params),
            ).fetchone()
            windows[label] = dict(row)

        by_provider = c.execute(
            """SELECT
                 provider_id,
                 COUNT(*) as requests,
                 SUM(CASE WHEN success=0 THEN 1 ELSE 0 END) as errors,
                 SUM(prompt_tokens) as input_tokens,
                 SUM(completion_tokens) as output_tokens,
                 SUM(cached_tokens) as cached_tokens,
                 SUM(reasoning_tokens) as reasoning_tokens,
                 SUM(total_tokens) as total_tokens,
                 AVG(latency_ms) as avg_latency_ms
               FROM provider_usage
               GROUP BY provider_id
               ORDER BY requests DESC"""
        ).fetchall()

        by_model = c.execute(
            f"""SELECT
                  provider_id,
                  model,
                  COUNT(*) as requests,
                  SUM(CASE WHEN success=0 THEN 1 ELSE 0 END) as errors,
                  SUM(total_tokens) as total_tokens,
                  AVG(latency_ms) as avg_latency_ms
                FROM provider_usage
                WHERE model != '' {where_extra}
                GROUP BY provider_id, model
                ORDER BY requests DESC
                LIMIT 30""",
            base_params,
        ).fetchall()

        by_agent = c.execute(
            f"""SELECT
                  COALESCE(NULLIF(agent_id, ''), 'direct/system') as agent_id,
                  COUNT(*) as requests,
                  SUM(CASE WHEN success=0 THEN 1 ELSE 0 END) as errors,
                  SUM(total_tokens) as total_tokens,
                  AVG(latency_ms) as avg_latency_ms
                FROM provider_usage
                WHERE 1=1 {where_extra}
                GROUP BY COALESCE(NULLIF(agent_id, ''), 'direct/system')
                ORDER BY requests DESC""",
            base_params,
        ).fetchall()

        recent_logs = c.execute(
            f"""SELECT id, provider_id, model, agent_id, task_id, prompt_tokens, completion_tokens,
                       cached_tokens, reasoning_tokens, total_tokens, latency_ms, success,
                       http_status, error_type, error_details, usage_available, routing_reason, created
                FROM provider_usage
                WHERE 1=1 {where_extra}
                ORDER BY id DESC
                LIMIT 50""",
            base_params,
        ).fetchall()

    return jsonify({
        "windows": windows,
        "daily_series": [dict(r) for r in daily],
        "by_provider": [dict(r) for r in by_provider],
        "by_model": [dict(r) for r in by_model],
        "by_agent": [dict(r) for r in by_agent],
        "recent_requests": [dict(r) for r in recent_logs],
    })


@provider_api.post("/control-center/refresh-all")
def api_control_center_refresh_all():
    """Run lightweight health + quota checks for configured providers (avoids completion token burn)."""
    data = request.json or {}
    include_disabled = bool(data.get("include_disabled", False))
    providers = list_providers()
    results = []
    for p in providers:
        if not include_disabled and not p.get("enabled", True):
            continue
        if p.get("requires_api_key", True) and not p.get("has_key"):
            results.append({"provider_id": p["id"], "skipped": True, "status": "not_configured"})
            continue
        res = test_provider(p["id"])
        results.append({
            "provider_id": p["id"],
            "success": res.success,
            "status": res.status,
            "latency_ms": res.latency_ms,
            "message": res.message,
            "models_count": res.models_count,
        })
    return jsonify({"ok": True, "checked": len(results), "results": results})


@provider_api.post("/<provider_id>/toggle")
def api_toggle_provider_enabled(provider_id: str):
    if not get_provider(provider_id):
        return jsonify({"error": "Provider not found", "code": "NOT_FOUND"}), 404
    data = request.json or {}
    cur = get_provider(provider_id)
    next_state = bool(data.get("enabled")) if "enabled" in data else (not cur.enabled)
    set_provider_enabled(provider_id, next_state)
    return jsonify({"ok": True, "id": provider_id, "enabled": next_state})


@provider_api.post("/<provider_id>/discover-models")
def api_discover_provider_models(provider_id: str):
    if not get_provider(provider_id):
        return jsonify({"error": "Provider not found", "code": "NOT_FOUND"}), 404
    try:
        models = get_available_models(provider_id)
        return jsonify({"ok": True, "provider_id": provider_id, "count": len(models), "models": models})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@provider_api.post("/<provider_id>/quota-check")
def api_check_provider_quota(provider_id: str):
    if not get_provider(provider_id):
        return jsonify({"error": "Provider not found", "code": "NOT_FOUND"}), 404
    quota = refresh_provider_quota(provider_id)
    return jsonify({"ok": True, "quota": quota})


@provider_api.get("/control-center/alerts")
def api_control_center_alerts():
    init_telemetry_tables()
    include_resolved = request.args.get("resolved", "0") == "1"
    with get_conn() as c:
        where = "" if include_resolved else "WHERE resolved=0"
        rows = c.execute(f"SELECT * FROM api_alerts {where} ORDER BY id DESC LIMIT 100").fetchall()
    return jsonify({
        "alerts": [dict(r) for r in rows],
        "settings": get_alert_settings(mask_token=True),
    })


@provider_api.post("/control-center/alerts/<int:alert_id>/ack")
def api_ack_alert(alert_id: int):
    init_telemetry_tables()
    with get_conn() as c:
        cursor = c.execute("UPDATE api_alerts SET acknowledged=1 WHERE id=?", (alert_id,))
        c.commit()
        if cursor.rowcount == 0:
            return _err("Alert not found", "NOT_FOUND", 404)
    return jsonify({"ok": True, "alert_id": alert_id})


@provider_api.post("/control-center/alerts/<int:alert_id>/resolve")
def api_resolve_alert(alert_id: int):
    init_telemetry_tables()
    with get_conn() as c:
        c.execute("UPDATE api_alerts SET resolved=1, acknowledged=1 WHERE id=?", (alert_id,))
        c.commit()
    return jsonify({"ok": True})


@provider_api.route("/control-center/alert-settings", methods=["GET", "POST"])
def api_control_center_alert_settings():
    if request.method == "GET":
        return jsonify(get_alert_settings(mask_token=True))
    saved = save_alert_settings(request.json or {})
    return jsonify({"ok": True, "settings": saved})


@provider_api.post("/control-center/alerts/test-telegram")
def api_test_telegram_alert():
    settings = get_alert_settings(mask_token=False)
    if not settings.get("telegram_bot_token") or not settings.get("telegram_chat_id"):
        return jsonify({"ok": False, "error": "Telegram bot token and chat ID are required before testing."}), 400
    ok = _send_telegram_notification("Test Notification", "AI-TEAM API Control Center Telegram alert channel verified.")
    if not ok:
        return jsonify({"ok": False, "error": "Telegram API request failed. Verify bot token & chat ID."}), 400
    return jsonify({"ok": True, "message": "Test notification sent to Telegram"})


@provider_api.route("/control-center/routing", methods=["GET", "POST"])
def api_control_center_routing():
    if request.method == "GET":
        return jsonify({"routing": get_routing_config(), "providers": list_providers()})
    saved = save_routing_config(request.json or {})
    return jsonify({"ok": True, "routing": saved})


@provider_api.post("/control-center/routing/simulate")
def api_simulate_routing():
    data = request.json or {}
    decision = select_route(
        preferred_provider=data.get("preferred_provider") or None,
        agent_id=data.get("agent_id") or "",
        task_type=data.get("task_type") or "general",
        min_context_tokens=data.get("min_context_tokens"),
    )
    return jsonify(decision), (200 if decision.get("success") else 404)


# ============================================================================
# Backward-Compatible Blueprint Routes (/api/providers/*)
# ============================================================================

@provider_api.route("/health", methods=["GET"])
def api_health_overview():
    providers = list_providers()
    health_data = [_compute_health_summary(p["id"], p) for p in providers]
    healthy_count = sum(1 for h in health_data if h["status"] == "online")
    degraded_count = sum(1 for h in health_data if h["status"] in ("degraded", "rate_limited"))
    unhealthy_count = sum(1 for h in health_data if h["status"] in ("offline", "auth_error", "quota_exhausted"))
    return jsonify({
        "success": True,
        "summary": {
            "total": len(providers),
            "healthy": healthy_count,
            "degraded": degraded_count,
            "unhealthy": unhealthy_count,
        },
        "providers": health_data,
    })


@provider_api.route("/status", methods=["GET"])
def api_provider_status():
    providers = list_providers()
    result = []
    for p in providers:
        usage = _provider_usage_metrics(p["id"])
        health = _compute_health_summary(p["id"], p)
        quota = get_quota_snapshot(p["id"])
        result.append({
            **p,
            "health": health,
            "analytics": {
                "requests_24h": usage["requests_today"],
                "total_requests": usage["total_requests"],
                "avg_latency_ms": usage["avg_latency_ms"],
                "error_rate": usage["error_rate"],
                "tokens_24h": {
                    "prompt": usage["input_tokens"],
                    "completion": usage["output_tokens"],
                    "total": usage["total_tokens"],
                },
            },
            "quota": quota,
        })
    return jsonify(result)


@provider_api.route("/analytics", methods=["GET"])
def api_analytics():
    providers = list_providers()
    result = []
    for p in providers:
        u = _provider_usage_metrics(p["id"])
        result.append({
            "provider_id": p["id"],
            "provider_name": p["name"],
            "requests": {"total": u["total_requests"], "today": u["requests_today"]},
            "latency": {"avg_ms": u["avg_latency_ms"]},
            "errors": {"total": u["errors"], "rate_percent": u["error_rate"]},
            "tokens": {
                "prompt": u["input_tokens"],
                "completion": u["output_tokens"],
                "cached": u["cached_tokens"],
                "reasoning": u["reasoning_tokens"],
                "total": u["total_tokens"],
            },
        })
    return jsonify(result)


@provider_api.route("/analytics/summary", methods=["GET"])
def api_analytics_summary():
    resp = api_control_center_overview().get_json()
    ov = resp["overview"]
    return jsonify({
        "success": True,
        "summary": {
            "total_providers": ov["total_configured"],
            "total_requests_24h": ov["today_requests"],
            "total_tokens_24h": ov["total_tokens"],
            "total_errors": sum(c["usage"]["errors"] for c in resp["providers"]),
            "overall_error_rate": ov["error_rate"],
            "avg_latency_ms": ov["avg_latency_ms"],
        },
        "providers": [p["id"] for p in resp["providers"]],
    })


@provider_api.route("/test/<provider_id>", methods=["POST"])
def api_test_provider(provider_id: str):
    result = test_provider(provider_id)
    return jsonify({
        "success": result.success,
        "status": result.status,
        "message": result.message,
        "latency_ms": result.latency_ms,
        "model_tested": result.model_tested,
        "error_type": result.error_type,
        "http_status": result.http_status,
        "models_count": result.models_count,
    })


@provider_api.route("/models", methods=["GET"])
def api_models():
    providers = list_providers()
    models_by_provider = {}
    for p in providers:
        try:
            models_by_provider[p["id"]] = get_available_models(p["id"])
        except Exception:
            models_by_provider[p["id"]] = []
    return jsonify({"success": True, "providers": models_by_provider})


@provider_api.route("/alerts", methods=["GET"])
def api_alerts():
    data = api_control_center_alerts().get_json()
    return jsonify({"success": True, "alerts": data["alerts"], "total": len(data["alerts"])})


@provider_api.route("/route", methods=["GET"])
def api_route_model():
    task_type = request.args.get("task_type", "general")
    preferred_provider = request.args.get("provider")
    agent_id = request.args.get("agent_id", "")
    decision = select_route(preferred_provider=preferred_provider, agent_id=agent_id, task_type=task_type)
    if decision.get("success"):
        return jsonify(decision)
    return jsonify(decision), 404


@provider_api.route("/health-history", methods=["GET"])
def api_health_history():
    provider_id = request.args.get("provider_id", "")
    limit = min(int(request.args.get("limit", 50)), 200)
    if not provider_id:
        return jsonify({"error": "provider_id required"}), 400
    with get_conn() as c:
        history = c.execute(
            """SELECT status, message, latency_ms, model_tested, created, error_type, http_status
               FROM provider_tests WHERE provider_id = ? ORDER BY id DESC LIMIT ?""",
            (provider_id, limit),
        ).fetchall()
    return jsonify({"provider_id": provider_id, "history": [dict(h) for h in history]})


@provider_api.route("/record", methods=["POST"])
def api_record_request():
    data = request.json or {}
    provider_id = data.get("provider_id")
    if not provider_id:
        return jsonify({"error": "provider_id required"}), 400
    record_api_usage(
        provider_id=provider_id,
        model=data.get("model", ""),
        latency_ms=data.get("latency_ms"),
        success=bool(data.get("success", True)),
        prompt_tokens=data.get("prompt_tokens"),
        completion_tokens=data.get("completion_tokens"),
        cached_tokens=data.get("cached_tokens"),
        reasoning_tokens=data.get("reasoning_tokens"),
        error_type=data.get("error_type"),
        error_details=data.get("error_details", ""),
        http_status=data.get("http_status"),
        agent_id=data.get("agent_id", ""),
        task_id=data.get("task_id", ""),
    )
    return jsonify({"success": True, "message": "Request recorded"})


# ============================================================================
# Core Provider CRUD & Execution Routes (/api/providers/*)
# ============================================================================

def _err(msg: str, code: str = "ERROR", status: int = 400):
    return jsonify({"error": msg, "code": code}), status


@provider_api.get("")
def api_list_providers_bp():
    return jsonify(list_providers())


@provider_api.get("/")
def api_list_providers_bp_trailing():
    return jsonify(list_providers())


@provider_api.get("/available")
def api_available_providers_bp():
    return jsonify(ProviderRegistry.list_providers())


@provider_api.post("")
def api_save_provider_bp():
    data = request.json or {}
    provider_id = (data.get("id") or "").strip().lower()
    provider_type = (data.get("provider_type") or provider_id).strip().lower()
    name = (data.get("name") or "").strip()
    api_key = (data.get("api_key") or "").strip()
    default_model = (data.get("default_model") or "").strip()
    timeout = int(data.get("timeout", 30000) or 30000)
    extra = data.get("extra") if isinstance(data.get("extra"), dict) else {}
    backup_keys = data.get("backup_keys") if isinstance(data.get("backup_keys"), list) else []
    enabled = bool(data.get("enabled", True))
    priority = int(data.get("priority", 100) or 100)
    daily_token_limit = data.get("daily_token_limit")
    daily_request_limit = data.get("daily_request_limit")

    if not provider_id:
        return _err("Provider ID required", "VALIDATION_ERROR", 400)
    if not name:
        return _err("Provider name required", "VALIDATION_ERROR", 400)

    provider_class = ProviderRegistry.get(provider_type) or ProviderRegistry.get(provider_id)
    if not provider_class:
        return _err(f"Unknown provider type: {provider_type or provider_id}", "VALIDATION_ERROR", 400)

    requires_key = bool(getattr(provider_class, "REQUIRES_API_KEY", True))
    if requires_key and not api_key:
        return _err("API key required", "VALIDATION_ERROR", 400)

    config = ProviderConfig(
        provider_id=provider_id,
        provider_type=provider_class.PROVIDER_ID,
        name=name,
        api_key=api_key,
        default_model=default_model,
        timeout=timeout,
        extra=extra,
        enabled=enabled,
        priority=priority,
        backup_keys=[str(k).strip() for k in backup_keys if str(k).strip()],
        daily_token_limit=int(daily_token_limit) if daily_token_limit not in (None, "") else None,
        daily_request_limit=int(daily_request_limit) if daily_request_limit not in (None, "") else None,
    )
    valid, msg = provider_class(config).validate_config()
    if not valid:
        return _err(msg, "VALIDATION_ERROR", 400)

    save_provider(config)
    return jsonify(ok=True, id=provider_id, provider_type=config.provider_type)


@provider_api.get("/<provider_id>")
def api_get_provider_bp(provider_id: str):
    provider = get_provider_for_frontend(provider_id)
    if not provider:
        return _err("Provider not found", "NOT_FOUND", 404)
    return jsonify(provider)


@provider_api.delete("/<provider_id>")
def api_delete_provider_bp(provider_id: str):
    if not get_provider(provider_id):
        return _err("Provider not found", "NOT_FOUND", 404)
    delete_provider(provider_id)
    return jsonify(ok=True)


@provider_api.route("/<provider_id>", methods=["PUT", "PATCH"])
def api_update_provider_bp(provider_id: str):
    existing = get_provider(provider_id)
    if not existing:
        return _err("Provider not found", "NOT_FOUND", 404)
    data = request.json or {}
    name = (data.get("name") if "name" in data else existing.name).strip()
    raw_key = (data.get("api_key") or "").strip() if "api_key" in data else ""
    api_key = raw_key if (raw_key and "•" not in raw_key) else existing.api_key
    default_model = (data.get("default_model") if "default_model" in data else existing.default_model).strip()
    timeout = int(data.get("timeout", existing.timeout) or existing.timeout)
    extra = data.get("extra", existing.extra or {})
    provider_type = (data.get("provider_type") or existing.provider_type or provider_id).strip()
    enabled = bool(data.get("enabled", existing.enabled))
    priority = int(data.get("priority", existing.priority) or 100)
    backup_keys = data.get("backup_keys", existing.backup_keys) if "backup_keys" in data else existing.backup_keys
    daily_token_limit = data.get("daily_token_limit", existing.daily_token_limit)
    daily_request_limit = data.get("daily_request_limit", existing.daily_request_limit)

    if not name:
        return _err("Provider name required", "VALIDATION_ERROR", 400)

    provider_class = ProviderRegistry.get(provider_type) or ProviderRegistry.get(provider_id)
    if not provider_class:
        return _err(f"Unknown provider type: {provider_type}", "VALIDATION_ERROR", 400)
    requires_key = bool(getattr(provider_class, "REQUIRES_API_KEY", True))
    # For PUT: if api_key was explicitly sent and is empty/placeholder, require a valid key
    if request.method == "PUT" and requires_key and "api_key" in data:
        # api_key was explicitly sent - validate it's not empty or placeholder
        if not raw_key:
            return _err("API key required for PUT", "VALIDATION_ERROR", 400)

    config = ProviderConfig(
        provider_id=provider_id,
        provider_type=provider_class.PROVIDER_ID,
        name=name,
        api_key=api_key,
        default_model=default_model,
        timeout=timeout,
        extra=extra if isinstance(extra, dict) else (existing.extra or {}),
        enabled=enabled,
        priority=priority,
        backup_keys=[str(k).strip() for k in (backup_keys or []) if str(k).strip()],
        daily_token_limit=int(daily_token_limit) if daily_token_limit not in (None, "") else None,
        daily_request_limit=int(daily_request_limit) if daily_request_limit not in (None, "") else None,
    )
    valid, msg = provider_class(config).validate_config()
    if not valid:
        return _err(msg, "VALIDATION_ERROR", 400)

    save_provider(config)
    return jsonify(ok=True, id=provider_id)


@provider_api.post("/<provider_id>/test")
def api_test_provider_post_bp(provider_id: str):
    import providers as _p
    if not _p.get_provider(provider_id):
        return _err("Provider not found", "NOT_FOUND", 404)
    result = _p.test_provider(provider_id)
    return jsonify({
        "success": result.success,
        "status": result.status,
        "message": result.message,
        "latency_ms": result.latency_ms,
        "model_tested": result.model_tested,
        "error_type": result.error_type,
        "http_status": result.http_status,
        "models_count": result.models_count,
    })


@provider_api.get("/<provider_id>/models")
def api_provider_models_bp(provider_id: str):
    import providers as _p
    if not _p.get_provider(provider_id):
        return _err("Provider not found", "NOT_FOUND", 404)
    try:
        return jsonify(_p.get_available_models(provider_id))
    except Exception as e:
        err = str(e)
        if any(tok in err for tok in ("Invalid API key", "400", "401", "403")):
            return _err("Invalid API key. Please update your provider configuration.", "UNAUTHORIZED", 401)
        return _err(f"Failed to fetch models: {err}", "INTERNAL_ERROR", 500)


@provider_api.post("/<provider_id>/complete")
def api_provider_complete_bp(provider_id: str):
    import providers as _p
    if not _p.get_provider(provider_id):
        return _err("Provider not found", "NOT_FOUND", 404)
    data = request.json or {}
    prompt = (data.get("prompt") or "").strip()
    if not prompt:
        return _err("Prompt required", "VALIDATION_ERROR", 400)
    req_obj = CompletionRequest(
        prompt=prompt,
        model=(data.get("model") or "").strip(),
        temperature=data.get("temperature", 0.7),
        max_tokens=data.get("max_tokens", 4096),
        system_prompt=(data.get("system_prompt") or "").strip() or None,
        agent_id=(data.get("agent_id") or "").strip(),
        task_id=str(data.get("task_id") or "").strip(),
    )
    res = _p.complete_with_provider(provider_id, req_obj)
    return jsonify({
        "success": res.success,
        "content": res.content,
        "model": res.model,
        "latency_ms": res.latency_ms,
        "usage": res.usage,
        "cached_tokens": res.cached_tokens,
        "reasoning_tokens": res.reasoning_tokens,
        "http_status": res.http_status,
        "error": res.error,
        "error_type": res.error_type,
    })


def init_provider_usage_tables():
    init_telemetry_tables()
