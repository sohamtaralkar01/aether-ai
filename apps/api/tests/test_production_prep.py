from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from app.config import settings
from app.database import normalize_database_url
from app.services.rag.embeddings import EmbeddingUnavailable, embed_texts


def test_normalize_database_url():
    assert normalize_database_url("sqlite+aiosqlite:///./aether.db") == "sqlite+aiosqlite:///./aether.db"
    assert (
        normalize_database_url("postgres://user:pass@host:5432/db")
        == "postgresql+asyncpg://user:pass@host:5432/db"
    )
    assert (
        normalize_database_url("postgresql://user:pass@host:5432/db")
        == "postgresql+asyncpg://user:pass@host:5432/db"
    )


@pytest.mark.anyio
async def test_hosted_embeddings_missing_credentials(monkeypatch):
    monkeypatch.setattr(settings, "embedding_provider", "openai_compatible")
    monkeypatch.setattr(settings, "openai_base_url", "")
    monkeypatch.setattr(settings, "openai_api_key", "")
    with pytest.raises(EmbeddingUnavailable):
        await embed_texts(["hello"])


@pytest.mark.anyio
async def test_hosted_embeddings_parses_openai_compatible_response(monkeypatch):
    monkeypatch.setattr(settings, "embedding_provider", "openai_compatible")
    monkeypatch.setattr(settings, "openai_base_url", "https://example.test/v1beta/openai")
    monkeypatch.setattr(settings, "openai_api_key", "fake-test-key")
    monkeypatch.setattr(settings, "openai_embedding_model", "gemini-embedding-001")

    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = {
        "data": [
            {"index": 1, "embedding": [0.3, 0.4]},
            {"index": 0, "embedding": [0.1, 0.2]},
        ]
    }

    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_response)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)

    with patch("app.services.rag.embeddings.httpx.AsyncClient", return_value=mock_client):
        vectors = await embed_texts(["first", "second"])

    assert vectors == [[0.1, 0.2], [0.3, 0.4]]
