"""Hybrid Multilingual RAG service with BM25, Semantic Embeddings, RRF, Reranking, and Async Qdrant."""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import math
import re
import uuid
from collections import Counter
from typing import Sequence

import httpx
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import KnowledgeDocument
from app.services import business_service

logger = logging.getLogger("shopease.rag")

EMBEDDING_DIM = 128
COLLECTION_NAME = "shopease_kb"
TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097f]{2,}")
ALNUM_CODE_RE = re.compile(r"\b[A-Z]{2,}-\d{2,}|\b\d{2,}\b", re.IGNORECASE)

STOPWORDS: set[str] = {
    "the", "and", "for", "with", "that", "this", "your", "you", "are", "was", "were",
    "how", "what", "when", "why", "who", "can", "could", "will", "would", "should",
    "from", "into", "about", "after", "before", "not", "but", "all", "any", "have",
    "has", "had", "did", "does", "do", "hai", "hain", "ho", "kya", "kaise", "kab",
    "kyu", "kyon", "mere", "mera", "meri", "hum", "mein", "me", "ko", "ka", "ki",
    "ke", "se", "par", "pe", "bhi", "aur", "nahi", "nhi", "please", "pls", "tell",
    "mujhe", "hota", "hoti", "hote", "aate", "aata", "मिल", "है", "हैं", "में",
    "का", "की", "के", "को", "से", "क्या", "कैसे", "कब", "क्यों", "मुझे", "मेरा", "और",
}

# Canonical bilingual English / Hinglish / Devanagari Hindi concept mapping for offline/hybrid recall
BILINGUAL_SYNONYM_MAP: dict[str, str] = {
    # Refund / Money back
    "refund": "_c_refund",
    "refunds": "_c_refund",
    "wapas": "_c_refund",
    "waapas": "_c_refund",
    "vaapas": "_c_refund",
    "wapsi": "_c_refund",
    "waapsi": "_c_refund",
    "paise": "_c_refund",
    "paisa": "_c_refund",
    "money": "_c_refund",
    "reimburse": "_c_refund",
    "रिफंड": "_c_refund",
    "पैसे": "_c_refund",
    "पैसा": "_c_refund",
    "वापस": "_c_refund",
    "वापसी": "_c_refund",
    # Return / Exchange
    "return": "_c_return",
    "returns": "_c_return",
    "returning": "_c_return",
    "exchange": "_c_return",
    "replace": "_c_return",
    "replacement": "_c_return",
    "badal": "_c_return",
    "badalna": "_c_return",
    "pickup": "_c_return",
    "रिटर्न": "_c_return",
    "बदलना": "_c_return",
    "रिप्लेसमेंट": "_c_return",
    # Cancel
    "cancel": "_c_cancel",
    "cancelled": "_c_cancel",
    "cancellation": "_c_cancel",
    "radd": "_c_cancel",
    "rad": "_c_cancel",
    "रद्द": "_c_cancel",
    "कैंसल": "_c_cancel",
    # Delivery / Shipping / Fast
    "delivery": "_c_delivery",
    "deliver": "_c_delivery",
    "delivered": "_c_delivery",
    "shipping": "_c_delivery",
    "ship": "_c_delivery",
    "shipped": "_c_delivery",
    "dispatch": "_c_delivery",
    "dispatched": "_c_delivery",
    "courier": "_c_delivery",
    "express": "_c_delivery",
    "expedite": "_c_delivery",
    "expedited": "_c_delivery",
    "fast": "_c_delivery",
    "jaldi": "_c_delivery",
    "tezi": "_c_delivery",
    "pahunch": "_c_delivery",
    "pahunchega": "_c_delivery",
    "aaega": "_c_delivery",
    "aayega": "_c_delivery",
    "डिलीवरी": "_c_delivery",
    "शिपिंग": "_c_delivery",
    "कूरियर": "_c_delivery",
    "जल्दी": "_c_delivery",
    "पहुंच": "_c_delivery",
    # Tracking / Location / Delay
    "track": "_c_tracking",
    "tracking": "_c_tracking",
    "shipment": "_c_tracking",
    "location": "_c_tracking",
    "where": "_c_tracking",
    "kahan": "_c_tracking",
    "kaha": "_c_tracking",
    "kahaan": "_c_tracking",
    "kidhar": "_c_tracking",
    "delay": "_c_delay",
    "delayed": "_c_delay",
    "late": "_c_delay",
    "deri": "_c_delay",
    "der": "_c_delay",
    "ट्रैक": "_c_tracking",
    "ट्रैकिंग": "_c_tracking",
    "कहां": "_c_tracking",
    "कहाँ": "_c_tracking",
    "देरी": "_c_delay",
    "लेट": "_c_delay",
    # Warranty / Quality / Defect
    "warranty": "_c_warranty",
    "guarantee": "_c_warranty",
    "guarantees": "_c_warranty",
    "defective": "_c_warranty",
    "damaged": "_c_warranty",
    "broken": "_c_warranty",
    "toota": "_c_warranty",
    "tuta": "_c_warranty",
    "kharab": "_c_warranty",
    "खराब": "_c_warranty",
    "टूटा": "_c_warranty",
    "वारंटी": "_c_warranty",
    "गारंटी": "_c_warranty",
    "quality": "_c_warranty",
    # Time / SLA days
    "days": "_c_sla_days",
    "day": "_c_sla_days",
    "din": "_c_sla_days",
    "dino": "_c_sla_days",
    "दिन": "_c_sla_days",
    "दिनों": "_c_sla_days",
    "hours": "_c_sla_days",
    "ghante": "_c_sla_days",
    "ghanta": "_c_sla_days",
    "sla": "_c_sla_days",
    "window": "_c_sla_days",
    "policy": "_c_policy",
    "policies": "_c_policy",
    "niyam": "_c_policy",
    "नियम": "_c_policy",
    "पॉलिसी": "_c_policy",
    # Payment
    "payment": "_c_payment",
    "cod": "_c_payment",
    "upi": "_c_payment",
    "prepaid": "_c_payment",
    "card": "_c_payment",
    "भुगतान": "_c_payment",
}


