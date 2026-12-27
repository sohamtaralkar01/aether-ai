import httpx
from ...config import settings


class EmbeddingUnavailable(RuntimeError):
    pass


async def _embed_ollama(texts: list[str], batch_size: int) -> list[list[float]]:
    url = f"{settings.ollama_base_url.rstrip('/')}/api/embed"
    vectors: list[list[float]] = []

    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            try:
                response = await client.post(
                    url,
                    json={"model": settings.embedding_model, "input": batch},
                )
                response.raise_for_status()
                data = response.json()
            except httpx.ConnectError as exc:
                raise EmbeddingUnavailable(
                    "Could not reach Ollama for embeddings. Verify Ollama is running locally."
                ) from exc
            except httpx.HTTPStatusError as exc:
                raise EmbeddingUnavailable(
                    f"Ollama embedding request failed (HTTP {exc.response.status_code}) for '{settings.embedding_model}'."
                ) from exc
            except (httpx.HTTPError, ValueError) as exc:
                raise EmbeddingUnavailable("Invalid response from Ollama embedding endpoint.") from exc

            batch_vectors = data.get("embeddings")
            if not batch_vectors or len(batch_vectors) != len(batch):
                raise EmbeddingUnavailable("Ollama returned an unexpected number of embeddings.")
            vectors.extend(batch_vectors)

    return vectors


async def _embed_openai_compatible(texts: list[str], batch_size: int) -> list[list[float]]:
    if not (settings.openai_base_url.strip() and settings.openai_api_key.strip()):
        raise EmbeddingUnavailable(
            "Hosted embedding provider is not configured. Set AETHER_OPENAI_BASE_URL and AETHER_OPENAI_API_KEY."
        )

    url = f"{settings.openai_base_url.rstrip('/')}/embeddings"
    headers = {
        "Authorization": f"Bearer {settings.openai_api_key}",
        "Content-Type": "application/json",
    }
    vectors: list[list[float]] = []

    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            try:
                response = await client.post(
                    url,
                    headers=headers,
                    json={"model": settings.openai_embedding_model, "input": batch},
                )
                response.raise_for_status()
                data = response.json()
            except httpx.HTTPStatusError as exc:
                raise EmbeddingUnavailable(
                    f"Hosted embedding request failed (HTTP {exc.response.status_code}) for "
                    f"'{settings.openai_embedding_model}'."
                ) from exc
            except (httpx.HTTPError, ValueError) as exc:
                raise EmbeddingUnavailable("Hosted embedding provider could not be reached or returned invalid data.") from exc

            items = sorted(data.get("data") or [], key=lambda item: item.get("index", 0))
            if len(items) != len(batch):
                raise EmbeddingUnavailable("Hosted embedding provider returned an unexpected number of embeddings.")
            vectors.extend(item["embedding"] for item in items)

    return vectors


async def embed_texts(texts: list[str], *, batch_size: int = 16) -> list[list[float]]:
    if not texts:
        return []

    provider = settings.embedding_provider.strip().lower()
    if provider == "openai_compatible":
        return await _embed_openai_compatible(texts, batch_size)
    return await _embed_ollama(texts, batch_size)
