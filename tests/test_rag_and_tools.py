"""Unit tests for upgraded Nexa AI RAG service, safe calculator, text analyzer, and FastAPI document endpoints."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

import main
from live_tools import analyze_text, calculate, search_documents
from rag.rag_service import NexaRAGService, RAGDocumentError, chunk_text, extract_text_from_bytes


class StubEmbedder:
    """Fast deterministic embedder for isolated RAG unit tests."""

    def encode(self, texts, convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False):
        import numpy as np

        vecs = []
        for t in texts:
            low = t.lower()
            v = [
                1.0 if "chroma" in low or "rag" in low or "document" in low else 0.1,
                1.0 if "weather" in low or "rain" in low else 0.1,
                1.0 if "python" in low or "fastapi" in low else 0.1,
            ]
            arr = np.array(v, dtype=float)
            arr = arr / np.linalg.norm(arr)
            vecs.append(arr)
        return np.array(vecs)


def test_safe_calculator_and_code_blocking() -> None:
    assert calculate("(10 + 5) * 2")["result"] == 30
    assert "error" in calculate("10 / 0")
    assert "error" in calculate("__import__('os').system('ls')")


def test_text_analyzer() -> None:
    res = analyze_text("Nexa AI is fast. It uses tools!")
    assert res["word_count"] == 7
    assert res["sentence_count"] == 2
    assert "error" in analyze_text("   ")


def test_rag_extraction_chunking_and_search(tmp_path: Path) -> None:
    with pytest.raises(RAGDocumentError):
        extract_text_from_bytes(b"hello", "bad.docx")

    with pytest.raises(RAGDocumentError):
        extract_text_from_bytes(b"   ", "empty.txt")

    rag = NexaRAGService(persist_dir=tmp_path / "chroma", collection_name="test_nexa_rag")
    rag._embedder = StubEmbedder()  # type: ignore[assignment]

    sample_bytes = b"Nexa AI uses ChromaDB for persistent RAG vector storage and FastAPI for SSE."
    res = rag.index_document(sample_bytes, "guide.txt")
    assert res["indexed"] is True
    assert res["chunks_added"] >= 1

    # Duplicate upload is skipped unless replace_existing=True
    dup = rag.index_document(sample_bytes, "guide.txt", replace_existing=False)
    assert dup["skipped"] is True

    hits = rag.search("How does ChromaDB store RAG vectors?", top_k=2)
    assert len(hits) >= 1
    assert hits[0].source == "guide.txt"

    with patch("live_tools.get_rag_service", return_value=rag):
        tool_res = search_documents("ChromaDB RAG")
        assert tool_res["found"] is True
        assert tool_res["chunks"][0]["source"] == "guide.txt"

    deleted = rag.delete_document("guide.txt")
    assert deleted >= 1
    assert rag.list_documents() == []


def test_fastapi_document_endpoints(tmp_path: Path) -> None:
    rag = NexaRAGService(persist_dir=tmp_path / "api_chroma", collection_name="test_api_rag")
    rag._embedder = StubEmbedder()  # type: ignore[assignment]

    with patch("main.get_rag_service", return_value=rag):
        client = TestClient(main.app)
        up = client.post(
            "/api/documents/upload",
            files={"file": ("notes.txt", b"ChromaDB stores document embeddings.", "text/plain")},
        )
        assert up.status_code == 200
        assert up.json()["indexed"] is True

        lst = client.get("/api/documents")
        assert lst.status_code == 200
        assert len(lst.json()["documents"]) == 1

        dele = client.delete("/api/documents/notes.txt")
        assert dele.status_code == 200
        assert dele.json()["deleted_chunks"] >= 1
