from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.config import get_settings
from app.main import lifespan
from app.services.agents.llm_factory import (
    _create_llm,
    _llm_cache,
    clear_llm_cache,
    warmup_llm,
)
from app.services.embedding import ShopaikeyEmbeddingService
from fastapi import FastAPI


@pytest.mark.asyncio
async def test_shopaikey_embedding_client_pooling():
    settings = get_settings().model_copy(
        update={
            "embedding_provider": "shopaikey",
            "other_api_key": "test-key",
            "other_base_url": "https://api.example.com/v1",
            "shopaikey_embedding_model": "text-embedding-3-small",
        }
    )
    svc = ShopaikeyEmbeddingService(settings)
    client1 = svc.get_client()
    client2 = svc.get_client()

    assert client1 is client2
    assert not client1.is_closed

    await svc.close()
    assert client1.is_closed
    assert svc._client is None


def test_warmup_llm():
    clear_llm_cache()
    settings = get_settings().model_copy(
        update={
            "llm_provider": "other",
            "other_api_key": "test-key",
            "other_base_url": "https://api.example.com/v1",
            "other_model": "test-model",
        }
    )
    assert len(_llm_cache) == 0
    warmup_llm(settings)
    assert len(_llm_cache) == 1
    cache_prefix = f"other:{settings.other_model}:{settings.other_base_url}:"
    assert any(key.startswith(cache_prefix) for key in _llm_cache)
    clear_llm_cache()


def test_llm_cache_separates_rotated_credentials():
    clear_llm_cache()
    base = get_settings().model_copy(
        update={
            "llm_provider": "other",
            "other_base_url": "https://api.example.com/v1",
            "other_model": "test-model",
        }
    )
    _create_llm(base.model_copy(update={"other_api_key": "old-key"}))
    _create_llm(base.model_copy(update={"other_api_key": "new-key"}))

    assert len(_llm_cache) == 2
    clear_llm_cache()


def test_warmup_llm_handles_failure():
    clear_llm_cache()
    # Missing API key for provider other will raise ValueError in _create_llm
    # warmup_llm should catch it gracefully and not raise
    settings = get_settings().model_copy(
        update={
            "llm_provider": "other",
            "other_api_key": "",
        }
    )
    warmup_llm(settings)
    assert len(_llm_cache) == 0


@pytest.mark.asyncio
async def test_lifespan_warmup_and_shutdown():
    test_app = FastAPI()

    mock_embedding_svc = AsyncMock()
    mock_embedding_svc.get_client = MagicMock()
    mock_embedding_svc.close = AsyncMock()

    with (
        patch("app.main.init_pgvector_and_tables", new_callable=AsyncMock),
        patch("app.main.warmup_llm") as mock_warmup,
        patch(
            "app.main.get_embedding_service",
            return_value=mock_embedding_svc,
        ),
    ):
        async with lifespan(test_app):
            mock_warmup.assert_called_once()
            mock_embedding_svc.get_client.assert_called_once()

        mock_embedding_svc.close.assert_awaited_once()
