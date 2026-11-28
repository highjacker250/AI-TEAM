"""
Unit tests for OpenRouter provider with mocked responses.
No real network calls.
"""
import unittest
from unittest.mock import patch, MagicMock
import time

from providers.base import ProviderConfig, TestResult
from providers.openrouter import OpenRouterProvider


class TestOpenRouterProvider(unittest.TestCase):
    """Test OpenRouter provider with mocked HTTP responses."""

    def setUp(self):
        """Set up test configuration with fake key."""
        self.config = ProviderConfig(
            provider_id="openrouter",
            name="Test OpenRouter",
            api_key="sk-or-abcdef123456789012345678901234567890",  # Valid format, test key
            default_model="anthropic/claude-3.5-sonnet",
            timeout=10000,  # 10 second timeout
            extra={}
        )
        self.provider = OpenRouterProvider(self.config)

    def test_validate_config_accepts_valid_format(self):
        """Test that valid key format passes validation."""
        valid, msg = self.provider.validate_config()
        self.assertTrue(valid)
        self.assertEqual(msg, "Valid")

    def test_validate_config_rejects_placeholder(self):
        """Test that placeholder keys are rejected."""
        config = ProviderConfig(
            provider_id="openrouter",
            name="Test",
            api_key="sk-or-YOUR_API_KEY_HERE",
            default_model="test",
            timeout=10000,
            extra={}
        )
        provider = OpenRouterProvider(config)
        valid, msg = provider.validate_config()
        self.assertFalse(valid)
        self.assertIn("placeholder", msg.lower())

    def test_validate_config_rejects_short_key(self):
        """Test that too-short keys are rejected."""
        config = ProviderConfig(
            provider_id="openrouter",
            name="Test",
            api_key="sk-or-short",
            default_model="test",
            timeout=10000,
            extra={}
        )
        provider = OpenRouterProvider(config)
        valid, msg = provider.validate_config()
        self.assertFalse(valid)
        self.assertIn("format", msg.lower())

    def test_validate_config_rejects_wrong_prefix(self):
        """Test that keys without sk-or- prefix are rejected."""
        config = ProviderConfig(
            provider_id="openrouter",
            name="Test",
            api_key="sk-wrong-prefix-12345678901234567890",
            default_model="test",
            timeout=10000,
            extra={}
        )
        provider = OpenRouterProvider(config)
        valid, msg = provider.validate_config()
        self.assertFalse(valid)
        self.assertIn("format", msg.lower())

    def test_validate_config_rejects_empty_key(self):
        """Test that empty keys are rejected."""
        config = ProviderConfig(
            provider_id="openrouter",
            name="Test",
            api_key="",
            default_model="test",
            timeout=10000,
            extra={}
        )
        provider = OpenRouterProvider(config)
        valid, msg = provider.validate_config()
        self.assertFalse(valid)
        self.assertIn("required", msg.lower())

    @patch('providers.openrouter.requests.get')
    def test_test_connection_success_with_auth_key(self, mock_get):
        """Test successful authentication via /auth/key endpoint."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"data": {"label": "Test Key"}}
        mock_get.return_value = mock_response

        result = self.provider.test_connection()

        self.assertTrue(result.success)
        self.assertEqual(result.status, "connected")
        self.assertIn("Test Key", result.message)
        self.assertIsNotNone(result.latency_ms)
        self.assertLess(result.latency_ms, 10000)  # Within timeout
        mock_get.assert_called_once()
        args, kwargs = mock_get.call_args
        self.assertIn("Authorization", kwargs.get("headers", {}))
        self.assertIn("sk-or-abcdef", kwargs["headers"]["Authorization"])

    @patch('providers.openrouter.requests.get')
    def test_test_connection_invalid_key_401(self, mock_get):
        """Test 401 response results in invalid_key status."""
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_response.json.return_value = {"error": {"message": "Invalid API key"}}
        mock_get.return_value = mock_response

        result = self.provider.test_connection()

        self.assertFalse(result.success)
        self.assertEqual(result.status, "invalid_key")
        self.assertIn("Invalid", result.message)
        self.assertEqual(result.error_type, "invalid_key")

    @patch('providers.openrouter.requests.get')
    def test_test_connection_invalid_key_403(self, mock_get):
        """Test 403 response results in invalid_key status."""
        mock_response = MagicMock()
        mock_response.status_code = 403
        mock_response.json.return_value = {"error": {"message": "Forbidden"}}
        mock_get.return_value = mock_response

        result = self.provider.test_connection()

        self.assertFalse(result.success)
        self.assertEqual(result.status, "invalid_key")
        self.assertEqual(result.error_type, "invalid_key")

    @patch('providers.openrouter.requests.get')
    def test_test_connection_timeout(self, mock_get):
        """Test timeout results in timeout status."""
        import requests
        mock_get.side_effect = requests.exceptions.Timeout("Connection timed out")

        result = self.provider.test_connection()

        self.assertFalse(result.success)
        self.assertEqual(result.status, "timeout")
        self.assertEqual(result.error_type, "timeout")

    @patch('providers.openrouter.requests.get')
    def test_test_connection_network_error(self, mock_get):
        """Test connection error results in network_error status."""
        import requests
        mock_get.side_effect = requests.exceptions.ConnectionError("DNS lookup failed")

        result = self.provider.test_connection()

        self.assertFalse(result.success)
        self.assertEqual(result.status, "network_error")
        self.assertEqual(result.error_type, "network")

    @patch('providers.openrouter.requests.get')
    def test_test_connection_rate_limited_429(self, mock_get):
        """Test 429 response results in rate_limited status."""
        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.json.return_value = {"error": {"message": "Rate limit exceeded"}}
        mock_get.return_value = mock_response

        result = self.provider.test_connection()

        self.assertFalse(result.success)
        self.assertEqual(result.status, "rate_limited")
        self.assertEqual(result.error_type, "rate_limit")

    @patch('providers.openrouter.requests.get')
    def test_test_connection_server_error_500(self, mock_get):
        """Test 500 response results in provider_unavailable status."""
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.json.return_value = {"error": {"message": "Internal server error"}}
        mock_get.return_value = mock_response

        result = self.provider.test_connection()

        self.assertFalse(result.success)
        self.assertEqual(result.status, "provider_unavailable")
        self.assertEqual(result.error_type, "server")

    @patch('providers.openrouter.requests.get')
    @patch('providers.openrouter.requests.post')
    def test_test_connection_fallback_to_completion_on_404(self, mock_post, mock_get):
        """Test fallback to chat completion when /auth/key returns 404."""
        # First call to /auth/key returns 404
        mock_get_response = MagicMock()
        mock_get_response.status_code = 404
        mock_get.return_value = mock_get_response

        # Second call to /chat/completions succeeds
        mock_post_response = MagicMock()
        mock_post_response.status_code = 200
        mock_post_response.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        mock_post.return_value = mock_post_response

        result = self.provider.test_connection()

        self.assertTrue(result.success)
        self.assertEqual(result.status, "connected")
        self.assertIn("chat completion", result.message)
        self.assertEqual(mock_get.call_count, 1)
        self.assertEqual(mock_post.call_count, 1)

    @patch('providers.openrouter.requests.get')
    @patch('providers.openrouter.requests.post')
    def test_test_connection_fallback_invalid_key_401(self, mock_post, mock_get):
        """Test fallback to chat completion when /auth/key 404 and completion 401."""
        mock_get_response = MagicMock()
        mock_get_response.status_code = 404
        mock_get.return_value = mock_get_response

        mock_post_response = MagicMock()
        mock_post_response.status_code = 401
        mock_post_response.json.return_value = {"error": {"message": "Invalid API key"}}
        mock_post.return_value = mock_post_response

        result = self.provider.test_connection()

        self.assertFalse(result.success)
        self.assertEqual(result.status, "invalid_key")
        self.assertEqual(result.error_type, "invalid_key")

    @patch('providers.openrouter.requests.get')
    @patch('providers.openrouter.requests.post')
    def test_test_connection_fallback_rate_limited(self, mock_post, mock_get):
        """Test fallback to chat completion rate limited."""
        mock_get_response = MagicMock()
        mock_get_response.status_code = 404
        mock_get.return_value = mock_get_response

        mock_post_response = MagicMock()
        mock_post_response.status_code = 429
        mock_post_response.json.return_value = {"error": {"message": "Rate limited"}}
        mock_post.return_value = mock_post_response

        result = self.provider.test_connection()

        self.assertFalse(result.success)
        self.assertEqual(result.status, "rate_limited")
        self.assertEqual(result.error_type, "rate_limit")

    @patch('providers.openrouter.requests.get')
    def test_test_connection_server_error_on_auth_endpoint(self, mock_get):
        """Test 5xx on /auth/key endpoint returns provider_unavailable."""
        mock_response = MagicMock()
        mock_response.status_code = 503
        mock_response.json.return_value = {"error": {"message": "Service unavailable"}}
        mock_get.return_value = mock_response

        result = self.provider.test_connection()

        self.assertFalse(result.success)
        self.assertEqual(result.status, "provider_unavailable")
        self.assertEqual(result.error_type, "server")

    @patch('providers.openrouter.requests.get')
    def test_test_connection_uses_short_timeout(self, mock_get):
        """Test that requests use configured timeout (10 seconds)."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"data": {"label": "Test"}}
        mock_get.return_value = mock_response

        self.provider.test_connection()

        args, kwargs = mock_get.call_args
        self.assertIn("timeout", kwargs)
        # timeout should be 10 seconds (10000ms / 1000)
        self.assertEqual(kwargs["timeout"], 10.0)


