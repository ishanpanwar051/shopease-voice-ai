"""Tenant-isolated Knowledge Base & RAG indexing (Qdrant adapter + lightweight local fallback)."""

import hashlib
import io
import logging
import math
import re
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import KnowledgeDocument
from app.services import business_service

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 64
COLLECTION_NAME = "shopease_kb"
TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097f]{2,}")


def extract_text_from_upload(filename: str, raw_bytes: bytes) -> str:
    """Extract readable text from uploaded PDF or plain-text/Markdown files."""
    if filename.lower().endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(p.strip() for p in pages if p.strip()).strip()
    return raw_bytes.decode("utf-8", errors="ignore").strip()


def chunk_text(text: str, chunk_size: int = 550, overlap: int = 80) -> list[str]:
    """Split long knowledge documents into overlapping passages."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    chunks: list[str] = []
    start = 0
    step = max(100, chunk_size - overlap)
    while start < len(cleaned):
        piece = cleaned[start : start + chunk_size].strip()
        if piece:
            chunks.append(piece)
        start += step
    return chunks


def _hashed_embedding(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic lightweight hashed token embedding safe for 8GB RAM laptops."""
    vec = [0.0] * dim
    tokens = TOKEN_RE.findall(text.lower())
    if not tokens:
        return vec
    for tok in tokens:
        digest = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).hexdigest(), 16)
        idx = digest % dim
        sign = 1.0 if ((digest >> 8) & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


async def _try_qdrant_upsert(
    tenant_id: str, doc: KnowledgeDocument, chunks: list[str]
) -> bool:
    """Attempt indexing chunks into Qdrant when QDRANT_URL is configured."""
    settings = get_settings()
    if not settings.has_qdrant_config():
        return False
    try:
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, PointStruct, VectorParams

        client = QdrantClient(
            url=settings.qdrant_url.strip(),
            api_key=settings.qdrant_api_key.strip() or None,
            timeout=5.0,
        )
        collections = [c.name for c in client.get_collections().collections]
        if COLLECTION_NAME not in collections:
            client.create_collection(
                collection_name=COLLECTION_NAME,
                vectors_config=VectorParams(size=EMBEDDING_DIM, distance=Distance.COSINE),
            )
        points = [
            PointStruct(
                id=(doc.id * 1000) + idx,
                vector=_hashed_embedding(f"{doc.title} {chunk}"),
                payload={
                    "tenant_id": tenant_id,
                    "doc_id": doc.id,
                    "title": doc.title,
                    "doc_type": doc.doc_type,
                    "snippet": chunk,
                },
            )
            for idx, chunk in enumerate(chunks)
        ]
        if points:
            client.upsert(collection_name=COLLECTION_NAME, points=points)
        return True
    except Exception as exc:
        logger.warning("Qdrant upsert skipped (%s); using local DB search fallback.", exc)
        return False


async def ingest_knowledge_document(
    db: AsyncSession,
    tenant_id: str,
    title: str,
    doc_type: str,
    content_text: str,
    filename: str = "",
    actor_name: str = "system",
) -> tuple[bool, str, KnowledgeDocument | None]:
    """Store document text in SQL DB and index chunks into Qdrant when available."""
    cleaned = content_text.strip()
    if not cleaned:
        return False, "Uploaded document contains no extractable text.", None

    chunks = chunk_text(cleaned)
    doc = KnowledgeDocument(
        tenant_id=tenant_id,
        title=title.strip() or "Untitled Policy",
        doc_type=doc_type.strip() or "faq",
        filename=filename.strip(),
        content_text=cleaned,
        chunk_count=max(1, len(chunks)),
        vector_indexed=False,
    )
    db.add(doc)
    await db.flush()

    doc.vector_indexed = await _try_qdrant_upsert(tenant_id, doc, chunks)
    await business_service.record_audit_log(
        db,
        tenant_id=tenant_id,
        actor_name=actor_name,
        action="knowledge.uploaded",
        resource_type="knowledge_document",
        resource_id=str(doc.id),
    )
    await db.commit()
    await db.refresh(doc)
    backend = "Qdrant vector store" if doc.vector_indexed else "local semantic index"
    return True, f"Indexed '{doc.title}' ({doc.chunk_count} chunks) via {backend}.", doc


async def search_knowledge(
    db: AsyncSession,
    tenant_id: str,
    query: str,
    top_k: int = 3,
) -> dict[str, object]:
    """Retrieve relevant tenant knowledge passages with source citations."""
    settings = get_settings()
    q_clean = query.strip()
    if not q_clean:
        return {"backend": "none", "hits": []}

    q_vec = _hashed_embedding(q_clean)
    if settings.has_qdrant_config():
        try:
            from qdrant_client import QdrantClient
            from qdrant_client.models import FieldCondition, Filter, MatchValue

            client = QdrantClient(
                url=settings.qdrant_url.strip(),
                api_key=settings.qdrant_api_key.strip() or None,
                timeout=5.0,
            )
            results = client.query_points(
                collection_name=COLLECTION_NAME,
                query=q_vec,
                query_filter=Filter(
                    must=[FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id))]
                ),
                limit=top_k,
            ).points
            if results:
                return {
                    "backend": "qdrant",
                    "hits": [
                        {
                            "doc_id": r.payload.get("doc_id"),
                            "title": r.payload.get("title"),
                            "doc_type": r.payload.get("doc_type"),
                            "snippet": r.payload.get("snippet"),
                            "score": round(float(r.score), 3),
                        }
                        for r in results
                        if r.payload
                    ],
                }
        except Exception as exc:
            logger.warning("Qdrant search fell back to local DB index: %s", exc)

    res = await db.execute(
        select(KnowledgeDocument).where(KnowledgeDocument.tenant_id == tenant_id)
    )
    docs = list(res.scalars().all())
    query_terms = set(TOKEN_RE.findall(q_clean.lower()))
    scored: list[dict[str, object]] = []
    for doc in docs:
        for chunk in chunk_text(doc.content_text) or [doc.content_text]:
            hay = f"{doc.title} {chunk}".lower()
            cos = _cosine_similarity(q_vec, _hashed_embedding(hay))
            overlap = sum(1 for t in query_terms if t in hay) / max(1, len(query_terms))
            score = round((0.45 * max(0.0, cos)) + (0.55 * overlap), 3)
            if score > 0.08 or not query_terms:
                scored.append(
                    {
                        "doc_id": doc.id,
                        "title": doc.title,
                        "doc_type": doc.doc_type,
                        "snippet": chunk,
                        "score": score,
                    }
                )
    scored.sort(key=lambda item: float(item["score"]), reverse=True)
    return {"backend": "local-db-hybrid", "hits": scored[:top_k]}