def extract_text_from_upload(filename: str, raw_bytes: bytes) -> str:
    """Extract readable text from uploaded PDF or plain-text/Markdown files."""
    if filename.lower().endswith(".pdf"):
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(p.strip() for p in pages if p.strip()).strip()
    return raw_bytes.decode("utf-8", errors="ignore").strip()


async def extract_text_from_upload_async(filename: str, raw_bytes: bytes) -> str:
    """Offload CPU-bound PDF text extraction to a worker thread so the event loop stays responsive."""
    return await asyncio.to_thread(extract_text_from_upload, filename, raw_bytes)


def chunk_text(text: str, chunk_size: int = 550, overlap: int = 80) -> list[str]:
    """Split document text into overlapping chunks suitable for retrieval."""
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    step = max(1, chunk_size - overlap)
    while start < len(cleaned):
        piece = cleaned[start : start + chunk_size].strip()
        if piece:
            chunks.append(piece)
        start += step
    return chunks


def extract_bilingual_tokens(text: str, include_stopwords: bool = False) -> list[str]:
    """Tokenize English/Hinglish/Hindi text and expand with canonical bilingual concept tokens."""
    raw_tokens = TOKEN_RE.findall((text or "").lower())
    out: list[str] = []
    for tok in raw_tokens:
        if not include_stopwords and tok in STOPWORDS:
            continue
        out.append(tok)
        canonical = BILINGUAL_SYNONYM_MAP.get(tok)
        if canonical:
            out.append(canonical)
        # Light English stem normalization so e.g. 'returning'/'returns' help match 'return'
        elif len(tok) > 5 and tok.isascii():
            for suffix in ("ing", "ed", "es", "s"):
                if tok.endswith(suffix) and len(tok) - len(suffix) >= 3:
                    stem = tok[: -len(suffix)]
                    out.append(stem)
                    stem_canonical = BILINGUAL_SYNONYM_MAP.get(stem)
                    if stem_canonical:
                        out.append(stem_canonical)
                    break
    if not out and raw_tokens and not include_stopwords:
        return raw_tokens
    return out


