"""Advanced RAG evaluation comparing retrieval configurations with IR + grounding metrics."""

from __future__ import annotations

import json
import math
import re
import sys
import tempfile
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

ROOT_DIR = Path(__file__).resolve().parents[3]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.db.models import Base, KnowledgeDocument, RAGEvalRun, Tenant  # noqa: E402
from app.ml.config import DATASETS_DIR  # noqa: E402
from app.ml.monitoring.mlflow_tracker import start_mlflow_run  # noqa: E402
from app.services import rag_service  # noqa: E402

CONFIG_NAMES = ("bm25_only", "vector_only", "hybrid_rrf", "hybrid_rrf_rerank")
_NUM_RE = re.compile(r"\b\d+(?:-\d+)?\b")


def compute_ndcg_at_k(ranked_titles: list[str], relevant_titles: set[str], k: int) -> float:
    """Compute Normalized Discounted Cumulative Gain (binary relevance) at K."""
    if not relevant_titles or k <= 0:
        return 0.0
    dcg = 0.0
    for i, title in enumerate(ranked_titles[:k]):
        if title in relevant_titles:
            dcg += 1.0 / math.log2(i + 2)
    ideal_hits = min(len(relevant_titles), k)
    idcg = sum(1.0 / math.log2(i + 2) for i in range(ideal_hits))
    return round(dcg / idcg, 4) if idcg > 0 else 0.0


def compute_context_precision(ranked_titles: list[str], relevant_titles: set[str], k: int) -> float:
    """Average Precision@K focusing on whether relevant passages appear near the top."""
    hits = 0
    prec_sum = 0.0
    for i, title in enumerate(ranked_titles[:k], start=1):
        if title in relevant_titles:
            hits += 1
            prec_sum += hits / i
    return round(prec_sum / hits, 4) if hits > 0 else 0.0


def compute_faithfulness_and_hallucination(answer: str, context_text: str) -> tuple[float, float]:
    """
    Deterministic lexical/entity grounding score (offline RAGAS-style approximation).
    Measures fraction of reference answer tokens & numbers supported by retrieved context.
    Returns (faithfulness, hallucination_risk).
    """
    ans_tokens = set(rag_service.extract_bilingual_tokens(answer, include_stopwords=False))
    ctx_tokens = set(rag_service.extract_bilingual_tokens(context_text, include_stopwords=False))
    if not ans_tokens:
        return 0.0, 1.0
    token_cov = len(ans_tokens & ctx_tokens) / len(ans_tokens)
    ans_nums = set(_NUM_RE.findall(answer))
    ctx_nums = set(_NUM_RE.findall(context_text))
    num_cov = (len(ans_nums & ctx_nums) / len(ans_nums)) if ans_nums else 1.0
    faith = round(0.75 * token_cov + 0.25 * num_cov, 4)
    risk = round(max(0.0, 1.0 - faith), 4)
    return faith, risk


def compute_answer_relevancy(query: str, answer: str, context_text: str) -> float:
    """Overlap + bilingual concept cosine proxy measuring query-to-retrieved-answer relevancy."""
    q_vec = rag_service._multilingual_hashed_embedding(query)
    a_vec = rag_service._multilingual_hashed_embedding(f"{answer} {context_text[:280]}")
    return round(max(0.0, min(1.0, rag_service._cosine_similarity(q_vec, a_vec))), 4)


