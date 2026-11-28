"""
Test retry logic for task_runner complete_with_retry function
"""
import time
from unittest.mock import Mock, MagicMock
from providers.base import CompletionRequest, CompletionResponse
from task_runner import complete_with_retry, RETRYABLE_ERROR_TYPES, MAX_RETRY_ATTEMPTS, RETRY_BASE_DELAY


def test_complete_with_retry_success_first_attempt():
    """Test that successful response on first attempt returns immediately"""
    provider = Mock()
    provider.complete.return_value = CompletionResponse(
        success=True,
        content="Hello",
        model="test-model"
    )

    request = CompletionRequest(prompt="Say hello", model="test-model")
    response = complete_with_retry(provider, request)

    assert response.success is True
    assert response.content == "Hello"
    assert provider.complete.call_count == 1


def test_complete_with_retry_non_retryable_error():
    """Test that non-retryable errors return immediately without retry"""
    provider = Mock()
    provider.complete.return_value = CompletionResponse(
        success=False,
        error="Invalid API key",
        error_type="invalid_key"
    )

    request = CompletionRequest(prompt="Say hello", model="test-model")
    response = complete_with_retry(provider, request)

    assert response.success is False
    assert response.error_type == "invalid_key"
    assert provider.complete.call_count == 1  # No retry


def test_complete_with_retry_retryable_error_then_success():
    """Test retry on transient error then success"""
    provider = Mock()
    provider.complete.side_effect = [
        CompletionResponse(success=False, error="Server error", error_type="server"),
        CompletionResponse(success=True, content="Hello", model="test-model"),
    ]

    request = CompletionRequest(prompt="Say hello", model="test-model")
    response = complete_with_retry(provider, request)

    assert response.success is True
    assert response.content == "Hello"
    assert provider.complete.call_count == 2


def test_complete_with_retry_all_attempts_fail():
    """Test that all retry attempts are exhausted"""
    provider = Mock()
    provider.complete.return_value = CompletionResponse(
        success=False,
        error="Server error",
        error_type="server"
    )

    request = CompletionRequest(prompt="Say hello", model="test-model")
    response = complete_with_retry(provider, request)

    assert response.success is False
    assert response.error_type == "server"
    assert provider.complete.call_count == MAX_RETRY_ATTEMPTS


def test_complete_with_retry_invalid_model_no_retry():
    """Test that invalid_model error is not retried"""
    provider = Mock()
    provider.complete.return_value = CompletionResponse(
        success=False,
        error="Model not found",
        error_type="invalid_model"
    )

    request = CompletionRequest(prompt="Say hello", model="test-model")
    response = complete_with_retry(provider, request)

    assert response.success is False
    assert response.error_type == "invalid_model"
    assert provider.complete.call_count == 1  # No retry


def test_complete_with_retry_timeout_then_success():
    """Test retry on timeout then success"""
    provider = Mock()
    provider.complete.side_effect = [
        CompletionResponse(success=False, error="Request timeout", error_type="timeout"),
        CompletionResponse(success=True, content="Hello", model="test-model"),
    ]

    request = CompletionRequest(prompt="Say hello", model="test-model")
    response = complete_with_retry(provider, request)

    assert response.success is True
    assert provider.complete.call_count == 2  # MAX_RETRY_ATTEMPTS = 2


def test_retryable_error_types_constant():
    """Test that retryable error types are correctly defined"""
    assert "rate_limit" in RETRYABLE_ERROR_TYPES
    assert "server" in RETRYABLE_ERROR_TYPES
    assert "timeout" in RETRYABLE_ERROR_TYPES
    assert "network" in RETRYABLE_ERROR_TYPES
    assert "invalid_key" not in RETRYABLE_ERROR_TYPES
    assert "invalid_model" not in RETRYABLE_ERROR_TYPES
    assert "unknown" not in RETRYABLE_ERROR_TYPES


def test_retry_constants():
    """Test retry constants are reasonable"""
    assert MAX_RETRY_ATTEMPTS == 2
    assert RETRY_BASE_DELAY == 1.0


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])