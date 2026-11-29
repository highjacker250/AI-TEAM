"""
Telemetry, Quota Tracking, Alerting & Smart Routing Engine for AI-TEAM Providers.
All metrics strictly distinguish OFFICIAL DATA, RESPONSE METADATA, AI-TEAM ESTIMATE,
and UNAVAILABLE without fabricating values.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests

from .crypto import encrypt_secret, decrypt_secret, mask_secret

ROOT = Path(__file__).parent.parent
DEFAULT_DB = ROOT / "database.sqlite"


def get_db_path() -> Path:
    try:
        from . import manager as pm
        if getattr(pm, "DB", None) is not None and pm.DB != (ROOT / "database.sqlite"):
            return Path(pm.DB)
    except Exception:
        pass
    env_path = os.environ.get("DATABASE_PATH")
    return Path(env_path) if env_path else DEFAULT_DB


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(get_db_path(), timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn


def now_str() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


def iso_today_prefix() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def _ensure_column(conn: sqlite3.Connection, table: str, col: str, definition: str) -> None:
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if col not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {definition}")


def init_telemetry_tables() -> None:
    """Create or safely migrate telemetry, quota, alerts, and routing tables."""
    with get_conn() as c:
        existing_tables = {
            r["name"] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        required = {"provider_usage", "provider_quota", "api_alerts", "api_alert_settings", "api_routing_config"}
        if required.issubset(existing_tables):
            usage_cols = {r["name"] for r in c.execute("PRAGMA table_info(provider_usage)").fetchall()}
            quota_cols = {r["name"] for r in c.execute("PRAGMA table_info(provider_quota)").fetchall()}
            if "routing_reason" in usage_cols and "quota_source" in quota_cols:
                return

        c.execute("""CREATE TABLE IF NOT EXISTS provider_usage(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider_id TEXT NOT NULL,
            model TEXT DEFAULT '',
            latency_ms INTEGER,
            success INTEGER,
            prompt_tokens INTEGER,
            completion_tokens INTEGER,
            error_type TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        # Safe additive migrations preserving existing rows
        _ensure_column(c, "provider_usage", "agent_id", "TEXT DEFAULT ''")
        _ensure_column(c, "provider_usage", "task_id", "TEXT DEFAULT ''")
        _ensure_column(c, "provider_usage", "total_tokens", "INTEGER")
        _ensure_column(c, "provider_usage", "cached_tokens", "INTEGER")
        _ensure_column(c, "provider_usage", "reasoning_tokens", "INTEGER")
        _ensure_column(c, "provider_usage", "http_status", "INTEGER")
        _ensure_column(c, "provider_usage", "error_details", "TEXT DEFAULT ''")
        _ensure_column(c, "provider_usage", "estimated_cost", "REAL")
        _ensure_column(c, "provider_usage", "cost_source", "TEXT DEFAULT 'unavailable'")
        _ensure_column(c, "provider_usage", "usage_available", "INTEGER DEFAULT 0")
        _ensure_column(c, "provider_usage", "routing_reason", "TEXT DEFAULT ''")
        _ensure_column(c, "provider_usage", "key_slot", "INTEGER DEFAULT 0")

        c.execute("""CREATE TABLE IF NOT EXISTS provider_quota(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider_id TEXT NOT NULL UNIQUE,
            daily_limit INTEGER,
            daily_used INTEGER DEFAULT 0,
            monthly_limit INTEGER,
            monthly_used INTEGER DEFAULT 0,
            daily_reset_at TEXT,
            monthly_reset_at TEXT,
            updated TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        _ensure_column(c, "provider_quota", "rpm_limit", "INTEGER")
        _ensure_column(c, "provider_quota", "rpm_remaining", "INTEGER")
        _ensure_column(c, "provider_quota", "rpd_limit", "INTEGER")
        _ensure_column(c, "provider_quota", "rpd_remaining", "INTEGER")
        _ensure_column(c, "provider_quota", "tpm_limit", "INTEGER")
        _ensure_column(c, "provider_quota", "tpm_remaining", "INTEGER")
        _ensure_column(c, "provider_quota", "tpd_limit", "INTEGER")
        _ensure_column(c, "provider_quota", "tpd_remaining", "INTEGER")
        _ensure_column(c, "provider_quota", "rate_limit_remaining", "INTEGER")
        _ensure_column(c, "provider_quota", "reset_at", "TEXT")
        _ensure_column(c, "provider_quota", "retry_after_sec", "INTEGER")
        _ensure_column(c, "provider_quota", "quota_source", "TEXT DEFAULT 'UNAVAILABLE'")
        _ensure_column(c, "provider_quota", "raw_metadata", "TEXT DEFAULT '{}'")

        c.execute("""CREATE TABLE IF NOT EXISTS api_alerts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            alert_type TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'medium',
            provider_id TEXT DEFAULT '',
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            details TEXT DEFAULT '',
            acknowledged INTEGER DEFAULT 0,
            resolved INTEGER DEFAULT 0,
            notified_telegram INTEGER DEFAULT 0,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        c.execute("""CREATE TABLE IF NOT EXISTS api_alert_settings(
            id INTEGER PRIMARY KEY CHECK (id = 1),
            offline_enabled INTEGER DEFAULT 1,
            invalid_key_enabled INTEGER DEFAULT 1,
            rate_limit_enabled INTEGER DEFAULT 1,
            quota_pct_threshold INTEGER DEFAULT 85,
            consecutive_failure_threshold INTEGER DEFAULT 3,
            daily_request_threshold INTEGER DEFAULT 500,
            daily_token_threshold INTEGER DEFAULT 500000,
            spike_multiplier REAL DEFAULT 3.0,
            telegram_enabled INTEGER DEFAULT 0,
            telegram_bot_token_enc TEXT DEFAULT '',
            telegram_chat_id TEXT DEFAULT '',
            updated TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        c.execute("INSERT OR IGNORE INTO api_alert_settings(id) VALUES(1)")

        c.execute("""CREATE TABLE IF NOT EXISTS api_routing_config(
            id INTEGER PRIMARY KEY CHECK (id = 1),
            strategy TEXT DEFAULT 'health_latency',
            allow_paid_fallback INTEGER DEFAULT 0,
            approved_providers_json TEXT DEFAULT '[]',
            fallback_chain_json TEXT DEFAULT '[]',
            updated TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        c.execute("INSERT OR IGNORE INTO api_routing_config(id) VALUES(1)")

        c.execute("CREATE INDEX IF NOT EXISTS idx_provider_usage_provider ON provider_usage(provider_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_provider_usage_created ON provider_usage(created)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_provider_usage_agent ON provider_usage(agent_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_api_alerts_provider ON api_alerts(provider_id)")
        c.commit()


def update_quota_snapshot(provider_id: str, rate_limit_info: Optional[Dict[str, Any]] = None, official_quota: Optional[Dict[str, Any]] = None) -> None:
    """Persist official quota or response-header rate-limit metadata without inventing missing numbers."""
    init_telemetry_tables()
    rl = rate_limit_info or {}
    oq = official_quota or {}
    if not rl and not oq:
        return

    source = oq.get("quota_source") or rl.get("quota_source") or "UNAVAILABLE"
    raw_blob = json.dumps({"rate_limit": rl, "official": oq}, default=str)

    with get_conn() as c:
        existing = c.execute("SELECT * FROM provider_quota WHERE provider_id=?", (provider_id,)).fetchone()
        ex = dict(existing) if existing else {}

        daily_limit = oq.get("usage_daily_limit") or oq.get("daily_limit") or ex.get("daily_limit")
        monthly_limit = oq.get("limit") or oq.get("monthly_limit") or ex.get("monthly_limit")
        monthly_used = oq.get("usage_monthly") if oq.get("usage_monthly") is not None else (oq.get("monthly_used") if oq.get("monthly_used") is not None else (oq.get("usage") if oq.get("usage") is not None else ex.get("monthly_used")))
        daily_used = oq.get("usage_daily") if oq.get("usage_daily") is not None else (oq.get("daily_used") if oq.get("daily_used") is not None else ex.get("daily_used"))

        rpm_limit = rl.get("rpm_limit") if rl.get("rpm_limit") is not None else (oq.get("rpm_limit") if oq.get("rpm_limit") is not None else ex.get("rpm_limit"))
        rpm_remaining = rl.get("rpm_remaining") if rl.get("rpm_remaining") is not None else ex.get("rpm_remaining")
        rpd_limit = rl.get("rpd_limit") if rl.get("rpd_limit") is not None else ex.get("rpd_limit")
        rpd_remaining = rl.get("rpd_remaining") if rl.get("rpd_remaining") is not None else ex.get("rpd_remaining")
        tpm_limit = rl.get("tpm_limit") if rl.get("tpm_limit") is not None else ex.get("tpm_limit")
        tpm_remaining = rl.get("tpm_remaining") if rl.get("tpm_remaining") is not None else ex.get("tpm_remaining")
        tpd_limit = rl.get("tpd_limit") if rl.get("tpd_limit") is not None else ex.get("tpd_limit")
        tpd_remaining = rl.get("tpd_remaining") if rl.get("tpd_remaining") is not None else ex.get("tpd_remaining")
        rate_limit_remaining = oq.get("limit_remaining") if oq.get("limit_remaining") is not None else (oq.get("rate_limit_remaining") if oq.get("rate_limit_remaining") is not None else (rpm_remaining if rpm_remaining is not None else ex.get("rate_limit_remaining")))
        reset_at = rl.get("reset_at") or ex.get("reset_at")
        retry_after = rl.get("retry_after_sec")

        c.execute(
            """INSERT INTO provider_quota
               (provider_id, daily_limit, daily_used, monthly_limit, monthly_used,
                rpm_limit, rpm_remaining, rpd_limit, rpd_remaining,
                tpm_limit, tpm_remaining, tpd_limit, tpd_remaining,
                rate_limit_remaining, reset_at, retry_after_sec, quota_source, raw_metadata, updated)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(provider_id) DO UPDATE SET
                 daily_limit=excluded.daily_limit,
                 daily_used=excluded.daily_used,
                 monthly_limit=excluded.monthly_limit,
                 monthly_used=excluded.monthly_used,
                 rpm_limit=excluded.rpm_limit,
                 rpm_remaining=excluded.rpm_remaining,
                 rpd_limit=excluded.rpd_limit,
                 rpd_remaining=excluded.rpd_remaining,
                 tpm_limit=excluded.tpm_limit,
                 tpm_remaining=excluded.tpm_remaining,
                 tpd_limit=excluded.tpd_limit,
                 tpd_remaining=excluded.tpd_remaining,
                 rate_limit_remaining=excluded.rate_limit_remaining,
                 reset_at=excluded.reset_at,
                 retry_after_sec=excluded.retry_after_sec,
                 quota_source=excluded.quota_source,
                 raw_metadata=excluded.raw_metadata,
                 updated=excluded.updated""",
            (
                provider_id, daily_limit, daily_used, monthly_limit, monthly_used,
                rpm_limit, rpm_remaining, rpd_limit, rpd_remaining,
                tpm_limit, tpm_remaining, tpd_limit, tpd_remaining,
                rate_limit_remaining, reset_at, retry_after, source, raw_blob, now_str(),
            ),
        )
        c.commit()


def get_quota_snapshot(provider_id: str) -> Dict[str, Any]:
    """Return quota record cleanly labeled with source; marks missing metrics unavailable."""
    init_telemetry_tables()
    with get_conn() as c:
        row = c.execute("SELECT * FROM provider_quota WHERE provider_id=?", (provider_id,)).fetchone()
    if not row:
        return {
            "provider_id": provider_id,
            "quota_source": "UNAVAILABLE",
            "message": "Quota information unavailable through API",
            "rpm_limit": None,
            "rpm_remaining": None,
            "rpd_limit": None,
            "rpd_remaining": None,
            "tpm_limit": None,
            "tpm_remaining": None,
            "tpd_limit": None,
            "tpd_remaining": None,
            "daily_limit": None,
            "daily_used": None,
            "monthly_limit": None,
            "monthly_used": None,
            "rate_limit_remaining": None,
            "reset_at": None,
            "retry_after_sec": None,
        }
    d = dict(row)
    try:
        d["raw_metadata"] = json.loads(d.get("raw_metadata") or "{}")
    except Exception:
        d["raw_metadata"] = {}
    return d


def record_api_usage(
    provider_id: str,
    model: str = "",
    latency_ms: Optional[int] = None,
    success: bool = True,
    prompt_tokens: Optional[int] = None,
    completion_tokens: Optional[int] = None,
    total_tokens: Optional[int] = None,
    cached_tokens: Optional[int] = None,
    reasoning_tokens: Optional[int] = None,
    error_type: Optional[str] = None,
    error_details: str = "",
    http_status: Optional[int] = None,
    agent_id: str = "",
    task_id: str = "",
    estimated_cost: Optional[float] = None,
    cost_source: str = "unavailable",
    usage_available: Optional[bool] = None,
    routing_reason: str = "",
    key_slot: int = 0,
) -> int:
    """Record a single request into provider_usage without turning missing usage into 0."""
    init_telemetry_tables()
    if usage_available is None:
        usage_available = any(v is not None for v in (prompt_tokens, completion_tokens, total_tokens))
    if usage_available and total_tokens is None and (prompt_tokens is not None or completion_tokens is not None):
        total_tokens = int(prompt_tokens or 0) + int(completion_tokens or 0)

    ts = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
    with get_conn() as c:
        cur = c.execute(
            """INSERT INTO provider_usage
               (provider_id, model, latency_ms, success, prompt_tokens, completion_tokens,
                total_tokens, cached_tokens, reasoning_tokens, error_type, error_details,
                http_status, agent_id, task_id, estimated_cost, cost_source,
                usage_available, routing_reason, key_slot, created)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                provider_id, model or "", latency_ms, 1 if success else 0,
                prompt_tokens, completion_tokens, total_tokens, cached_tokens, reasoning_tokens,
                error_type, (error_details or "")[:500], http_status,
                agent_id or "", str(task_id or ""), estimated_cost, cost_source,
                1 if usage_available else 0, routing_reason or "", key_slot, ts,
            ),
        )
        c.commit()
        row_id = cur.lastrowid

    evaluate_alerts_for_provider(provider_id, success=success, error_type=error_type, error_details=error_details)
    return int(row_id or 0)


def get_alert_settings(mask_token: bool = True) -> Dict[str, Any]:
    init_telemetry_tables()
    with get_conn() as c:
        row = c.execute("SELECT * FROM api_alert_settings WHERE id=1").fetchone()
    d = dict(row) if row else {}
    enc = d.pop("telegram_bot_token_enc", "") or ""
    d["telegram_configured"] = bool(enc and d.get("telegram_chat_id"))
    d["telegram_has_token"] = bool(enc)
    if mask_token:
        d["telegram_bot_token_masked"] = mask_secret(enc) if enc else ""
    else:
        d["telegram_bot_token"] = decrypt_secret(enc) if enc else ""
    return d


def save_alert_settings(payload: Dict[str, Any]) -> Dict[str, Any]:
    init_telemetry_tables()
    with get_conn() as c:
        existing = dict(c.execute("SELECT * FROM api_alert_settings WHERE id=1").fetchone())
        token_enc = existing.get("telegram_bot_token_enc") or ""
        new_tok = (payload.get("telegram_bot_token") or "").strip()
        if new_tok and "•" not in new_tok:
            token_enc = encrypt_secret(new_tok)

        c.execute(
            """UPDATE api_alert_settings SET
               offline_enabled=?, invalid_key_enabled=?, rate_limit_enabled=?,
               quota_pct_threshold=?, consecutive_failure_threshold=?,
               daily_request_threshold=?, daily_token_threshold=?,
               spike_multiplier=?, telegram_enabled=?, telegram_bot_token_enc=?,
               telegram_chat_id=?, updated=?
               WHERE id=1""",
            (
                1 if payload.get("offline_enabled", existing.get("offline_enabled", 1)) else 0,
                1 if payload.get("invalid_key_enabled", existing.get("invalid_key_enabled", 1)) else 0,
                1 if payload.get("rate_limit_enabled", existing.get("rate_limit_enabled", 1)) else 0,
                int(payload.get("quota_pct_threshold", existing.get("quota_pct_threshold", 85))),
                int(payload.get("consecutive_failure_threshold", existing.get("consecutive_failure_threshold", 3))),
                int(payload.get("daily_request_threshold", existing.get("daily_request_threshold", 500))),
                int(payload.get("daily_token_threshold", existing.get("daily_token_threshold", 500000))),
                float(payload.get("spike_multiplier", existing.get("spike_multiplier", 3.0))),
                1 if payload.get("telegram_enabled", existing.get("telegram_enabled", 0)) else 0,
                token_enc,
                str(payload.get("telegram_chat_id", existing.get("telegram_chat_id", "")) or "").strip(),
                now_str(),
            ),
        )
        c.commit()
    return get_alert_settings(mask_token=True)


def _send_telegram_notification(title: str, message: str) -> bool:
    settings = get_alert_settings(mask_token=False)
    if not settings.get("telegram_enabled"):
        return False
    token = settings.get("telegram_bot_token") or ""
    chat_id = settings.get("telegram_chat_id") or ""
    if not token or not chat_id:
        return False
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": f"[AI-TEAM API Alert] {title}\n{message}"},
            timeout=5.0,
        )
        return resp.status_code == 200
    except Exception:
        return False


def create_alert(alert_type: str, severity: str, provider_id: str, title: str, message: str, details: str = "") -> int:
    init_telemetry_tables()
    ts = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
    with get_conn() as c:
        # Deduplicate recent unresolved alert of identical type/provider in last 10 mins
        cutoff = (datetime.now().astimezone() - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
        dup = c.execute(
            """SELECT id FROM api_alerts
               WHERE alert_type=? AND provider_id=? AND resolved=0 AND created>=?
               LIMIT 1""",
            (alert_type, provider_id, cutoff),
        ).fetchone()
        if dup:
            return int(dup["id"])

        notified = 1 if _send_telegram_notification(title, message) else 0
        cur = c.execute(
            """INSERT INTO api_alerts
               (alert_type, severity, provider_id, title, message, details, notified_telegram, created)
               VALUES(?,?,?,?,?,?,?,?)""",
            (alert_type, severity, provider_id, title, message, details[:500], notified, ts),
        )
        c.commit()
        return int(cur.lastrowid or 0)


def resolve_provider_alerts(provider_id: str) -> int:
    init_telemetry_tables()
    with get_conn() as c:
        open_alerts = c.execute(
            "SELECT COUNT(*) as cnt FROM api_alerts WHERE provider_id=? AND resolved=0 AND alert_type != 'provider_recovered'",
            (provider_id,),
        ).fetchone()["cnt"]
        if open_alerts:
            c.execute("UPDATE api_alerts SET resolved=1 WHERE provider_id=? AND resolved=0", (provider_id,))
            c.commit()
            create_alert(
                "provider_recovered",
                "info",
                provider_id,
                f"Provider {provider_id} recovered",
                f"Health check succeeded for {provider_id}; open alerts resolved.",
            )
        return int(open_alerts)


def evaluate_alerts_for_provider(
    provider_id: str,
    success: bool,
    error_type: Optional[str] = None,
    error_details: str = "",
) -> None:
    """Evaluate configured alert rules against latest request outcome and daily totals."""
    settings = get_alert_settings(mask_token=True)
    if success:
        resolve_provider_alerts(provider_id)
    else:
        if error_type == "invalid_key" and settings.get("invalid_key_enabled"):
            create_alert("invalid_key", "high", provider_id, f"Invalid API key: {provider_id}", error_details or "Authentication failed", error_details)
        elif error_type == "rate_limit" and settings.get("rate_limit_enabled"):
            create_alert("rate_limit", "medium", provider_id, f"Rate limit reached: {provider_id}", error_details or "HTTP 429 rate limit", error_details)
        elif error_type == "quota_exhausted":
            create_alert("quota_exhausted", "high", provider_id, f"Quota exhausted: {provider_id}", error_details or "Quota or credits exhausted", error_details)

        # Check repeated failure threshold
        thresh = max(1, int(settings.get("consecutive_failure_threshold") or 3))
        with get_conn() as c:
            rows = c.execute(
                "SELECT success FROM provider_usage WHERE provider_id=? ORDER BY id DESC LIMIT ?",
                (provider_id, thresh),
            ).fetchall()
        if len(rows) >= thresh and all(r["success"] == 0 for r in rows) and settings.get("offline_enabled"):
            create_alert(
                "repeated_failures",
                "high",
                provider_id,
                f"Repeated failures on {provider_id}",
                f"{thresh} consecutive failed requests detected (latest: {error_type or 'error'}).",
                error_details,
            )

    # Check daily request/token thresholds
    today = iso_today_prefix()
    with get_conn() as c:
        row = c.execute(
            """SELECT COUNT(*) as reqs, COALESCE(SUM(total_tokens), 0) as toks
               FROM provider_usage WHERE provider_id=? AND created LIKE ?""",
            (provider_id, f"{today}%"),
        ).fetchone()
    reqs_today = int(row["reqs"] or 0)
    toks_today = int(row["toks"] or 0)
    req_thresh = int(settings.get("daily_request_threshold") or 500)
    tok_thresh = int(settings.get("daily_token_threshold") or 500000)
    if req_thresh > 0 and reqs_today >= req_thresh:
        create_alert("daily_request_threshold", "medium", provider_id, f"Daily request threshold reached: {provider_id}", f"{reqs_today} requests today (threshold: {req_thresh}).")
    if tok_thresh > 0 and toks_today >= tok_thresh:
        create_alert("daily_token_threshold", "medium", provider_id, f"Daily token threshold reached: {provider_id}", f"{toks_today} tokens today (threshold: {tok_thresh}).")


def get_routing_config() -> Dict[str, Any]:
    init_telemetry_tables()
    with get_conn() as c:
        row = c.execute("SELECT * FROM api_routing_config WHERE id=1").fetchone()
    if not row:
        return {"strategy": "health_latency", "allow_paid_fallback": False, "approved_providers": [], "fallback_chain": []}
    d = dict(row)
    try:
        approved = json.loads(d.get("approved_providers_json") or "[]")
    except Exception:
        approved = []
    try:
        chain = json.loads(d.get("fallback_chain_json") or "[]")
    except Exception:
        chain = []
    return {
        "strategy": d.get("strategy") or "health_latency",
        "allow_paid_fallback": bool(d.get("allow_paid_fallback")),
        "approved_providers": approved if isinstance(approved, list) else [],
        "fallback_chain": chain if isinstance(chain, list) else [],
        "updated": d.get("updated"),
    }


def save_routing_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    init_telemetry_tables()
    cur = get_routing_config()
    strategy = str(payload.get("strategy") or cur["strategy"])
    if strategy not in ("health_latency", "quota_aware", "preferred_first", "priority"):
        strategy = "health_latency"
    allow_paid = 1 if payload.get("allow_paid_fallback", cur["allow_paid_fallback"]) else 0
    approved = payload.get("approved_providers", cur["approved_providers"])
    chain = payload.get("fallback_chain", cur["fallback_chain"])
    with get_conn() as c:
        c.execute(
            """UPDATE api_routing_config
               SET strategy=?, allow_paid_fallback=?, approved_providers_json=?, fallback_chain_json=?, updated=?
               WHERE id=1""",
            (strategy, allow_paid, json.dumps(approved or []), json.dumps(chain or []), now_str()),
        )
        c.commit()
    return get_routing_config()
