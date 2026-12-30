"""Phase 4 SaaS Voice Ops, LiveKit Token, Live Call Monitoring, Team RBAC & Integrations APIs."""

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.database import get_db, get_db_diagnostics, get_read_db
from app.db.models import CallRecord, TenantMember, User
from app.services import business_service, livekit_service
from app.services.metrics_service import get_runtime_snapshot
from app.services.object_storage import ObjectStorageService
from app.services.auth_service import (
    TenantContext,
    get_current_tenant_context,
    get_read_tenant_context,
    hash_password_async,
    normalize_role,
    require_permissions,
)
from app.services.state_store import get_state_store

from app.utils.security_filters import validate_safe_external_url

router = APIRouter(tags=["Voice Ops, Team & Integrations"])


class LiveKitTokenRequest(BaseModel):
    """Payload to issue a LiveKit room token for browser voice testing or agent bridge."""

    room_name: str = Field(default="", max_length=120)


class AddTeamMemberRequest(BaseModel):
    """Payload to invite/create an admin or human support agent inside the tenant."""

    full_name: str = Field(..., min_length=2, max_length=120)
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(
        default="support_agent",
        pattern=r"^(org_admin|manager|support_agent|analyst|read_only|admin|agent)$",
    )


class UpdateTeamMemberRequest(BaseModel):
    """Toggle human agent availability for escalations or adjust role."""

    is_available: bool | None = None
    role: str | None = Field(
        default=None,
        pattern=r"^(org_admin|manager|support_agent|analyst|read_only|admin|agent)$",
    )


class UpdateWorkspaceRequest(BaseModel):
    """Workspace profile update."""

    name: str = Field(..., min_length=2, max_length=160)