def _multilingual_hashed_embedding(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic L2-normalized multilingual bag-of-concepts + char-trigram vector (8GB-RAM safe)."""
    vec = [0.0] * dim
    tokens = extract_bilingual_tokens(text, include_stopwords=False)
    for tok in tokens:
        weight = 2.2 if tok.startswith("_c_") else 1.5
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * weight

    normalized = re.sub(r"\s+", " ", (text or "").lower()).strip()
    if len(normalized) >= 3:
        for i in range(0, min(len(normalized) - 2, 700)):
            gram = normalized[i : i + 3]
            if " " in gram:
                continue
            digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "big") % dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * 0.35

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _hashed_embedding(text: str, dim: int = 64) -> list[float]:
    """Backward-compatible hashed embedding wrapper."""
    return _multilingual_hashed_embedding(text, dim=dim)


def _cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


async def _gemini_embed_batch(texts: list[str], api_key: str) -> tuple[list[list[float]], str]:
    """Fetch semantic embeddings from Gemini embedding models using header auth."""
    headers = {"x-goog-api-key": api_key}
    models = ("gemini-embedding-001", "text-embedding-004")
    last_err: Exception | None = None
    async with httpx.AsyncClient(timeout=8.0) as client:
        for model_name in models:
            vectors: list[list[float]] = []
            try:
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{model_name}:batchEmbedContents"
                )
                for start in range(0, len(texts), 64):
                    batch = texts[start : start + 64]
                    payload = {
                        "requests": [
                            {
                                "model": f"models/{model_name}",
                                "content": {"parts": [{"text": item[:4000]}]},
                            }
                            for item in batch
                        ]
                    }
                    resp = await client.post(url, headers=headers, json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                    for emb in data.get("embeddings", []):
                        values = emb.get("values") or []
                        if not values:
                            raise ValueError("Empty Gemini embedding values")
                        vectors.append([float(x) for x in values])
                if len(vectors) == len(texts):
                    return vectors, f"gemini:{model_name}"
            except httpx.HTTPStatusError as exc:
                last_err = RuntimeError(f"Gemini embedding {model_name} HTTP {exc.response.status_code}")
            except Exception as exc:
                last_err = exc
    raise last_err or RuntimeError("Gemini embedding batch failed")


async def _openai_embed_batch(texts: list[str], api_key: str) -> list[list[float]]:
    """Fetch semantic embeddings from OpenAI text-embedding-3-small."""
    url = "https://api.openai.com/v1/embeddings"
    headers = {"Authorization": f"Bearer {api_key}"}
    vectors: list[list[float]] = []
    async with httpx.AsyncClient(timeout=8.0) as client:
        for start in range(0, len(texts), 64):
            batch = [t[:4000] for t in texts[start : start + 64]]
            resp = await client.post(
                url,
                headers=headers,
                json={"model": "text-embedding-3-small", "input": batch},
            )
            resp.raise_for_status()
            data = resp.json()
            items = sorted(data.get("data", []), key=lambda item: int(item.get("index", 0)))
            for item in items:
                emb = item.get("embedding") or []
                if not emb:
                    raise ValueError("Empty OpenAI embedding values")
                vectors.append([float(x) for x in emb])
    if len(vectors) != len(texts):
        raise ValueError("OpenAI embedding batch count mismatch")
    return vectors


async def embed_texts(texts: list[str]) -> tuple[list[list[float]], str]:
    """Generate semantic vectors via configured provider with offline bilingual hash fallback."""
    if not texts:
        return [], "local-multilingual-hash"
    settings = get_settings()
    prefer_openai = settings.llm_provider.lower() == "openai"

    providers: list[tuple[str, str]] = []
    if prefer_openai and settings.openai_api_key.strip():
        providers.append(("openai", settings.openai_api_key.strip()))
    if settings.gemini_api_key.strip():
        providers.append(("gemini", settings.gemini_api_key.strip()))
    if not prefer_openai and settings.openai_api_key.strip():
        providers.append(("openai", settings.openai_api_key.strip()))

    for name, key in providers:
        try:
            if name == "gemini":
                return await _gemini_embed_batch(texts, key)
            return await _openai_embed_batch(texts, key), "openai:text-embedding-3-small"
        except Exception as exc:
            logger.warning("Embedding provider %s failed, falling back: %s", name, exc)

    return [_multilingual_hashed_embedding(t) for t in texts], "local-multilingual-hash"


def _point_uuid(tenant_id: str, doc_id: int, chunk_idx: int) -> str:
    """Return a deterministic collision-free UUIDv5 point identifier for Qdrant."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"shopease:{tenant_id}:{doc_id}:{chunk_idx}"))


def _collection_name_for_dim(dim: int) -> str:
    """Keep default COLLECTION_NAME for 128-dim and dimension-suffixed collections for external embeddings."""
    return COLLECTION_NAME if dim == EMBEDDING_DIM else f"{COLLECTION_NAME}_{dim}"


async def _try_qdrant_upsert(
    tenant_id: str, doc: KnowledgeDocument, chunks: list[str]
) -> bool:
    settings = get_settings()
    if not settings.has_qdrant_config():
        return False
    client = None
    try:
        from qdrant_client import AsyncQdrantClient
        from qdrant_client.models import Distance, PointStruct, VectorParams

        payload_texts = [f"{doc.title}\n{chunk}" for chunk in chunks]
        vectors, embed_provider = await embed_texts(payload_texts)
        if not vectors:
            return False
        dim = len(vectors[0])
        collection_name = _collection_name_for_dim(dim)

        client = AsyncQdrantClient(
            url=settings.qdrant_url.strip(),
            api_key=settings.qdrant_api_key.strip() or None,
            timeout=5.0,
        )
        collections_resp = await client.get_collections()
        collections = {c.name for c in collections_resp.collections}
        if collection_name not in collections:
            await client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
            )
        points = [
            PointStruct(
                id=_point_uuid(tenant_id, doc.id, idx),
                vector=vec,
                payload={
                    "tenant_id": tenant_id,
                    "doc_id": doc.id,
                    "title": doc.title,
                    "doc_type": doc.doc_type,
                    "chunk_idx": idx,
                    "snippet": chunk,
                    "embedding_provider": embed_provider,
                },
            )
            for idx, (chunk, vec) in enumerate(zip(chunks, vectors))
        ]
        if points:
            await client.upsert(collection_name=collection_name, points=points)
        return True
    except Exception as exc:
        logger.warning("Qdrant upsert failed cleanly (SQL fallback intact): %s", exc)
        return False
    finally:
        if client is not None:
            try:
                await client.close()
            except Exception:
                pass


