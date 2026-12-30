"""Offline bilingual RAG and Multi-Agent evaluation harness for ShopEase (no paid keys required)."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.agents.graph import VoiceAgentOrchestrator  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db.models import Base, DEFAULT_TENANT_ID  # noqa: E402
from app.db.seed import seed_initial_data  # noqa: E402
from app.services import rag_service  # noqa: E402


INTENT_CASES = [
    # English
    ("Where is my order ORD-1001 right now?", "+919876543210", "en-IN", "delivery_agent", "ord-1001"),
    ("My order ORD-1001 has not arrived yet and is delayed.", "+919876543210", "en-IN", "delivery_agent", "tkt-"),
    ("Can ORD-1001 arrive in 2 days instead? Expedite delivery.", "+919876543210", "en-IN", "delivery_agent", "expedited"),
    ("Check payment status of order ORD-1002.", "+919876543210", "en-IN", "order_management", "ord-1002"),
    ("Is SonicPods wireless earbuds good quality? Tell me about reviews.", "+919876543210", "en-IN", "product_info", "sonicpods"),
    ("I want to return ORD-1003 because the cable is damaged.", "+919900112233", "en-IN", "refund_agent", "ord-1003"),
    ("Transfer me to a human supervisor right now.", "+919876543210", "en-IN", "human_handoff", "escalation"),
    ("What is your refund and return policy?", "+919876543210", "en-IN", "customer_support", "return"),
    # Hinglish
    ("Mera order ORD-1001 abhi kahan pahuncha hai?", "+919876543210", "hi-IN", "delivery_agent", "ord-1001"),
    ("Kya mera order ORD-1001 jaldi delivery ho sakta hai?", "+919876543210", "hi-IN", "delivery_agent", "expedited"),
    ("Mujhe apna order ORD-1003 return karna hai aur paise wapas chahiye.", "+919900112233", "hi-IN", "refund_agent", "ord-1003"),
    ("SonicPods earbuds kaisa product hai aur reviews kaise hain?", "+919876543210", "hi-IN", "product_info", "sonicpods"),
    ("Mujhe kisi human agent se baat karni hai please.", "+919876543210", "hi-IN", "human_handoff", "escalation"),
    # Devanagari Hindi
    ("मेरा ऑर्डर ORD-1001 अभी कहाँ है और कब तक पहुंचेगा?", "+919876543210", "hi-IN", "delivery_agent", "ord-1001"),
    ("मुझे अपने ऑर्डर ORD-1003 का रिफंड चाहिए।", "+919900112233", "hi-IN", "refund_agent", "ord-1003"),
]

RAG_EVAL_DOCS = [
    (
        "Return and Refund Policy",
        "policy",
        "ShopEase accepts returns within 7 days of delivery for unused items with original packaging. "
        "Refunds are processed back to the original UPI or card payment method within 5 business days.",
    ),
    (
        "Express Shipping and Delay SLA",
        "shipping",
        "Standard shipping takes 3 to 5 business days. Expedited express dispatch within 24 hours is only "
        "available for prepaid metro pin codes before carrier pickup. Delays over 48 hours qualify for a priority ticket.",
    ),
    (
        "Hardware Warranty and Damaged Item Guide",
        "warranty",
        "Audio products like SKU-7749 SonicPods include a 12-month manufacturer hardware warranty. "
        "If an item arrives physically damaged or broken, upload a photo within 48 hours for free replacement.",
    ),
    (
        "Order Cancellation Terms",
        "policy",
        "Orders can be cancelled free of charge before shipment dispatch. Once the courier picks up the parcel, "
        "please refuse delivery at the doorstep or initiate a return request.",
    ),
]

RAG_CASES = [
    ("How many days do refunds take back to UPI?", "Return and Refund Policy"),
    ("paise wapas kitne din me aate hai?", "Return and Refund Policy"),
    ("वापसी और रिफंड की पॉलिसी क्या है?", "Return and Refund Policy"),
    ("Can expedited express shipping happen after courier pickup?", "Express Shipping and Delay SLA"),
    ("डिलीवरी में देरी होने पर क्या होता है?", "Express Shipping and Delay SLA"),
    ("SKU-7749 hardware warranty or damaged product", "Hardware Warranty and Damaged Item Guide"),
    ("toota saman mila hai replacement warranty kitni hai", "Hardware Warranty and Damaged Item Guide"),
    ("When can I cancel my order before dispatch?", "Order Cancellation Terms"),
]


async def run_evaluation(live: bool = False) -> dict[str, object]:
    settings = get_settings()
    orig_keys = (settings.gemini_api_key, settings.openai_api_key, settings.qdrant_url)
    if not live:
        settings.gemini_api_key = ""
        settings.openai_api_key = ""
        settings.qdrant_url = ""
    try:
        return await _run_evaluation_inner()
    finally:
        settings.gemini_api_key, settings.openai_api_key, settings.qdrant_url = orig_keys


async def _run_evaluation_inner() -> dict[str, object]:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_file = Path(tmpdir) / "eval.db"
        engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", future=True)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
            async with SessionLocal() as db:
                await seed_initial_data(db)

                # Ingest clean bilingual eval KB documents into isolated RAG eval tenant
                from app.db.models import Tenant

                rag_tenant = "tenant-eval-rag"
                db.add(Tenant(id=rag_tenant, name="Eval RAG Store", slug="eval-rag-store", plan="pro"))
                await db.flush()
                for title, dtype, body in RAG_EVAL_DOCS:
                    await rag_service.ingest_knowledge_document(
                        db,
                        tenant_id=rag_tenant,
                        title=title,
                        doc_type=dtype,
                        content_text=body,
                        actor_name="eval_harness",
                    )

                eval_tenant = DEFAULT_TENANT_ID

                orchestrator = VoiceAgentOrchestrator()
                intent_pass = 0
                tool_pass = 0
                grounded_pass = 0
                agent_details = []

                for idx, (prompt, phone, lang, expected_agent, expected_tool_substr) in enumerate(INTENT_CASES):
                    res = await orchestrator.process_turn(
                        db,
                        call_sid=f"EVAL-{idx:02d}",
                        caller_phone=phone,
                        user_message=prompt,
                        language=lang,
                        tenant_id=eval_tenant,
                    )
                    agent_ok = res.agent_name == expected_agent
                    tools_joined = " | ".join(res.tool_results).lower()
                    tool_ok = expected_tool_substr.lower() in tools_joined
                    grounded_ok = bool(res.reply_text.strip()) and bool(res.verified) and (
                        res.confidence >= 0.5 or res.handoff_required
                    )
                    intent_pass += int(agent_ok)
                    tool_pass += int(tool_ok)
                    grounded_pass += int(grounded_ok)
                    agent_details.append(
                        {
                            "prompt": prompt,
                            "expected_agent": expected_agent,
                            "actual_agent": res.agent_name,
                            "agent_ok": agent_ok,
                            "tool_ok": tool_ok,
                            "confidence": round(res.confidence, 2),
                            "verified": res.verified,
                        }
                    )

                rag_recall_3 = 0
                rag_top1 = 0
                rag_mrr_sum = 0.0
                rag_details = []
                for query, expected_title in RAG_CASES:
                    res = await rag_service.search_knowledge(db, tenant_id=rag_tenant, query=query, top_k=3)
                    hits = res.get("hits", [])
                    titles = [str(h.get("title", "")) for h in hits]
                    rank = next((i + 1 for i, t in enumerate(titles) if t == expected_title), None)
                    hit_top3 = rank is not None and rank <= 3
                    hit_top1 = rank == 1
                    rag_recall_3 += int(hit_top3)
                    rag_top1 += int(hit_top1)
                    rag_mrr_sum += (1.0 / rank) if rank else 0.0
                    rag_details.append(
                        {
                            "query": query,
                            "expected": expected_title,
                            "top_hits": titles,
                            "rank": rank,
                            "backend": res.get("backend"),
                        }
                    )
        finally:
            await engine.dispose()

    total_i = len(INTENT_CASES)
    total_r = len(RAG_CASES)
    summary = {
        "intent_accuracy": round(intent_pass / total_i, 3),
        "tool_selection_accuracy": round(tool_pass / total_i, 3),
        "grounded_rate": round(grounded_pass / total_i, 3),
        "rag_recall_at_3": round(rag_recall_3 / total_r, 3),
        "rag_top1_accuracy": round(rag_top1 / total_r, 3),
        "rag_mrr_at_3": round(rag_mrr_sum / total_r, 3),
        "total_intent_cases": total_i,
        "total_rag_cases": total_r,
        "agent_failures": [d for d in agent_details if not (d["agent_ok"] and d["tool_ok"])],
        "rag_failures": [d for d in rag_details if d["rank"] != 1],
    }
    return summary


if __name__ == "__main__":
    live_mode = "--live" in sys.argv[1:]
    report = asyncio.run(run_evaluation(live=live_mode))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    passed = (
        report["intent_accuracy"] >= 0.85
        and report["tool_selection_accuracy"] >= 0.85
        and report["rag_recall_at_3"] >= 0.85
        and report["grounded_rate"] >= 0.95
    )
    sys.exit(0 if passed else 1)
