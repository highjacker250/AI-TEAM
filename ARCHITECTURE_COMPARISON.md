# Architecture Comparison: AI-TEAM Command Center vs OpenTeams

## Overview

| Aspect | AI-TEAM Command Center | OpenTeams |
|--------|------------------------|-----------|
| **Architecture** | Flask (Python) monolithic backend + Jinja2 templates | Rust (Tauri) backend + React/TypeScript frontend |
| **Language** | Python 3.11+ | Rust 1.75+, TypeScript/React |
| **Desktop** | Web-based (runs in browser) | Native desktop app (Tauri) |
| **Database** | SQLite with WAL mode | SQLx (SQLite/PostgreSQL) |
| **Provider Pattern** | Abstract BaseProvider + Registry | Config-driven with NPM package integration |

---

## Provider Architecture Comparison

### AI-TEAM (Current)

```python
# providers/base.py
class BaseProvider(ABC):
    def list_models(self) -> List[ModelInfo]
    def test_connection(self) -> TestResult
    def complete(self, request: CompletionRequest) -> CompletionResponse
    def mask_api_key(self, api_key: str) -> str

# providers/gemini.py
class GeminiProvider(BaseProvider):
    # Google Generative AI REST API (v1beta)
    # Dynamic model fetching from /v1beta/models
    # Pagination support
```

**Key Characteristics:**
- Abstract base class with required methods
- ProviderRegistry for dynamic registration
- API key stored in SQLite, masked for frontend
- Status states: not_configured, configured, testing, connected, error
- Error categorization: invalid_key, rate_limit, network, server, timeout, unknown
- Single-instance locking with PID files

### OpenTeams

```rust
// Built-in providers in config
ProviderConfig {
    default: "anthropic",
    anthropic: ProviderCredentials,
    openai: ProviderCredentials,
    google: ProviderCredentials,
    openrouter: ProviderCredentials,  // First-class!
    minimax: ProviderCredentials,
    ollama: OllamaConfig,
    custom: CustomProviderConfig,
    custom_providers: HashMap<String, CustomProviderEntry>
}

// Model discovery via REST API
async fn fetch_live_provider_models(provider: &str, config: &CliConfig) 
    -> Result<Vec<ModelInfo>, String>

// OpenRouter uses OpenAI-compatible format
"openrouter" => {
    let url = join_validation_url(endpoint, "models")?;
    validation_request_spec(url, Some(("Authorization", format!("Bearer {api_key}")))).await
}
```

**Key Characteristics:**
- Config-driven (TOML file at ~/.openteams/config.toml)
- Providers are first-class in config schema
- Dynamic model discovery via provider REST APIs
- Falls back to models.dev catalog if live discovery fails
- Custom providers via NPM packages (@ai-sdk/*)
- OpenRouter treated as OpenAI-compatible
- Model pricing sync from OpenRouter + LiteLLM
- Validation endpoint per provider type

---

## OpenRouter Implementation Details (OpenTeams)

### API Format
- **Base URL**: `https://openrouter.ai/api/v1/`
- **Auth**: Bearer token (`Authorization: Bearer <key>`)
- **Model List**: `GET /models` (OpenAI-compatible)
- **Chat Completions**: `POST /chat/completions` (OpenAI-compatible)
- **Pricing Data**: Included in `/models` response

### Model Response Format
```json
{
  "data": [
    {
      "id": "anthropic/claude-3.5-sonnet",
      "name": "Claude 3.5 Sonnet",
      "pricing": {
        "prompt": "0.000003",
        "completion": "0.000015",
        "input_cache_read": "0.00000075"
      }
    }
  ]
}
```

### Provider Protocol Detection
```rust
fn custom_provider_protocol_from_npm(npm: Option<&str>) -> Option<CustomProviderProtocol> {
    match npm?.to_ascii_lowercase().as_str() {
        "@openrouter/ai-sdk-provider" => Some(CustomProviderProtocol::OpenAiCompatible),
        _ if npm.contains("openrouter") => Some(CustomProviderProtocol::OpenAiCompatible),
        ...
    }
}
```

---

## Database Schema Comparison

### AI-TEAM
```sql
-- providers table
CREATE TABLE providers(
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    provider_type TEXT NOT NULL,
    api_key TEXT NOT NULL,
    default_model TEXT DEFAULT '',
    timeout INTEGER DEFAULT 30000,
    extra TEXT DEFAULT '{}',
    created TEXT DEFAULT CURRENT_TIMESTAMP,
    updated TEXT DEFAULT CURRENT_TIMESTAMP
);

-- provider_tests for status history
-- agent_provider for agent assignments
```

### OpenTeams
- Config stored in TOML file (`~/.openteams/config.toml`)
- Synced to openteams-cli config (`~/.config/openteams-cli/openteams.json`)
- Model pricing cached in SQLite (`model_price_cache` table)
- `openrouter_cache_read_price` column for cache pricing

---

## Key Differences & Integration Points

| Feature | AI-TEAM | OpenTeams | Integration Approach |
|---------|---------|-----------|---------------------|
| Provider Config | SQLite | TOML + SQLite cache | Keep SQLite, add OpenRouter to registry |
| Model Discovery | Per-provider `list_models()` | Centralized `fetch_live_provider_models()` | Add OpenRouter to existing pattern |
| Model Pricing | Not implemented | LiteLLM + OpenRouter sync | Add pricing sync service |
| Custom Providers | Not implemented | NPM package based | Future enhancement |
| Agent Assignment | `agent_provider` table | CLI config sync | Keep existing table |
| Validation | `test_connection()` | Per-provider validation endpoints | Extend base class |

---

## Recommended Implementation for AI-TEAM

Following the existing AI-TEAM provider pattern:

1. **Create `providers/openrouter.py`** following `gemini.py` pattern
2. **Register in `providers/__init__.py`** 
3. **Use OpenAI-compatible API format** (Bearer auth, `/models`, `/chat/completions`)
4. **Add dynamic model discovery** with pagination support
5. **Include pricing data** from OpenRouter response
6. **Add to Provider Registry** for agent assignment
7. **Update Provider Manager** if needed for OpenRouter-specific logic

### API Endpoints to Implement
- `GET /api/providers/openrouter/models` - List available models
- `POST /api/providers/openrouter/test` - Test connection
- `POST /api/providers/openrouter/complete` - Chat completion
- `GET /api/providers/openrouter/pricing` - Model pricing (optional enhancement)

---

## Files to Create/Modify

### New Files
- `providers/openrouter.py` - OpenRouter provider implementation

### Modified Files
- `providers/__init__.py` - Register OpenRouter provider
- `providers/manager.py` - Add any OpenRouter-specific handling
- `app.py` - Add REST endpoints for OpenRouter (if not using generic provider endpoints)

---

## Summary

OpenTeams provides an excellent reference for OpenRouter integration:
- Uses standard OpenAI-compatible API
- Treats OpenRouter as first-class built-in provider
- Includes pricing data in model discovery
- Falls back to models.dev catalog
- Has robust validation and error handling

AI-TEAM's existing provider architecture (BaseProvider + Registry) is well-suited for adding OpenRouter with minimal changes.