async def delete_knowledge_vectors(tenant_id: str, doc_id: int) -> bool:
    """Purge tenant document vectors from Qdrant collections when a KB document is deleted."""
    settings = get_settings()
    if not settings.has_qdrant_config():
        return False
    client = None
    deleted = False
    try:
        from qdrant_client import AsyncQdrantClient
        from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue

        client = AsyncQdrantClient(
            url=settings.qdrant_url.strip(),
            api_key=settings.qdrant_api_key.strip() or None,
            timeout=5.0,
        )
        collections_resp = await client.get_collections()
        target_filter = Filter(
            must=[
                FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id)),
                FieldCondition(key="doc_id", match=MatchValue(value=doc_id)),
            ]
        )
        for col in collections_resp.collections:
            if col.name == COLLECTION_NAME or col.name.startswith(f"{COLLECTION_NAME}_"):
                await client.delete(
                    collection_name=col.name,
                    points_selector=FilterSelector(filter=target_filter),
                )
                deleted = True
        return deleted
    except Exception as exc:
        logger.warning("Qdrant vector cleanup failed for doc %s: %s", doc_id, exc)
        return False
    finally:
        if client is not None:
            try:
                await client.close()
            except Exception:
                pass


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
    section_word = "section" if doc.chunk_count == 1 else "sections"
    return True, f"Added '{doc.title}' ({doc.chunk_count} searchable {section_word}) to Help Center.", doc


def _bm25_scores(
    query_tokens: list[str],
    doc_token_lists: list[list[str]],
    k1: float = 1.5,
    b: float = 0.75,
) -> list[float]:
    """Compute Okapi BM25 scores over tokenized chunks."""
    num_docs = len(doc_token_lists)
    if num_docs == 0 or not query_tokens:
        return [0.0] * num_docs

    avgdl = sum(len(dt) for dt in doc_token_lists) / max(1, num_docs)
    avgdl = max(avgdl, 1.0)

    unique_q = list(dict.fromkeys(query_tokens))
    df: dict[str, int] = {term: 0 for term in unique_q}
    doc_counters: list[Counter[str]] = []
    for dt in doc_token_lists:
        cnt = Counter(dt)
        doc_counters.append(cnt)
        for term in unique_q:
            if cnt.get(term, 0) > 0:
                df[term] += 1

    scores: list[float] = []
    for dt, cnt in zip(doc_token_lists, doc_counters):
        dl = max(1, len(dt))
        doc_score = 0.0
        for term in unique_q:
            freq = cnt.get(term, 0)
            if freq == 0:
                continue
            idf = math.log(1.0 + (num_docs - df[term] + 0.5) / (df[term] + 0.5))
            denom = freq + k1 * (1.0 - b + b * (dl / avgdl))
            doc_score += idf * ((freq * (k1 + 1.0)) / max(1e-9, denom))
        scores.append(doc_score)
    return scores