@router.post("/voice/livekit-token")
async def issue_livekit_token(
    payload: LiveKitTokenRequest,
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Generate a tenant-scoped LiveKit WebRTC token (or clearly labeled demo status)."""
    result = livekit_service.create_livekit_room_token(
        tenant_id=ctx.tenant_id,
        identity=f"{ctx.user.username}-{ctx.user.id[:6]}",
        display_name=ctx.user.full_name or ctx.user.username,
        room_name=payload.room_name,
    )
    await business_service.record_audit_log(
        db,
        tenant_id=ctx.tenant_id,
        actor_name=ctx.user.username,
        action="voice.livekit_token_requested",
        resource_type="livekit_room",
        resource_id=str(result.get("room_name", "")),
    )
    await db.commit()
    return result


@router.get("/calls/live")
async def get_live_calls_and_agents(
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> dict[str, object]:
    """Return active calls, escalation queue, and human agent handoff availability."""
    calls_res = await db.execute(
        select(CallRecord)
        .where(
            CallRecord.tenant_id == ctx.tenant_id,
            or_(
                CallRecord.status.in_(["in_progress", "ringing", "queued"]),
                CallRecord.handoff_required.is_(True),
            ),
        )
        .order_by(CallRecord.started_at.desc())
        .limit(25)
    )
    members_res = await db.execute(
        select(TenantMember, User)
        .join(User, TenantMember.user_id == User.id)
        .where(TenantMember.tenant_id == ctx.tenant_id)
    )
    return {
        "active_calls": [
            {
                "call_sid": c.call_sid,
                "direction": c.direction,
                "from_number": c.from_number,
                "to_number": c.to_number,
                "status": c.status,
                "language": c.language,
                "handoff_required": c.handoff_required,
                "handoff_reason": c.handoff_reason,
                "summary": c.summary,
                "started_at": c.started_at.isoformat() if c.started_at else None,
            }
            for c in calls_res.scalars().all()
        ],
        "agents": [
            {
                "member_id": m.id,
                "user_id": u.id,
                "name": u.full_name or u.username,
                "role": m.role,
                "is_available": m.is_available,
            }
            for m, u in members_res.all()
        ],
    }


@router.get("/team")
async def list_team_members(
    ctx: TenantContext = Depends(get_read_tenant_context),
    db: AsyncSession = Depends(get_read_db),
) -> list[dict[str, object]]:
    """List tenant workspace users with role and escalation availability."""
    res = await db.execute(
        select(TenantMember, User)
        .join(User, TenantMember.user_id == User.id)
        .where(TenantMember.tenant_id == ctx.tenant_id)
        .order_by(TenantMember.id)
    )
    return [
        {
            "member_id": m.id,
            "user_id": u.id,
            "username": u.username,
            "full_name": u.full_name,
            "email": u.email,
            "role": m.role,
            "is_available": m.is_available,
            "is_active": u.is_active,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m, u in res.all()
    ]


@router.post("/team", status_code=201)
async def add_team_member(
    payload: AddTeamMemberRequest,
    ctx: TenantContext = Depends(require_permissions("team:manage")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Create and attach a team member to this tenant (owner/admin RBAC required)."""
    dup = await db.scalar(
        select(User).where(
            or_(
                User.username == payload.username.strip(),
                User.email == payload.email.strip().lower(),
            )
        )
    )
    if dup is not None:
        raise HTTPException(status_code=400, detail="Username or email already registered.")

    norm_role = normalize_role(payload.role)
    if norm_role == "super_admin" and normalize_role(ctx.role) != "super_admin":
        raise HTTPException(
            status_code=403,
            detail="Only platform administrators can assign the Platform Admin role.",
        )
    user = User(
        username=payload.username.strip(),
        email=payload.email.strip().lower(),
        full_name=payload.full_name.strip(),
        hashed_password=await hash_password_async(payload.password),
        role=norm_role,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    member = TenantMember(
        tenant_id=ctx.tenant_id,
        user_id=user.id,
        role=norm_role,
        is_available=True,
    )
    db.add(member)
    await business_service.record_audit_log(
        db,
        tenant_id=ctx.tenant_id,
        actor_name=ctx.user.username,
        action="team.member_added",
        resource_type="user",
        resource_id=user.username,
    )
    await db.commit()
    await db.refresh(member)
    return {
        "message": f"Added {user.username} as {member.role}.",
        "member_id": member.id,
        "user_id": user.id,
        "username": user.username,
        "role": member.role,
    }


@router.patch("/team/{member_id}")
async def update_team_member(
    member_id: int,
    payload: UpdateTeamMemberRequest,
    ctx: TenantContext = Depends(get_current_tenant_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Update human agent availability or role within the caller's tenant."""
    member = await db.scalar(
        select(TenantMember).where(
            TenantMember.id == member_id, TenantMember.tenant_id == ctx.tenant_id
        )
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Team member not found.")

    if payload.role is not None:
        if normalize_role(ctx.role) not in {"business_owner", "org_admin", "super_admin"}:
            raise HTTPException(status_code=403, detail="Only owners or org admins may change member roles.")
        if normalize_role(member.role) == "business_owner":
            raise HTTPException(status_code=400, detail="Workspace owner role cannot be downgraded here.")
        member.role = normalize_role(payload.role)

    if payload.is_available is not None:
        if member.user_id != ctx.user.id and normalize_role(ctx.role) not in {"business_owner", "org_admin", "super_admin"}:
            raise HTTPException(status_code=403, detail="Cannot toggle another agent's availability.")
        member.is_available = payload.is_available

    await db.commit()
    return {
        "member_id": member.id,
        "role": member.role,
        "is_available": member.is_available,
    }


@router.get("/integrations")
async def get_integrations_status(
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> dict[str, object]:
    """Return service connection readiness without exposing credentials or developer config."""
    cfg = get_settings()
    is_platform_admin = "platform:superadmin" in (ctx.permissions or set())
    twilio_ok = cfg.has_twilio_credentials()
    stt_ok = cfg.has_stt_credentials()
    tts_ok = cfg.has_tts_credentials()
    llm_ok = cfg.has_llm_credentials()
    lk_ok = cfg.has_livekit_credentials()
    qdrant_ok = cfg.has_qdrant_config()
    redis_ok = get_state_store().backend_name == "redis"

    providers = [
        {
            "id": "twilio",
            "audience": "merchant",
            "name": "Phone Calling",
            "category": "Voice Line",
            "configured": twilio_ok,
            "mode": "Connected" if twilio_ok else "Setup Required",
            "detail": (
                f"Active business line: {cfg.twilio_phone_number}"
                if twilio_ok
                else "Phone calling is not connected yet. Complete the setup to start receiving and making calls."
            ),
        },
        {
            "id": "stt",
            "audience": "merchant",
            "name": "Speech Recognition",
            "category": "Voice Understanding",
            "configured": stt_ok,
            "mode": "Connected" if stt_ok else "Standard Mode",
            "detail": (
                "Enhanced live speech recognition is active for Hindi & English."
                if stt_ok
                else "Using standard phone speech recognition. Connect a live speech provider for faster streaming accuracy."
            ),
        },
        {
            "id": "tts",
            "audience": "merchant",
            "name": "Assistant Voice Output",
            "category": "Natural Voice",
            "configured": tts_ok,
            "mode": "Connected" if tts_ok else "Standard Voice",
            "detail": (
                "Natural Hindi & English voice studio is active."
                if tts_ok
                else "Using built-in standard voice. Connect your premium voice provider for studio audio."
            ),
        },
        {
            "id": "llm",
            "audience": "merchant",
            "name": "AI Support Assistant",
            "category": "Conversation Intelligence",
            "configured": llm_ok,
            "mode": "Connected" if llm_ok else "Demo Mode",
            "detail": (
                "AI conversation assistant is active using verified store records."
                if llm_ok
                else "Demo Mode – Your AI assistant is currently running in demonstration mode."
            ),
        },
        {
            "id": "livekit",
            "audience": "merchant",
            "name": "Browser Voice Calling",
            "category": "Web Calling",
            "configured": lk_ok,
            "mode": "Connected" if lk_ok else "Setup Required",
            "detail": (
                "Browser voice calling is active for your support team."
                if lk_ok
                else "Browser voice calling is not enabled yet. Complete setup to talk with customers from the browser."
            ),
        },
        {
            "id": "qdrant",
            "audience": "admin",
            "name": "Vector Search Store",
            "category": "Search Infrastructure",
            "configured": qdrant_ok,
            "mode": "Connected" if qdrant_ok else "Built-in Local Index",
            "detail": (
                (cfg.qdrant_url or "Qdrant connected")
                if is_platform_admin
                else "Policy documents are searchable using built-in store search."
            ),
        },
        {
            "id": "redis",
            "audience": "admin",
            "name": "Cache & Background Queue",
            "category": "Runtime Infrastructure",
            "configured": redis_ok,
            "mode": "Connected" if redis_ok else "Local Memory Mode",
            "detail": (
                f"Queue broker configured: {bool(cfg.celery_broker_url or cfg.redis_url)}"
                if is_platform_admin
                else "Standard single-node memory mode active."
            ),
        },
    ]
    return {
        "tenant_id": ctx.tenant_id,
        "is_platform_admin": is_platform_admin,
        "providers": providers,
    }


class ValidateWebhookUrlRequest(BaseModel):
    """Payload to verify external webhook URL against SSRF rules."""

    url: str = Field(..., min_length=8, max_length=500)


@router.post("/integrations/validate-url")
async def validate_integration_webhook_url(
    payload: ValidateWebhookUrlRequest,
    ctx: TenantContext = Depends(require_permissions("settings:write")),
) -> dict[str, str]:
    """Validate an external store webhook URL with strict SSRF protection."""
    try:
        safe = validate_safe_external_url(payload.url, resolve_dns=False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "safe", "url": safe}


@router.post("/storage/upload", status_code=201)
async def upload_tenant_asset(
    category: str = Query(default="documents", pattern=r"^(documents|recordings|exports)$"),
    file: UploadFile = File(...),
    ctx: TenantContext = Depends(require_permissions("tickets:write")),
) -> dict[str, object]:
    """Store tenant file in Object Storage and return an expiring signed download URL."""
    max_bytes = 10 * 1024 * 1024
    chunks_in: list[bytes] = []
    total_read = 0
    while True:
        piece = await file.read(1024 * 1024)
        if not piece:
            break
        total_read += len(piece)
        if total_read > max_bytes:
            raise HTTPException(status_code=413, detail="Upload exceeds 10MB object storage limit.")
        chunks_in.append(piece)
    raw = b"".join(chunks_in)
    storage = ObjectStorageService()
    object_key = storage.store_bytes(ctx.tenant_id, category, file.filename or "asset.bin", raw)
    return storage.create_signed_download_url(object_key, expires_in_seconds=300)


@router.get("/storage/signed/{object_key:path}")
async def download_signed_asset(
    object_key: str,
    expires: int = Query(...),
    sig: str = Query(...),
) -> Response:
    """Serve local object-storage file ONLY if HMAC signature and expiration are valid."""
    storage = ObjectStorageService()
    if not storage.verify_local_signature(object_key, expires, sig):
        raise HTTPException(status_code=403, detail="Invalid or expired signed storage URL.")
    data = storage.read_bytes(object_key)
    if data is None:
        raise HTTPException(status_code=404, detail="Object not found.")
    return Response(content=data, media_type="application/octet-stream")


@router.get("/infra/metrics")
async def get_infrastructure_metrics(
    ctx: TenantContext = Depends(require_permissions("platform:superadmin")),
) -> dict[str, object]:
    """Internal infrastructure monitoring metrics (DB pools, Redis cache, HTTP, LLM, Voice)."""
    cfg = get_settings()
    store = get_state_store()
    active_calls = (await store.get_json(f"voice_active:{ctx.tenant_id}") or {}).get("calls", [])
    return {
        "runtime": get_runtime_snapshot(),
        "database": get_db_diagnostics(),
        "redis_cache": await store.get_metrics(),
        "quotas": {
            "tenant_ai_rpm_limit": cfg.tenant_ai_rpm_limit,
            "tenant_daily_token_budget": cfg.tenant_daily_token_budget,
            "tenant_max_concurrent_calls": cfg.tenant_max_concurrent_calls,
            "tenant_active_voice_calls": len(active_calls),
        },
    }


@router.get("/workspace")
async def get_workspace_profile(
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> dict[str, object]:
    """Retrieve current authenticated tenant workspace details."""
    return {
        "id": ctx.tenant.id,
        "name": ctx.tenant.name,
        "slug": ctx.tenant.slug,
        "plan": ctx.tenant.plan,
        "status": ctx.tenant.status,
    }


@router.patch("/workspace")
async def update_workspace_profile(
    payload: UpdateWorkspaceRequest,
    ctx: TenantContext = Depends(require_permissions("settings:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Rename or update tenant workspace profile."""
    ctx.tenant.name = payload.name.strip()
    await business_service.record_audit_log(
        db,
        tenant_id=ctx.tenant_id,
        actor_name=ctx.user.username,
        action="workspace.updated",
        resource_type="tenant",
        resource_id=ctx.tenant_id,
    )
    await db.commit()
    return {"message": "Workspace updated.", "name": ctx.tenant.name, "slug": ctx.tenant.slug}
