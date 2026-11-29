"""
API Control Center & Unified Provider Integration Tests (Isolated Temp SQLite DB via conftest).
"""
import sqlite3
from providers.base import TestResult as ProviderTestResult
from providers.manager import save_test_result


def test_encrypted_key_storage_and_masking(client, app_db):
    secret_val = "gsk_testSecretKeyValue1234567890abcd"
    res = client.post(
        "/api/providers",
        json={
            "id": "groq",
            "provider_type": "groq",
            "name": "Groq",
            "api_key": secret_val,
            "backup_keys": ["gsk_backupKey9876543210zyxw"],
            "default_model": "openai/gpt-oss-120b",
        },
    )
    assert res.status_code == 200
    assert res.get_json()["ok"] is True

    con = sqlite3.connect(app_db)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT api_key, backup_keys FROM providers WHERE id='groq'").fetchone()
    con.close()
    assert row is not None
    assert row["api_key"].startswith("enc:v1:")
    assert secret_val not in row["api_key"]
    assert "gsk_backup" not in row["backup_keys"]

    get_res = client.get("/api/providers/groq")
    assert get_res.status_code == 200
    body = get_res.get_json()
    assert body["has_key"] is True
    assert secret_val not in str(body)
    assert body["backup_keys_count"] == 1
    assert "•" in body["api_key_masked"]


def test_usage_missing_metadata_not_zero_and_analytics(client):
    client.post(
        "/api/providers",
        json={"id": "tavily", "provider_type": "tavily", "name": "Tavily", "api_key": "tvly-realtest1234567890"},
    )
    rec1 = client.post(
        "/api/providers/record",
        json={"provider_id": "tavily", "model": "tavily-search-basic", "latency_ms": 210, "success": True, "agent_id": "scout"},
    )
    assert rec1.status_code == 200

    rec2 = client.post(
        "/api/providers/record",
        json={
            "provider_id": "tavily",
            "model": "tavily-search-basic",
            "latency_ms": 180,
            "success": True,
            "prompt_tokens": 120,
            "completion_tokens": 45,
            "cached_tokens": 20,
            "agent_id": "scout",
            "task_id": "42",
        },
    )
    assert rec2.status_code == 200

    ov = client.get("/api/providers/control-center/overview").get_json()
    assert ov["overview"]["total_requests"] == 2
    assert ov["overview"]["input_tokens"] == 120
    assert ov["overview"]["output_tokens"] == 45
    assert ov["overview"]["cached_tokens"] == 20
    assert ov["overview"]["estimated_cost"] is None
    assert "unavailable" in ov["overview"]["cost_note"].lower()

    analytics = client.get("/api/providers/control-center/analytics?days=30").get_json()
    assert analytics["recent_requests"][1]["usage_available"] == 0
    assert analytics["recent_requests"][1]["prompt_tokens"] is None
    assert analytics["recent_requests"][0]["usage_available"] == 1


def test_toggle_alerts_and_routing_guard(client):
    client.post("/api/providers", json={"id": "groq", "provider_type": "groq", "name": "Groq", "api_key": "gsk_test1234567890abcd"})
    client.post("/api/providers", json={"id": "openai", "provider_type": "openai", "name": "OpenAI", "api_key": "sk-test1234567890abcdefghij"})

    save_test_result("groq", ProviderTestResult(success=True, status="connected", message="OK", latency_ms=110, http_status=200))

    r_cfg = client.post(
        "/api/providers/control-center/routing",
        json={"strategy": "health_latency", "allow_paid_fallback": False, "approved_providers": ["groq"], "fallback_chain": ["groq"]},
    )
    assert r_cfg.status_code == 200

    sim = client.post("/api/providers/control-center/routing/simulate", json={"agent_id": "forge"}).get_json()
    assert sim["success"] is True
    assert sim["provider_id"] == "groq"

    tog = client.post("/api/providers/groq/toggle", json={"enabled": False})
    assert tog.status_code == 200 and tog.get_json()["enabled"] is False

    sim2 = client.post("/api/providers/control-center/routing/simulate", json={"agent_id": "forge"})
    assert sim2.status_code == 404
    assert sim2.get_json()["success"] is False

    for _ in range(3):
        client.post(
            "/api/providers/record",
            json={"provider_id": "groq", "success": False, "error_type": "server", "error_details": "HTTP 502", "http_status": 502},
        )
    alerts = client.get("/api/providers/control-center/alerts").get_json()["alerts"]
    assert any(a["provider_id"] == "groq" for a in alerts)


def test_control_center_pages_render_http_200(client):
    client.post("/api/providers", json={"id": "groq", "provider_type": "groq", "name": "Groq", "api_key": "gsk_test1234567890abcd"})
    for path in ("/api-center", "/api-center?tab=analytics", "/api-center/provider/groq", "/settings"):
        r = client.get(path)
        assert r.status_code == 200