def _rerank_score(
    query_clean: str,
    query_tokens: list[str],
    title: str,
    chunk: str,
    chunk_tokens_set: set[str],
) -> float:
    """Lightweight cross-signal reranker favoring exact phrases, SKU codes, titles, and coverage."""
    q_low = query_clean.lower().strip()
    hay = f"{title} {chunk}".lower()
    title_tokens = set(extract_bilingual_tokens(title, include_stopwords=False))
    unique_q = set(query_tokens)

    bonus = 0.0
    if len(q_low) >= 6 and q_low in hay:
        bonus += 0.35

    # Boost exact alphanumeric identifiers/numbers (e.g. "SKU-7749", "48 hours", "7 days")
    code_hits = [m.lower() for m in ALNUM_CODE_RE.findall(query_clean)]
    if code_hits:
        matched_codes = sum(1 for code in code_hits if code in hay)
        bonus += 0.28 * (matched_codes / len(code_hits))

    if unique_q:
        overlap_ratio = len(unique_q & chunk_tokens_set) / len(unique_q)
        title_ratio = len(unique_q & title_tokens) / len(unique_q)
        bonus += 0.38 * overlap_ratio + 0.22 * title_ratio

    return min(1.0, bonus)


async def _try_qdrant_search(
    tenant_id: str,
    q_clean: str,
    top_k: int,
) -> tuple[dict[tuple[int, str], float], str]:
    """Query Qdrant vector store with tenant filter and return similarity map by (doc_id, snippet)."""
    settings = get_settings()
    if not settings.has_qdrant_config():
        return {}, ""
    client = None
    try:
        from qdrant_client import AsyncQdrantClient
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        q_vecs, embed_provider = await embed_texts([q_clean])
        if not q_vecs:
            return {}, ""
        q_vec = q_vecs[0]
        collection_name = _collection_name_for_dim(len(q_vec))

        client = AsyncQdrantClient(
            url=settings.qdrant_url.strip(),
            api_key=settings.qdrant_api_key.strip() or None,
            timeout=5.0,
        )
        collections_resp = await client.get_collections()
        collections = {c.name for c in collections_resp.collections}
        if collection_name not in collections:
            return {}, ""

        tenant_filter = Filter(
            must=[FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id))]
        )
        response = await client.query_points(
            collection_name=collection_name,
            query=q_vec,
            query_filter=tenant_filter,
            limit=max(top_k * 5, 15),
            with_payload=True,
        )
        sim_map: dict[tuple[int, str], float] = {}
        for point in getattr(response, "points", []) or []:
            payload = point.payload or {}
            doc_id = int(payload.get("doc_id") or 0)
            snippet = str(payload.get("snippet") or "")
            if doc_id and snippet:
                sim_map[(doc_id, snippet)] = max(0.0, float(point.score or 0.0))
        return sim_map, embed_provider
    except Exception as exc:
        logger.warning("Qdrant search failed cleanly (using hybrid SQL fallback): %s", exc)
        return {}, ""
    finally:
        if client is not None:
            try:
                await client.close()
            except Exception:
                pass


