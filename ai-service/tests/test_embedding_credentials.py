"""Embedding credentials must be independent from the LLM credentials."""

import pytest
from app.config import Settings
from app.services.embedding import ShopaikeyEmbeddingService


def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, embedding_provider="shopaikey", **overrides)


def test_shopaikey_embedding_uses_dedicated_credentials():
    settings = _settings(
        embedding_api_key="embedding-key",
        embedding_base_url="https://embedding.example.com/v1",
        other_api_key="llm-key",
        other_base_url="https://llm.example.com/v1",
    )

    service = ShopaikeyEmbeddingService(settings)

    assert service.api_key == "embedding-key"
    assert service.base_url == "https://embedding.example.com/v1"


def test_shopaikey_embedding_falls_back_to_llm_credentials_when_unset():
    settings = _settings(
        embedding_api_key="",
        embedding_base_url="",
        other_api_key="llm-key",
        other_base_url="https://llm.example.com/v1",
    )

    service = ShopaikeyEmbeddingService(settings)

    assert service.api_key == "llm-key"
    assert service.base_url == "https://llm.example.com/v1"


def test_shopaikey_embedding_falls_back_per_field():
    settings = _settings(
        embedding_api_key="embedding-key",
        embedding_base_url="",
        other_api_key="llm-key",
        other_base_url="https://llm.example.com/v1",
    )

    service = ShopaikeyEmbeddingService(settings)

    assert service.api_key == "embedding-key"
    assert service.base_url == "https://llm.example.com/v1"


def test_shopaikey_embedding_requires_credentials():
    settings = _settings(
        embedding_api_key="   ",
        embedding_base_url="   ",
        other_api_key="   ",
        other_base_url="",
    )

    with pytest.raises(ValueError, match="EMBEDDING_API_KEY"):
        ShopaikeyEmbeddingService(settings)