def retrieve_with_config(
    docs: list[KnowledgeDocument],
    query: str,
    config_name: str,
    top_k: int = 3,
) -> list[dict[str, object]]:
    """Run controlled ablation retrieval across the 4 exact pipeline configurations."""
    candidates: list[dict[str, object]] = []
    for doc in docs:
        for chunk in rag_service.chunk_text(doc.content_text) or [doc.content_text]:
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
        return []

    query_tokens = rag_service.extract_bilingual_tokens(query, include_stopwords=False)
    doc_token_lists = [
        rag_service.extract_bilingual_tokens(str(c["text_for_index"]), include_stopwords=False)
        for c in candidates
    ]
    bm25_raw = rag_service._bm25_scores(query_tokens, doc_token_lists)
    max_bm25 = max(bm25_raw) if bm25_raw else 0.0
    bm25_norm = [s / max_bm25 if max_bm25 > 0 else 0.0 for s in bm25_raw]

    q_vec = rag_service._multilingual_hashed_embedding(query)
    vec_scores = [
        max(0.0, rag_service._cosine_similarity(q_vec, rag_service._multilingual_hashed_embedding(str(c["text_for_index"]))))
        for c in candidates
    ]

    bm25_order = sorted(range(len(candidates)), key=lambda i: bm25_raw[i], reverse=True)
    vec_order = sorted(range(len(candidates)), key=lambda i: vec_scores[i], reverse=True)
    bm25_rank = {idx: r + 1 for r, idx in enumerate(bm25_order)}
    vec_rank = {idx: r + 1 for r, idx in enumerate(vec_order)}
    rrf_k = 60.0
    max_rrf = 2.0 / (rrf_k + 1.0)

    scored: list[dict[str, object]] = []
    for idx, cand in enumerate(candidates):
        b_s = bm25_norm[idx]
        v_s = vec_scores[idx]
        rrf = ((1.0 / (rrf_k + bm25_rank[idx])) + (1.0 / (rrf_k + vec_rank[idx]))) / max_rrf
        rerank = rag_service._rerank_score(
            query_clean=query,
            query_tokens=query_tokens,
            title=str(cand["title"]),
            chunk=str(cand["snippet"]),
            chunk_tokens_set=set(doc_token_lists[idx]),
        )
        if config_name == "bm25_only":
            final = b_s
        elif config_name == "vector_only":
            final = v_s
        elif config_name == "hybrid_rrf":
            final = 0.50 * rrf + 0.30 * b_s + 0.20 * v_s
        else:
            final = 0.35 * rrf + 0.30 * b_s + 0.15 * v_s + 0.20 * rerank

        scored.append({**cand, "score": round(final, 4)})

    scored.sort(key=lambda item: float(item["score"]), reverse=True)
    return scored[:top_k]


