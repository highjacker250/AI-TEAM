"""
Provider Manager
Handles provider configuration storage, retrieval, and management.
"""
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any

from .base import (
    ProviderConfig,
    ProviderRegistry,
    BaseProvider,
    TestResult,
    CompletionRequest,
    CompletionResponse,
    get_provider_status,
)

ROOT = Path(__file__).parent.parent
DB = ROOT / "database.sqlite"


def db():
    """Get database connection"""
    conn = sqlite3.connect(DB, timeout=20.0)
    conn.row_factory = sqlite3.Row
    # Enable WAL mode for better concurrency
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn


def now():
    """Get current timestamp"""
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


def init_provider_tables():
    """Initialize provider tables in database"""
    with db() as c:
        # Provider configurations table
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

        # Provider test results / status history
        c.execute("""CREATE TABLE IF NOT EXISTS provider_tests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider_id TEXT NOT NULL,
            status TEXT NOT NULL,
            message TEXT,
            latency_ms INTEGER,
            model_tested TEXT,
            error_type TEXT,
            created TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

        # Agent to provider assignments
        c.execute("""CREATE TABLE IF NOT EXISTS agent_provider(
            agent_id TEXT PRIMARY KEY,
            provider_id TEXT NOT NULL,
            model TEXT DEFAULT '',
            created TEXT DEFAULT CURRENT_TIMESTAMP,
            updated TEXT DEFAULT CURRENT_TIMESTAMP
        )""")


def save_provider(config: ProviderConfig) -> bool:
    """Save or update provider configuration"""
    # Determine provider type from registry (config.provider_id should match PROVIDER_ID)
    provider_class = ProviderRegistry.get(config.provider_id)
    provider_type = provider_class.PROVIDER_ID if provider_class else config.provider_id

    with db() as c:
        # Mask the API key for storage - in production you'd encrypt this
        # For now we store as-is but never return it to frontend
        c.execute("""INSERT OR REPLACE INTO providers
            (id, name, provider_type, api_key, default_model, timeout, extra, updated)
            VALUES(?,?,?,?,?,?,?,?)""",
            (
                config.provider_id,
                config.name,
                provider_type,
                config.api_key,
                config.default_model or "",
                config.timeout,
                json.dumps(config.extra or {}),
                now(),
            )
        )
    return True


def get_provider(provider_id: str) -> Optional[ProviderConfig]:
    """Get provider configuration by ID (with masked API key)"""
    with db() as c:
        row = c.execute(
            "SELECT * FROM providers WHERE id=?", (provider_id,)
        ).fetchone()

        if not row:
            return None

        return ProviderConfig(
            provider_id=row["id"],
            name=row["name"],
            api_key=row["api_key"],  # Real key - never sent to frontend
            default_model=row["default_model"],
            timeout=row["timeout"],
            extra=json.loads(row["extra"]) if row["extra"] else {},
        )


def get_provider_for_frontend(provider_id: str) -> Optional[Dict[str, Any]]:
    """Get provider configuration safe for frontend (masked key)"""
    config = get_provider(provider_id)
    if not config:
        return None

    # Get provider class for masking
    provider_class = ProviderRegistry.get(provider_id)
    mask_key = lambda k: k  # default fallback
    if provider_class:
        # Create temporary instance to use mask_api_key
        temp_provider = provider_class(config)
        mask_key = temp_provider.mask_api_key

    # Get last test result
    with db() as c:
        test_row = c.execute(
            "SELECT * FROM provider_tests WHERE provider_id=? ORDER BY created DESC LIMIT 1",
            (provider_id,)
        ).fetchone()

    last_test = None
    if test_row:
        from .base import TestResult
        last_test = TestResult(
            success=test_row["status"] == "connected",
            status=test_row["status"],
            message=test_row["message"],
            latency_ms=test_row["latency_ms"],
            model_tested=test_row["model_tested"],
            error_type=test_row["error_type"],
        )

    return {
        "id": config.provider_id,
        "name": config.name,
        "provider_type": config.provider_id,
        "api_key_masked": mask_key(config.api_key),
        "has_key": bool(config.api_key),
        "default_model": config.default_model,
        "timeout": config.timeout,
        "status": get_provider_status(config, last_test),
        "last_test": {
            "status": last_test.status if last_test else None,
            "message": last_test.message if last_test else None,
            "latency_ms": last_test.latency_ms if last_test else None,
            "model_tested": last_test.model_tested if last_test else None,
            "error_type": last_test.error_type if last_test else None,
            "created": test_row["created"] if test_row else None,
        } if test_row else None,
    }


def list_providers() -> List[Dict[str, Any]]:
    """List all configured providers (safe for frontend)"""
    with db() as c:
        rows = c.execute("SELECT id FROM providers ORDER BY created").fetchall()

    result = []
    for row in rows:
        provider_info = get_provider_for_frontend(row["id"])
        if provider_info:
            result.append(provider_info)
    return result


def delete_provider(provider_id: str) -> bool:
    """Delete provider configuration"""
    with db() as c:
        c.execute("DELETE FROM providers WHERE id=?", (provider_id,))
        c.execute("DELETE FROM provider_tests WHERE provider_id=?", (provider_id,))
        c.execute("DELETE FROM agent_provider WHERE provider_id=?", (provider_id,))
    return True


def save_test_result(provider_id: str, result: TestResult) -> None:
    """Save provider test result"""
    with db() as c:
        c.execute("""INSERT INTO provider_tests
            (provider_id, status, message, latency_ms, model_tested, error_type, created)
            VALUES(?,?,?,?,?,?,?)""",
            (
                provider_id,
                result.status,
                result.message,
                result.latency_ms,
                result.model_tested,
                result.error_type,
                now(),
            )
        )


def test_provider(provider_id: str) -> TestResult:
    """Test a provider connection"""
    config = get_provider(provider_id)
    if not config:
        return TestResult(
            success=False,
            status="error",
            message="Provider not configured",
            error_type="unknown",
        )

    provider_class = ProviderRegistry.get(provider_id)
    if not provider_class:
        return TestResult(
            success=False,
            status="error",
            message=f"Unknown provider type: {provider_id}",
            error_type="unknown",
        )

    provider = provider_class(config)
    result = provider.test_connection()

    # Save test result
    save_test_result(provider_id, result)

    return result


def complete_with_provider(provider_id: str, request: CompletionRequest) -> CompletionResponse:
    """Execute a completion with the specified provider"""
    config = get_provider(provider_id)
    if not config:
        return CompletionResponse(
            success=False,
            error="Provider not configured",
            error_type="unknown",
        )

    provider_class = ProviderRegistry.get(provider_id)
    if not provider_class:
        return CompletionResponse(
            success=False,
            error=f"Unknown provider type: {provider_id}",
            error_type="unknown",
        )

    provider = provider_class(config)
    return provider.complete(request)


def get_available_models(provider_id: str) -> List[Dict[str, Any]]:
    """Get available models for a provider"""
    config = get_provider(provider_id)
    if not config:
        return []

    provider_class = ProviderRegistry.get(provider_id)
    if not provider_class:
        return []

    provider = provider_class(config)
    models = provider.list_models()
    return [
        {
            "id": m.id,
            "name": m.name,
            "description": m.description,
            "max_tokens": m.max_tokens,
            "supports_streaming": m.supports_streaming,
        }
        for m in models
    ]


# Agent-Provider Assignment functions
def assign_agent_provider(agent_id: str, provider_id: str, model: str = "") -> bool:
    """Assign a provider to an agent"""
    # Verify provider exists
    config = get_provider(provider_id)
    if not config:
        return False

    # Verify agent exists
    with db() as c:
        agent = c.execute("SELECT id FROM agents WHERE id=?", (agent_id,)).fetchone()
        if not agent:
            return False

        c.execute("""INSERT OR REPLACE INTO agent_provider
            (agent_id, provider_id, model, updated)
            VALUES(?,?,?,?)""",
            (agent_id, provider_id, model, now())
        )
    return True


def get_agent_provider(agent_id: str) -> Optional[Dict[str, Any]]:
    """Get provider assignment for an agent"""
    with db() as c:
        row = c.execute(
            "SELECT * FROM agent_provider WHERE agent_id=?", (agent_id,)
        ).fetchone()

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
    """Get all agent-provider assignments"""
    with db() as c:
        rows = c.execute("SELECT * FROM agent_provider").fetchall()

    result = []
    for row in rows:
        assignment = get_agent_provider(row["agent_id"])
        if assignment:
            result.append(assignment)
    return result


def remove_agent_provider(agent_id: str) -> bool:
    """Remove provider assignment for an agent"""
    with db() as c:
        c.execute("DELETE FROM agent_provider WHERE agent_id=?", (agent_id,))
    return True


def get_provider_instance(provider_id: str) -> Optional[BaseProvider]:
    """Get initialized provider instance"""
    config = get_provider(provider_id)
    if not config:
        return None

    provider_class = ProviderRegistry.get(provider_id)
    if not provider_class:
        return None

    return provider_class(config)