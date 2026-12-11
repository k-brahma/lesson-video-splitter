"""Tests for AI provider helpers."""

from unittest.mock import Mock, patch

import pytest

from splitter.core.ai.provider import (
    ProviderAPIError,
    call_provider_text,
    extract_anthropic_text,
    format_ai_sender_label,
    get_default_ai_provider,
    get_anthropic_model_options,
    normalize_ai_provider,
)


def test_normalize_ai_provider_aliases():
    assert normalize_ai_provider("claude") == "anthropic"
    assert normalize_ai_provider("google") == "gemini"
    assert normalize_ai_provider("gpt") == "openai"


def test_get_default_ai_provider_invalid_env(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "not-supported")
    assert get_default_ai_provider() == "anthropic"


def test_format_ai_sender_label_with_provider_and_model():
    assert format_ai_sender_label("gemini", "gemini-2.5-flash") == "Gemini gemini-2.5-flash"


def test_format_ai_sender_label_strips_gemini_models_prefix():
    assert format_ai_sender_label("gemini", "models/gemini-2.5-flash") == "Gemini gemini-2.5-flash"


def test_format_ai_sender_label_falls_back_to_ai():
    assert format_ai_sender_label(None, None) == "AI"


def test_extract_anthropic_text_skips_thinking_blocks():
    response = Mock()
    response.content = [
        Mock(type="thinking", thinking="internal reasoning"),
        Mock(type="text", text="first"),
        Mock(type="text", text=" second"),
    ]

    assert extract_anthropic_text(response) == "first second"


def test_extract_anthropic_text_requires_text_block():
    response = Mock()
    response.content = [Mock(type="thinking", thinking="internal reasoning")]

    with pytest.raises(ValueError, match="did not contain a text block"):
        extract_anthropic_text(response)


def test_sonnet_5_disables_adaptive_thinking():
    assert get_anthropic_model_options("claude-sonnet-5") == {
        "thinking": {"type": "disabled"}
    }


def test_older_anthropic_model_does_not_receive_sonnet_5_options():
    assert get_anthropic_model_options("claude-sonnet-4-6") == {}


@patch("splitter.core.ai.provider.requests.post")
def test_call_provider_text_gemini_success(mock_post):
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "Gemini says hello."}
                    ]
                }
            }
        ]
    }
    mock_post.return_value = mock_response

    result = call_provider_text(
        "gemini",
        "gemini-2.5-flash",
        "test-key",
        user_prompt="hello",
    )

    assert result == "Gemini says hello."
    _, kwargs = mock_post.call_args
    assert kwargs["headers"]["x-goog-api-key"] == "test-key"


@patch("splitter.core.ai.provider.requests.post")
def test_call_provider_text_openai_success(mock_post):
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "output_text": "OpenAI says hello."
    }
    mock_post.return_value = mock_response

    result = call_provider_text(
        "openai",
        "gpt-5-mini",
        "test-key",
        user_prompt="hello",
    )

    assert result == "OpenAI says hello."
    _, kwargs = mock_post.call_args
    assert kwargs["headers"]["Authorization"] == "Bearer test-key"


@patch("splitter.core.ai.provider.requests.post")
def test_call_provider_text_openai_incomplete_response_raises(mock_post):
    """出力上限で途切れた応答は、壊れたJSONとして返さずエラーにする"""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "status": "incomplete",
        "incomplete_details": {"reason": "max_output_tokens"},
        "output": [
            {"type": "message", "content": [{"type": "output_text", "text": '[{"id": "001"'}]},
        ],
    }
    mock_post.return_value = mock_response

    with pytest.raises(ProviderAPIError, match="max_output_tokens"):
        call_provider_text(
            "openai",
            "gpt-5-mini",
            "test-key",
            user_prompt="hello",
        )


@patch("splitter.core.ai.provider.requests.post")
def test_call_provider_text_openai_error(mock_post):
    mock_response = Mock()
    mock_response.status_code = 400
    mock_response.json.return_value = {
        "error": {
            "message": "prompt is too long"
        }
    }
    mock_post.return_value = mock_response

    with pytest.raises(ProviderAPIError, match="OpenAI 400 / prompt is too long"):
        call_provider_text(
            "openai",
            "gpt-5-mini",
            "test-key",
            user_prompt="hello",
        )