async def search_knowledge(
    db: AsyncSession,
    tenant_id: str,
    query: str,
    top_k: int = 3,
) -> dict[str, object]:
    """Retrieve KB hits using Hybrid BM25 + Semantic Vectors + RRF + Multilingual Reranker."""
    q_clean = query.strip()
    if not q_clean:
        return {"backend": "empty-query", "embedding_provider": "none", "reranked": False, "hits": []}

    qdrant_sims, qdrant_provider = await _try_qdrant_search(tenant_id, q_clean, top_k=top_k)

    res = await db.execute(
        select(KnowledgeDocument).where(KnowledgeDocument.tenant_id == tenant_id)
    )
    docs = list(res.scalars().all())
    if not docs and not qdrant_sims:
        return {"backend": "empty-kb", "embedding_provider": "none", "reranked": False, "hits": []}

    candidates: list[dict[str, object]] = []
    for doc in docs:
        for chunk in chunk_text(doc.content_text) or [doc.content_text]:
            candidates.append(
                {
                    "doc_id": doc.id,
                    "title": doc.title,
                    "doc_type": doc.doc_type,
                    "snippet": chunk,
                    "text_for_index": f"{doc.title} {chunk}",
                }
            )

    if not candidates:
        return {"backend": "empty-kb", "embedding_provider": "none", "reranked": False, "hits": []}

    query_tokens = extract_bilingual_tokens(q_clean, include_stopwords=False)
    doc_token_lists = [
        extract_bilingual_tokens(str(c["text_for_index"]), include_stopwords=False)
        for c in candidates
    ]

    bm25_raw = _bm25_scores(query_tokens, doc_token_lists)
    max_bm25 = max(bm25_raw) if bm25_raw else 0.0
    bm25_norm = [s / max_bm25 if max_bm25 > 0 else 0.0 for s in bm25_raw]

    # Dense semantic similarity: use Qdrant scores if available, else compute embeddings on candidate pool
    embed_provider = qdrant_provider or "local-multilingual-hash"
    vector_scores = [0.0] * len(candidates)
    if qdrant_sims:
        for idx, cand in enumerate(candidates):
            key = (int(cand["doc_id"]), str(cand["snippet"]))
            vector_scores[idx] = qdrant_sims.get(key, 0.0)
        # Fill remaining non-qdrant items with local multilingual dense vector cosine
        local_q = _multilingual_hashed_embedding(q_clean)
        for idx, cand in enumerate(candidates):
            if vector_scores[idx] == 0.0:
                vector_scores[idx] = max(
                    0.0,
                    _cosine_similarity(
                        local_q,
                        _multilingual_hashed_embedding(str(cand["text_for_index"])),
                    ),
                )
    else:
        # When remote API keys exist, embed only top pre-filtered pool to minimize latency and API cost
        pool_limit = min(len(candidates), max(24, top_k * 8))
        pre_order = sorted(range(len(candidates)), key=lambda i: bm25_norm[i], reverse=True)
        pool_indices = pre_order[:pool_limit]
        texts_to_embed = [q_clean] + [str(candidates[i]["text_for_index"]) for i in pool_indices]
        vecs, embed_provider = await embed_texts(texts_to_embed)
        q_vec = vecs[0]
        for pos, cand_idx in enumerate(pool_indices, start=1):
            vector_scores[cand_idx] = max(0.0, _cosine_similarity(q_vec, vecs[pos]))

    # Reciprocal Rank Fusion (BM25 rank + Vector rank)
    bm25_order = sorted(range(len(candidates)), key=lambda i: bm25_raw[i], reverse=True)
    vec_order = sorted(range(len(candidates)), key=lambda i: vector_scores[i], reverse=True)
    bm25_rank = {idx: r + 1 for r, idx in enumerate(bm25_order)}
    vec_rank = {idx: r + 1 for r, idx in enumerate(vec_order)}

    rrf_k = 60.0
    max_possible_rrf = 2.0 / (rrf_k + 1.0)

    scored: list[dict[str, object]] = []
    for idx, cand in enumerate(candidates):
        b_norm = bm25_norm[idx]
        v_score = vector_scores[idx]
        rerank = _rerank_score(
            query_clean=q_clean,
            query_tokens=query_tokens,
            title=str(cand["title"]),
            chunk=str(cand["snippet"]),
            chunk_tokens_set=set(doc_token_lists[idx]),
        )
        rrf_raw = (1.0 / (rrf_k + bm25_rank[idx])) + (1.0 / (rrf_k + vec_rank[idx]))
        rrf_norm = rrf_raw / max_possible_rrf
        combined = round((0.35 * rrf_norm) + (0.30 * b_norm) + (0.15 * v_score) + (0.20 * rerank), 3)

        if b_norm > 0.0 or v_score > 0.14 or rerank >= 0.25 or not query_tokens:
            scored.append(
                {
                    "doc_id": cand["doc_id"],
                    "title": cand["title"],
                    "doc_type": cand["doc_type"],
                    "snippet": cand["snippet"],
                    "score": combined,
                    "bm25_score": round(b_norm, 3),
                    "vector_score": round(v_score, 3),
                    "rerank_score": round(rerank, 3),
                }
            )

    scored.sort(key=lambda item: float(item["score"]), reverse=True)
    backend_label = "qdrant-hybrid-rrf-rerank" if qdrant_sims else "hybrid-bm25-rrf-rerank"
    return {
        "backend": backend_label,
        "embedding_provider": embed_provider,
        "reranked": True,
        "hits": scored[:top_k],
    }