async def run_rag_evaluation_suite(
    persist_db: AsyncSession | None = None,
    dataset_path: Path | None = None,
    top_k: int = 3,
    configs: tuple[str, ...] = CONFIG_NAMES,
    log_mlflow: bool = True,
) -> list[dict[str, object]]:
    """Run controlled multi-config RAG evaluation on rag_eval_v2.json and optionally persist history."""
    path = dataset_path or (DATASETS_DIR / "rag_eval_v2.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    dataset_ver = str(payload.get("dataset_version", "rag_eval_v2"))
    cases = list(payload.get("cases", []))
    raw_docs = list(payload.get("docs", []))

    results: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_file = Path(tmpdir) / "rag_eval_isolated.db"
        engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", future=True)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as eval_db:
                tid = "tenant-rag-eval-v2"
                eval_db.add(Tenant(id=tid, name="RAG Eval Store", slug="rag-eval-v2", plan="starter"))
                await eval_db.flush()
                doc_objs: list[KnowledgeDocument] = []
                for d in raw_docs:
                    doc = KnowledgeDocument(
                        tenant_id=tid,
                        title=str(d["title"]),
                        doc_type=str(d["doc_type"]),
                        content_text=str(d["content_text"]),
                        chunk_count=max(1, len(rag_service.chunk_text(str(d["content_text"])))),
                    )
                    eval_db.add(doc)
                    doc_objs.append(doc)
                await eval_db.commit()

            for cfg_name in configs:
                prec_list, rec_list, mrr_list, ndcg_list = [], [], [], []
                cprec_list, crec_list, faith_list, rel_list, hall_list = [], [], [], [], []
                failures: list[dict[str, object]] = []
                per_case: list[dict[str, object]] = []

                for case in cases:
                    query = str(case["query"])
                    relevant = set(str(t) for t in case["relevant_titles"])
                    ref_answer = str(case["reference_answer"])
                    hits = retrieve_with_config(doc_objs, query, cfg_name, top_k=top_k)
                    titles = [str(h["title"]) for h in hits]
                    ctx_text = " ".join(str(h["snippet"]) for h in hits)

                    unique_top_hits = len(set(titles[:top_k]) & relevant)
                    p_at_k = unique_top_hits / max(1, top_k)
                    r_at_k = unique_top_hits / max(1, len(relevant))
                    rank = next((i + 1 for i, t in enumerate(titles) if t in relevant), None)
                    rr = (1.0 / rank) if rank else 0.0
                    ndcg = compute_ndcg_at_k(titles, relevant, top_k)
                    c_prec = compute_context_precision(titles, relevant, top_k)
                    faith, hall_risk = compute_faithfulness_and_hallucination(ref_answer, ctx_text)
                    c_rec = faith  # offline proxy: reference fact coverage in retrieved context
                    ans_rel = compute_answer_relevancy(query, ref_answer, ctx_text)

                    prec_list.append(p_at_k)
                    rec_list.append(r_at_k)
                    mrr_list.append(rr)
                    ndcg_list.append(ndcg)
                    cprec_list.append(c_prec)
                    crec_list.append(c_rec)
                    faith_list.append(faith)
                    rel_list.append(ans_rel)
                    hall_list.append(hall_risk)

                    row_item = {
                        "case_id": case["case_id"],
                        "query": query,
                        "language": case["language"],
                        "expected": list(relevant),
                        "top_hits": titles,
                        "rank": rank,
                        "recall_at_k": round(r_at_k, 3),
                        "ndcg_at_k": ndcg,
                        "faithfulness": faith,
                        "hallucination_risk": hall_risk,
                    }
                    per_case.append(row_item)
                    if rank != 1 or hall_risk >= 0.45:
                        failures.append(row_item)

                n = max(1, len(cases))
                summary: dict[str, object] = {
                    "run_name": f"{dataset_ver}_{cfg_name}",
                    "config_name": cfg_name,
                    "dataset_version": dataset_ver,
                    "num_cases": len(cases),
                    "precision_at_k": round(sum(prec_list) / n, 4),
                    "recall_at_k": round(sum(rec_list) / n, 4),
                    "mrr": round(sum(mrr_list) / n, 4),
                    "ndcg_at_k": round(sum(ndcg_list) / n, 4),
                    "context_precision": round(sum(cprec_list) / n, 4),
                    "context_recall": round(sum(crec_list) / n, 4),
                    "faithfulness": round(sum(faith_list) / n, 4),
                    "answer_relevancy": round(sum(rel_list) / n, 4),
                    "hallucination_risk_rate": round(sum(1 for h in hall_list if h >= 0.45) / n, 4),
                    "failures": failures,
                    "per_case": per_case,
                    "evaluation_mode": "offline_deterministic_ragas_proxy",
                }

                if log_mlflow:
                    with start_mlflow_run(
                        experiment_name="shopease_rag_evaluation",
                        run_name=f"rag_{cfg_name}",
                        params={"config_name": cfg_name, "dataset_version": dataset_ver, "top_k": top_k},
                        metrics={
                            "precision_at_k": float(summary["precision_at_k"]),
                            "recall_at_k": float(summary["recall_at_k"]),
                            "mrr": float(summary["mrr"]),
                            "ndcg_at_k": float(summary["ndcg_at_k"]),
                            "context_precision": float(summary["context_precision"]),
                            "context_recall": float(summary["context_recall"]),
                            "faithfulness": float(summary["faithfulness"]),
                            "answer_relevancy": float(summary["answer_relevancy"]),
                            "hallucination_risk_rate": float(summary["hallucination_risk_rate"]),
                        },
                        tags={"dataset_source": "curated_eval_only"},
                    ) as run_id:
                        summary["mlflow_run_id"] = run_id
                else:
                    summary["mlflow_run_id"] = ""

                if persist_db is not None:
                    persist_db.add(
                        RAGEvalRun(
                            run_name=str(summary["run_name"]),
                            config_name=cfg_name,
                            dataset_version=dataset_ver,
                            num_cases=len(cases),
                            precision_at_k=float(summary["precision_at_k"]),
                            recall_at_k=float(summary["recall_at_k"]),
                            mrr=float(summary["mrr"]),
                            ndcg_at_k=float(summary["ndcg_at_k"]),
                            context_precision=float(summary["context_precision"]),
                            context_recall=float(summary["context_recall"]),
                            faithfulness=float(summary["faithfulness"]),
                            answer_relevancy=float(summary["answer_relevancy"]),
                            hallucination_risk_rate=float(summary["hallucination_risk_rate"]),
                            failures_json=json.dumps(failures, ensure_ascii=False),
                            per_case_json=json.dumps(per_case, ensure_ascii=False),
                        )
                    )
                    await persist_db.commit()

                results.append(summary)
        finally:
            await engine.dispose()
    return results


if __name__ == "__main__":
    import asyncio

    out = asyncio.run(run_rag_evaluation_suite())
    compact = [{k: v for k, v in r.items() if k != "per_case"} for r in out]
    print(json.dumps(compact, indent=2, ensure_ascii=False))
