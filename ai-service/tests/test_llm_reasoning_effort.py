from typing import Any
from unittest.mock import patch

import pytest
from app.config import Settings, get_settings
from app.services.agents.llm_factory import _create_llm, _llm_cache, clear_llm_cache
from pydantic import ValidationError


def _settings(**overrides: Any) -> Settings:
    return get_settings().model_copy(
        update={
            "llm_provider": "other",
            "other_api_key": "test-key",
            "other_base_url": "https://api.deepseek.com/v1",
            "other_model": "deepseek-flash",
            **overrides,
        }
    )


def test_reasoning_effort_none_disables_thinking():
    clear_llm_cache()
    settings = _settings(llm_reasoning_effort="none")

    with patch("app.services.agents.llm_factory.ChatOpenAI") as mock_chat:
        _create_llm(settings)

    assert mock_chat.call_args.kwargs["extra_body"] == {
        "reasoning_effort": "none",
        "thinking": {"type": "disabled"},
    }
    clear_llm_cache()


def test_reasoning_effort_high_enables_thinking():
    clear_llm_cache()
    settings = _settings(llm_reasoning_effort="high")

    with patch("app.services.agents.llm_factory.ChatOpenAI") as mock_chat:
        _create_llm(settings)

    assert mock_chat.call_args.kwargs["extra_body"] == {
        "reasoning_effort": "high",
        "thinking": {"type": "enabled"},
    }
    clear_llm_cache()


def test_reasoning_effort_unset_sends_no_extra_body():
    clear_llm_cache()
    settings = _settings(llm_reasoning_effort=None)

    with patch("app.services.agents.llm_factory.ChatOpenAI") as mock_chat:
        _create_llm(settings)

    assert "extra_body" not in mock_chat.call_args.kwargs
    clear_llm_cache()


def test_reasoning_effort_is_part_of_llm_cache_key():
    clear_llm_cache()

    with patch("app.services.agents.llm_factory.ChatOpenAI"):
        _create_llm(_settings(llm_reasoning_effort="none"))
        _create_llm(_settings(llm_reasoning_effort="high"))

    assert len(_llm_cache) == 2
    clear_llm_cache()


def test_reasoning_effort_does_not_affect_ollama():
    clear_llm_cache()
    settings = _settings(
        llm_provider="ollama",
        ollama_model="llama3.2",
        llm_reasoning_effort="none",
    )

    with patch("app.services.agents.llm_factory.ChatOllama") as mock_ollama:
        _create_llm(settings)

    assert "extra_body" not in mock_ollama.call_args.kwargs
    clear_llm_cache()


def test_settings_normalizes_empty_reasoning_effort_to_none():
    assert Settings(llm_reasoning_effort="").llm_reasoning_effort is None
    assert Settings(llm_reasoning_effort="NONE").llm_reasoning_effort == "none"


def test_settings_rejects_unknown_reasoning_effort():
    with pytest.raises(ValidationError):
        Settings(llm_reasoning_effort="turbo")