class TestOpenRouterCompletion(unittest.TestCase):
    """Test OpenRouter completion with mocked responses."""

    def setUp(self):
        self.config = ProviderConfig(
            provider_id="openrouter",
            name="Test OpenRouter",
            api_key="sk-or-abcdef123456789012345678901234567890",
            default_model="anthropic/claude-3.5-sonnet",
            timeout=10000,
            extra={}
        )
        self.provider = OpenRouterProvider(self.config)

    @patch('providers.openrouter.requests.post')
    @patch.object(OpenRouterProvider, 'list_models')
    def test_complete_success(self, mock_list_models, mock_post):
        """Test successful completion."""
        from providers.base import CompletionRequest, CompletionResponse, ModelInfo

        # Mock list_models to return a valid model
        mock_list_models.return_value = [
            ModelInfo(id="anthropic/claude-3.5-sonnet", name="Claude 3.5 Sonnet", max_tokens=8192, supports_streaming=True)
        ]

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "choices": [{"message": {"content": "Hello!"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        }
        mock_post.return_value = mock_response

        request = CompletionRequest(
            prompt="Say hello",
            model="anthropic/claude-3.5-sonnet",
            temperature=0.7,
            max_tokens=100
        )

        result = self.provider.complete(request)

        self.assertTrue(result.success)
        self.assertEqual(result.content, "Hello!")
        self.assertEqual(result.model, "anthropic/claude-3.5-sonnet")
        self.assertEqual(result.usage["total_tokens"], 15)
        mock_post.assert_called_once()

    @patch('providers.openrouter.requests.post')
    @patch.object(OpenRouterProvider, 'list_models')
    def test_complete_invalid_model_404(self, mock_list_models, mock_post):
        """Test 404 on completion returns invalid_model."""
        from providers.base import CompletionRequest, ModelInfo

        # Mock list_models to NOT have the requested model
        mock_list_models.return_value = [
            ModelInfo(id="other/model", name="Other Model", max_tokens=8192, supports_streaming=True)
        ]

        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_response.json.return_value = {"error": {"message": "Model not found"}}
        mock_post.return_value = mock_response

        request = CompletionRequest(
            prompt="Test",
            model="nonexistent/model",
            temperature=0.7,
            max_tokens=100
        )

        result = self.provider.complete(request)

        self.assertFalse(result.success)
        self.assertEqual(result.error_type, "invalid_model")

    @patch('providers.openrouter.requests.post')
    @patch.object(OpenRouterProvider, 'list_models')
    def test_complete_invalid_key_401(self, mock_list_models, mock_post):
        """Test 401 on completion returns invalid_key."""
        from providers.base import CompletionRequest, ModelInfo

        mock_list_models.return_value = [
            ModelInfo(id="anthropic/claude-3.5-sonnet", name="Claude 3.5 Sonnet", max_tokens=8192, supports_streaming=True)
        ]

        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_response.json.return_value = {"error": {"message": "Invalid API key"}}
        mock_post.return_value = mock_response

        request = CompletionRequest(
            prompt="Test",
            model="anthropic/claude-3.5-sonnet",
            temperature=0.7,
            max_tokens=100
        )

        result = self.provider.complete(request)

        self.assertFalse(result.success)
        self.assertEqual(result.error_type, "invalid_key")

    @patch('providers.openrouter.requests.post')
    @patch.object(OpenRouterProvider, 'list_models')
    def test_complete_timeout(self, mock_list_models, mock_post):
        """Test completion timeout."""
        from providers.base import CompletionRequest, ModelInfo
        import requests

        mock_list_models.return_value = [
            ModelInfo(id="anthropic/claude-3.5-sonnet", name="Claude 3.5 Sonnet", max_tokens=8192, supports_streaming=True)
        ]

        mock_post.side_effect = requests.exceptions.Timeout("Request timed out")

        request = CompletionRequest(
            prompt="Test",
            model="anthropic/claude-3.5-sonnet",
            temperature=0.7,
            max_tokens=100
        )

        result = self.provider.complete(request)

        self.assertFalse(result.success)
        self.assertEqual(result.error_type, "timeout")


if __name__ == "__main__":
    unittest.main(verbosity=2)