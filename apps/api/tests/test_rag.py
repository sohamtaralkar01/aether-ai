from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from app.config import settings
from app.main import app
from app.services.model_gateway import ModelResult
from app.services.rag import ExtractedSegment, ExtractionError, chunk_segments, sanitize_filename, validate_upload


def test_sanitize_and_validate_upload():
    assert sanitize_filename("../../evil name.pdf") == "evil_name.pdf"
    name, ext = validate_upload("Notes v1.md", 120, 15)
    assert name == "Notes_v1.md"
    assert ext == "md"
    with pytest.raises(ExtractionError):
        validate_upload("malware.exe", 50, 15)
    with pytest.raises(ExtractionError):
        validate_upload("empty.txt", 0, 15)


def test_chunk_segments_overlap_and_pages():
    text = ("Alpha beta gamma delta. " * 60).strip()
    chunks = chunk_segments([ExtractedSegment(text=text, page_number=3)], chunk_size=300, overlap=50)
    assert len(chunks) >= 4
    assert all(c.page_number == 3 for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_document_upload_hybrid_search_ask_and_delete(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))

    def fake_vector(text: str) -> list[float]:
        lower = text.lower()
        return [
            1.0 if "faiss" in lower else 0.05,
            1.0 if "sqlite" in lower else 0.05,
            1.0 if "ollama" in lower else 0.05,
            0.2,
        ]

    async def fake_embed(texts, **kwargs):
        return [fake_vector(t) for t in texts]

    fake_llm = ModelResult(
        content="AETHER uses FAISS for local vector similarity search [Source 1].",
        model="qwen3.5:4b",
        provider="ollama",
        prompt_tokens=80,
        completion_tokens=20,
        latency_ms=15,
    )

    with TestClient(app) as client:
        # Empty KB should honestly report ungrounded
        with patch("app.routers.knowledge.embed_texts", side_effect=fake_embed):
            empty_ask = client.post("/api/v1/knowledge/ask", json={"question": "What vector store is used?"})
        assert empty_ask.status_code == 200
        assert empty_ask.json()["grounded"] is False
        assert empty_ask.json()["sources"] == []

        # Upload markdown document
        content = b"# AETHER Architecture\n\nAETHER uses FAISS locally for semantic vector search and SQLite for metadata.\n"
        with patch("app.routers.knowledge.embed_texts", side_effect=fake_embed):
            upload = client.post("/api/v1/documents", files={"file": ("architecture.md", content, "text/markdown")})
        assert upload.status_code == 201
        doc = upload.json()
        assert doc["status"] == "ready"
        assert doc["chunk_count"] >= 1
        doc_id = doc["id"]

        # Hybrid search
        with patch("app.routers.knowledge.embed_texts", side_effect=fake_embed):
            search = client.post("/api/v1/knowledge/search", json={"query": "FAISS vector search", "top_k": 3})
        assert search.status_code == 200
        hits = search.json()["results"]
        assert len(hits) == 1
        assert hits[0]["filename"] == "architecture.md"
        assert hits[0]["semantic_score"] > 0.5
        assert hits[0]["keyword_score"] > 0

        # Grounded RAG Q&A
        with patch("app.routers.knowledge.embed_texts", side_effect=fake_embed), patch(
            "app.routers.knowledge.generate_with_metadata", new=AsyncMock(return_value=fake_llm)
        ):
            ask = client.post("/api/v1/knowledge/ask", json={"question": "Which vector store does AETHER use?"})
        assert ask.status_code == 200
        body = ask.json()
        assert body["grounded"] is True
        assert "FAISS" in body["answer"]
        assert len(body["sources"]) == 1

        # Reject invalid extension
        bad = client.post("/api/v1/documents", files={"file": ("malware.exe", b"binary", "application/octet-stream")})
        assert bad.status_code == 400

        # Delete document
        deleted = client.delete(f"/api/v1/documents/{doc_id}")
        assert deleted.status_code == 200
        assert client.get("/api/v1/documents").json() == []
