"""Tenant-isolated Phase 3 Knowledge Base (RAG), Support Tickets & AI Agent Config APIs."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.database import get_db, get_read_db
from app.db.models import AgentConfiguration, KnowledgeDocument
from app.services import business_service, rag_service, ticket_service
from app.services.auth_service import (
    TenantContext,
    get_current_tenant_context,
    get_read_tenant_context,
    require_permissions,
)
from app.services.state_store import get_state_store

router = APIRouter(tags=["Knowledge Base, Tickets & AI Agent"])


class CreateKnowledgeTextRequest(BaseModel):
    """Direct text/markdown ingestion payload for Knowledge Base."""

    title: str = Field(..., min_length=2, max_length=200)
    doc_type: str = Field(default="policy", pattern=r"^(policy|manual|faq|warranty|shipping)$")
    content_text: str = Field(..., min_length=10, max_length=50000)


class KnowledgeSearchRequest(BaseModel):
    """Semantic search query against the tenant Knowledge Base."""

    query: str = Field(..., min_length=2, max_length=500)
    top_k: int = Field(default=3, ge=1, le=10)


class CreateTicketRequest(BaseModel):
    """Payload to open a customer support ticket."""

    customer_id: int = Field(..., ge=1)
    subject: str = Field(..., min_length=3, max_length=200)
    category: str = Field(default="general", max_length=64)
    priority: str = Field(default="medium", pattern=r"^(low|medium|high|urgent|critical)$")
    order_number: str = Field(default="", max_length=40)
    message: str = Field(..., min_length=2, max_length=3000)


class AddTicketMessageRequest(BaseModel):
    """Payload to append a customer reply, agent reply, or internal note."""

    message: str = Field(..., min_length=1, max_length=3000)
    is_internal_note: bool = Field(default=False)


class UpdateTicketRequest(BaseModel):
    """Payload to transition support ticket status, priority, or assignment."""

    status: str | None = Field(default=None, pattern=r"^(open|in_progress|waiting_customer|resolved|closed)$")
    priority: str | None = Field(default=None, pattern=r"^(low|medium|high|urgent|critical)$")
    assigned_to_user_id: str | None = Field(default=None, max_length=64)


class AgentConfigUpdateRequest(BaseModel):
    """Tenant AI voice agent behavior, greetings, voice, and compliance settings."""

    business_name: str = Field(..., min_length=2, max_length=160)
    agent_name: str = Field(..., min_length=2, max_length=80)
    greeting_en: str = Field(..., min_length=5, max_length=500)
    greeting_hi: str = Field(..., min_length=5, max_length=500)
    voice_provider: str = Field(default="elevenlabs", max_length=32)
    voice_id: str = Field(default="EXAVITQu4vr4xnSDxMaL", max_length=64)
    llm_provider: str = Field(default="gemini", max_length=32)
    llm_model: str = Field(default="gemini-3.1-flash-lite", max_length=64)
    supported_languages: str = Field(default="en-IN,hi-IN", max_length=64)
    calling_hours_start: str = Field(default="09:00", pattern=r"^\d{2}:\d{2}$")
    calling_hours_end: str = Field(default="21:00", pattern=r"^\d{2}:\d{2}$")
    timezone: str = Field(default="Asia/Kolkata", max_length=48)
    inbound_phone_number: str = Field(default="", max_length=32)
    require_recording_consent: bool = Field(default=True)


@router.get("/knowledge")
async def list_knowledge_docs(
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """List tenant-scoped Knowledge Base documents and vector backend readiness."""
    res = await db.execute(
        select(KnowledgeDocument)
        .where(KnowledgeDocument.tenant_id == ctx.tenant_id)
        .order_by(KnowledgeDocument.created_at.desc(), KnowledgeDocument.id.desc())
    )
    docs = list(res.scalars().all())
    return {
        "qdrant_configured": get_settings().has_qdrant_config(),
        "documents": [
            {
                "id": d.id,
                "title": d.title,
                "doc_type": d.doc_type,
                "filename": d.filename,
                "chunk_count": d.chunk_count,
                "vector_indexed": d.vector_indexed,
                "preview": d.content_text[:220],
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in docs
        ],
    }


@router.post("/knowledge", status_code=201)
async def create_knowledge_doc(
    payload: CreateKnowledgeTextRequest,
    ctx: TenantContext = Depends(require_permissions("kb:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Ingest text policy, FAQ, manual, or warranty content into RAG."""
    ok, msg, doc = await rag_service.ingest_knowledge_document(
        db,
        tenant_id=ctx.tenant_id,
        title=payload.title,
        doc_type=payload.doc_type,
        content_text=payload.content_text,
        filename=f"{payload.doc_type}.txt",
        actor_name=ctx.user.username,
    )
    if not ok or doc is None:
        raise HTTPException(status_code=400, detail=msg)
    return {
        "message": msg,
        "id": doc.id,
        "title": doc.title,
        "chunk_count": doc.chunk_count,
        "vector_indexed": doc.vector_indexed,
    }


