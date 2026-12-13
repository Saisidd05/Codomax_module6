"""Document ingestion, chunking, embeddings, and ChromaDB vector search for Nexa AI."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import os
from pathlib import Path
import re
from typing import Any

import chromadb
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sentence_transformers import SentenceTransformer

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2").strip() or "all-MiniLM-L6-v2"
SUPPORTED_EXTENSIONS = frozenset({".pdf", ".txt"})
MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024


def _resolve_chroma_dir() -> Path:
    env_dir = os.getenv("CHROMA_PERSIST_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
        return Path("/tmp/nexa_chroma_db")
    return BASE_DIR / "chroma_db"


class RAGDocumentError(Exception):
    """Raised when a document cannot be validated, parsed, or indexed."""


@dataclass(frozen=True)
class IndexedChunk:
    chunk_id: str
    text: str
    source: str
    chunk_index: int
    similarity: float


def clean_text(text: str) -> str:
    if not text:
        return ""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in normalized.split("\n")]
    joined = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    return joined.strip()


def extract_text_from_bytes(file_bytes: bytes, filename: str) -> tuple[str, str, int | None]:
    """Extract and validate text from PDF or TXT bytes. Returns (text, file_type, page_count)."""
    if not filename or not filename.strip():
        raise RAGDocumentError("Filename cannot be empty.")
    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise RAGDocumentError(f"File '{filename}' exceeds the 25 MB size limit.")
    if not file_bytes:
        raise RAGDocumentError(f"File '{filename}' is empty.")

    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise RAGDocumentError(f"Unsupported file type '{ext}'. Upload a .pdf or .txt file.")

    if ext == ".txt":
        decoded: str | None = None
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                decoded = file_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if decoded is None:
            raise RAGDocumentError(f"Unable to decode '{filename}' as text.")
        cleaned = clean_text(decoded)
        if not cleaned:
            raise RAGDocumentError(f"File '{filename}' contains no readable text.")
        return cleaned, "txt", None

    # PDF extraction
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        if reader.is_encrypted:
            raise RAGDocumentError(f"PDF '{filename}' is encrypted and cannot be read.")
        pages: list[str] = []
        for idx, page in enumerate(reader.pages, start=1):
            page_txt = clean_text(page.extract_text() or "")
            if page_txt:
                pages.append(f"[Page {idx}]\n{page_txt}")
        page_count = len(reader.pages)
    except RAGDocumentError:
        raise
    except (PdfReadError, Exception) as exc:
        raise RAGDocumentError(f"Failed to read PDF '{filename}': {exc}") from exc

    full_text = "\n\n".join(pages).strip()
    if not full_text:
        raise RAGDocumentError(f"No extractable text found in PDF '{filename}'.")
    return full_text, "pdf", page_count


def chunk_text(
    text: str,
    filename: str,
    file_hash: str,
    file_type: str,
    chunk_size: int = 500,
    chunk_overlap: int = 100,
) -> list[dict[str, Any]]:
    """Split text into overlapping chunks with source metadata."""
    if chunk_size < 50:
        raise ValueError("chunk_size must be at least 50.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and < chunk_size.")

    cleaned = text.strip()
    if not cleaned:
        return []

    segments: list[str] = []
    start = 0
    n = len(cleaned)
    while start < n:
        target_end = min(start + chunk_size, n)
        end = target_end
        if target_end < n:
            window_start = max(start + (target_end - start) // 2, start)
            window = cleaned[window_start:target_end]
            for sep in ("\n\n", "\n", ". ", "? ", "! ", " "):
                pos = window.rfind(sep)
                if pos != -1 and window_start + pos + len(sep) > start:
                    end = window_start + pos + len(sep)
                    break
        seg = cleaned[start:end].strip()
        if seg:
            segments.append(seg)
        if end >= n:
            break
        start = max(end - chunk_overlap, start + 1)

    total = len(segments)
    return [
        {
            "id": f"{file_hash[:12]}_chunk_{idx}",
            "text": seg,
            "metadata": {
                "source": Path(filename).name,
                "file_hash": file_hash,
                "file_type": file_type,
                "chunk_index": idx,
                "total_chunks": total,
            },
        }
        for idx, seg in enumerate(segments)
    ]


class NexaRAGService:
    """Persistent ChromaDB + SentenceTransformer RAG service for Nexa AI."""

    def __init__(
        self,
        persist_dir: Path | str | None = None,
        collection_name: str = "nexa_rag_documents",
        embedding_model_name: str = DEFAULT_EMBEDDING_MODEL,
    ) -> None:
        self.persist_dir = Path(persist_dir) if persist_dir else _resolve_chroma_dir()
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name
        self.embedding_model_name = embedding_model_name
        self._embedder: SentenceTransformer | None = None
        self._client = chromadb.PersistentClient(path=str(self.persist_dir))
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    @property
    def embedder(self) -> SentenceTransformer:
        if self._embedder is None:
            self._embedder = SentenceTransformer(self.embedding_model_name)
        return self._embedder

    def _encode(self, texts: list[str]) -> list[list[float]]:
        vectors = self.embedder.encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [v.tolist() for v in vectors]

    def has_document(self, filename: str | None = None, file_hash: str | None = None) -> bool:
        if file_hash:
            res = self._collection.get(where={"file_hash": file_hash}, limit=1)
            if res and res.get("ids"):
                return True
        if filename:
            res = self._collection.get(where={"source": filename}, limit=1)
            if res and res.get("ids"):
                return True
        return False

    def index_document(
        self,
        file_bytes: bytes,
        filename: str,
        *,
        chunk_size: int = 500,
        chunk_overlap: int = 100,
        replace_existing: bool = False,
    ) -> dict[str, Any]:
        safe_name = Path(filename).name
        file_hash = hashlib.sha256(file_bytes).hexdigest()
        text, file_type, page_count = extract_text_from_bytes(file_bytes, safe_name)

        if self.has_document(filename=safe_name, file_hash=file_hash):
            if not replace_existing:
                return {
                    "indexed": False,
                    "skipped": True,
                    "filename": safe_name,
                    "message": f"'{safe_name}' is already indexed.",
                }
            self.delete_document(safe_name)

        chunks = chunk_text(
            text=text,
            filename=safe_name,
            file_hash=file_hash,
            file_type=file_type,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        embeddings = self._encode([c["text"] for c in chunks])
        self._collection.add(
            ids=[c["id"] for c in chunks],
            embeddings=embeddings,
            documents=[c["text"] for c in chunks],
            metadatas=[c["metadata"] for c in chunks],
        )
        return {
            "indexed": True,
            "skipped": False,
            "filename": safe_name,
            "file_type": file_type,
            "page_count": page_count,
            "chunks_added": len(chunks),
            "word_count": len(text.split()),
        }

    def list_documents(self) -> list[dict[str, Any]]:
        if self._collection.count() == 0:
            return []
        data = self._collection.get(include=["metadatas"])
        docs: dict[str, dict[str, Any]] = {}
        for meta in data.get("metadatas") or []:
            if not meta:
                continue
            src = str(meta.get("source", "unknown"))
            if src not in docs:
                docs[src] = {
                    "filename": src,
                    "file_type": meta.get("file_type", "txt"),
                    "chunk_count": 0,
                }
            docs[src]["chunk_count"] += 1
        return sorted(docs.values(), key=lambda d: d["filename"].lower())

    def delete_document(self, filename: str) -> int:
        existing = self._collection.get(where={"source": filename})
        ids = existing.get("ids", []) if existing else []
        if not ids:
            return 0
        self._collection.delete(ids=ids)
        return len(ids)

    def clear_all(self) -> None:
        self._client.delete_collection(name=self.collection_name)
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def search(
        self,
        query: str,
        top_k: int = 4,
        min_similarity: float = 0.15,
    ) -> list[IndexedChunk]:
        if not query or not query.strip():
            raise ValueError("Search query cannot be empty.")
        total = self._collection.count()
        if total == 0:
            return []

        q_emb = self._encode([query.strip()])[0]
        res = self._collection.query(
            query_embeddings=[q_emb],
            n_results=min(max(top_k, 1), total),
            include=["documents", "metadatas", "distances"],
        )
        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]

        chunks: list[IndexedChunk] = []
        for cid, txt, meta, dist in zip(ids, docs, metas, dists):
            sim = max(0.0, min(1.0, 1.0 - float(dist)))
            if sim < min_similarity:
                continue
            m = meta or {}
            chunks.append(
                IndexedChunk(
                    chunk_id=cid,
                    text=txt,
                    source=str(m.get("source", "unknown")),
                    chunk_index=int(m.get("chunk_index", 0)),
                    similarity=round(sim, 3),
                )
            )
        return chunks


_DEFAULT_RAG_SERVICE: NexaRAGService | None = None


def get_rag_service() -> NexaRAGService:
    global _DEFAULT_RAG_SERVICE
    if _DEFAULT_RAG_SERVICE is None:
        _DEFAULT_RAG_SERVICE = NexaRAGService()
    return _DEFAULT_RAG_SERVICE