@router.post("/knowledge/upload", status_code=201)
async def upload_knowledge_file(
    title: str = Form(...),
    doc_type: str = Form(default="manual"),
    file: UploadFile = File(...),
    ctx: TenantContext = Depends(require_permissions("kb:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Upload PDF, TXT, or Markdown policy/manual and index into RAG."""
    max_bytes = 5 * 1024 * 1024
    chunks_in: list[bytes] = []
    total_read = 0
    while True:
        piece = await file.read(1024 * 1024)
        if not piece:
            break
        total_read += len(piece)
        if total_read > max_bytes:
            raise HTTPException(status_code=413, detail="File exceeds 5MB upload limit.")
        chunks_in.append(piece)
    raw = b"".join(chunks_in)
    fname = (file.filename or "upload.txt").strip()
    if fname.lower().endswith(".pdf") and not raw.lstrip().startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Invalid PDF file header.")
    extracted = await rag_service.extract_text_from_upload_async(fname, raw)
    ok, msg, doc = await rag_service.ingest_knowledge_document(
        db,
        tenant_id=ctx.tenant_id,
        title=title,
        doc_type=doc_type,
        content_text=extracted,
        filename=file.filename or "upload.txt",
        actor_name=ctx.user.username,
    )
    if not ok or doc is None:
        raise HTTPException(status_code=400, detail=msg)
    return {
        "message": msg,
        "id": doc.id,
        "title": doc.title,
        "chunk_count": doc.chunk_count,
        "vector_indexed": doc.vector_indexed,
    }


@router.post("/knowledge/search")
async def search_knowledge_endpoint(
    payload: KnowledgeSearchRequest,
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Search tenant Knowledge Base with Qdrant or hybrid fallback."""
    return await rag_service.search_knowledge(
        db, tenant_id=ctx.tenant_id, query=payload.query, top_k=payload.top_k
    )


@router.delete("/knowledge/{doc_id}")
async def delete_knowledge_doc(
    doc_id: int,
    ctx: TenantContext = Depends(require_permissions("kb:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Remove a tenant Knowledge Base document."""
    doc = await db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == doc_id, KnowledgeDocument.tenant_id == ctx.tenant_id
        )
    )
    if doc is None:
        raise HTTPException(status_code=404, detail="Knowledge document not found.")
    await rag_service.delete_knowledge_vectors(ctx.tenant_id, doc_id)
    await db.delete(doc)
    await db.commit()
    return {"message": f"Deleted '{doc.title}'."}


@router.get("/tickets")
async def list_tickets_endpoint(
    status: str = Query(default=""),
    priority: str = Query(default=""),
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> list[dict[str, object]]:
    """List tenant-scoped support tickets."""
    return await ticket_service.list_tickets(
        db, tenant_id=ctx.tenant_id, status=status, priority=priority
    )


@router.post("/tickets", status_code=201)
async def create_ticket_endpoint(
    payload: CreateTicketRequest,
    ctx: TenantContext = Depends(require_permissions("tickets:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Create a support ticket linked to a tenant customer."""
    ok_q, msg_q = await business_service.check_subscription_quota(db, ctx.tenant_id, "tickets_created")
    if not ok_q:
        raise HTTPException(status_code=429, detail=msg_q)
    ok, msg, ticket = await ticket_service.create_ticket(
        db,
        tenant_id=ctx.tenant_id,
        customer_id=payload.customer_id,
        subject=payload.subject,
        category=payload.category,
        priority=payload.priority,
        order_number=payload.order_number,
        initial_message=payload.message,
        sender_type="agent",
        sender_name=ctx.user.full_name or ctx.user.username,
    )
    if not ok or ticket is None:
        raise HTTPException(status_code=400, detail=msg)
    return {"message": msg, "id": ticket.id, "ticket_number": ticket.ticket_number}


@router.get("/tickets/{ticket_id}")
async def get_ticket_endpoint(
    ticket_id: int,
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Retrieve ticket metadata and chronological replies/notes."""
    detail = await ticket_service.get_ticket_detail(db, tenant_id=ctx.tenant_id, ticket_id=ticket_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    return detail


@router.post("/tickets/{ticket_id}/messages", status_code=201)
async def reply_to_ticket(
    ticket_id: int,
    payload: AddTicketMessageRequest,
    ctx: TenantContext = Depends(require_permissions("tickets:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Add an agent reply or internal note to a ticket."""
    ok, msg, entry = await ticket_service.add_ticket_message(
        db,
        tenant_id=ctx.tenant_id,
        ticket_id=ticket_id,
        message=payload.message,
        sender_type="agent",
        sender_name=ctx.user.full_name or ctx.user.username,
        is_internal_note=payload.is_internal_note,
    )
    if not ok or entry is None:
        raise HTTPException(status_code=404, detail=msg)
    return {"message": msg, "id": entry.id}


@router.patch("/tickets/{ticket_id}")
async def update_ticket_endpoint(
    ticket_id: int,
    payload: UpdateTicketRequest,
    ctx: TenantContext = Depends(require_permissions("tickets:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Update ticket status, priority, or agent assignee."""
    ok, msg, ticket = await ticket_service.update_ticket(
        db,
        tenant_id=ctx.tenant_id,
        ticket_id=ticket_id,
        status=payload.status,
        priority=payload.priority,
        assigned_to_user_id=payload.assigned_to_user_id,
        actor_name=ctx.user.username,
    )
    if not ok or ticket is None:
        raise HTTPException(status_code=404, detail=msg)
    return {"message": msg, "status": ticket.status, "priority": ticket.priority}


@router.get("/settings/agent")
async def get_agent_config(
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Fetch per-tenant AI Voice Agent configuration (stampede-safe Redis cache)."""

    async def _load() -> dict[str, object]:
        cfg = await db.scalar(
            select(AgentConfiguration).where(AgentConfiguration.tenant_id == ctx.tenant_id)
        )
        if cfg is None:
            cfg = AgentConfiguration(tenant_id=ctx.tenant_id, business_name=ctx.tenant.name)
            db.add(cfg)
            await db.commit()
            await db.refresh(cfg)
        return {
            "business_name": cfg.business_name,
            "agent_name": cfg.agent_name,
            "greeting_en": cfg.greeting_en,
            "greeting_hi": cfg.greeting_hi,
            "voice_provider": cfg.voice_provider,
            "voice_id": cfg.voice_id,
            "llm_provider": cfg.llm_provider,
            "llm_model": cfg.llm_model,
            "supported_languages": cfg.supported_languages,
            "calling_hours_start": cfg.calling_hours_start,
            "calling_hours_end": cfg.calling_hours_end,
            "timezone": cfg.timezone,
            "inbound_phone_number": cfg.inbound_phone_number,
            "require_recording_consent": cfg.require_recording_consent,
        }

    return await get_state_store().get_or_set_cached(
        ctx.tenant_id, "agent_cfg", "active", _load, ttl_seconds=120
    )


@router.put("/settings/agent")
async def update_agent_config(
    payload: AgentConfigUpdateRequest,
    ctx: TenantContext = Depends(require_permissions("settings:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Update tenant AI voice agent configuration and invalidate versioned cache."""
    cfg = await db.scalar(
        select(AgentConfiguration).where(AgentConfiguration.tenant_id == ctx.tenant_id)
    )
    if cfg is None:
        cfg = AgentConfiguration(tenant_id=ctx.tenant_id)
        db.add(cfg)
    for field_name, val in payload.model_dump().items():
        setattr(cfg, field_name, val)

    await business_service.record_audit_log(
        db,
        tenant_id=ctx.tenant_id,
        actor_name=ctx.user.username,
        action="agent_config.updated",
        resource_type="agent_configuration",
        resource_id=ctx.tenant_id,
    )
    await db.commit()
    await get_state_store().bump_cache_version(ctx.tenant_id, "agent_cfg")
    return {"message": "AI Voice Agent settings saved.", **payload.model_dump()}
