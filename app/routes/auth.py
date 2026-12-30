"""Enterprise Multi-Tenant Authentication, Sessions, Refresh Rotation, MFA, OAuth & Passkey Routes."""

from datetime import datetime, timezone
import hmac
import re
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
import httpx
import pyotp
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db.database import get_db
from app.db.models import (
    AgentConfiguration,
    AuthActionToken,
    AuditLog,
    LoginAttempt,
    Subscription,
    Tenant,
    TenantMember,
    User,
    UserSession,
    WebAuthnPasskey,
)
from app.services.auth_service import (
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    TenantContext,
    authenticate_with_security,
    clear_auth_cookies,
    create_action_token,
    create_mfa_challenge_token,
    decode_access_token,
    get_current_tenant_context,
    get_permissions_for_role,
    hash_opaque_token,
    hash_password,
    hash_password_async,
    issue_session_tokens,
    resolve_user_membership,
    revoke_all_user_sessions,
    rotate_refresh_token,
    set_auth_cookies,
)
from app.services.state_store import get_state_store

router = APIRouter(prefix="/auth", tags=["Authentication"])


class LoginRequest(BaseModel):
    """JSON login payload supporting username or email."""

    username: str = Field(..., min_length=2, max_length=160)
    password: str = Field(..., min_length=4, max_length=128)


class SignupRequest(BaseModel):
    """Multi-tenant business workspace signup payload."""

    business_name: str = Field(..., min_length=2, max_length=120)
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=160)
    username: str = Field(..., pattern=r"^[a-zA-Z0-9_.-]{3,64}$")
    password: str = Field(..., min_length=6, max_length=128)


class TokenResponse(BaseModel):
    """Session auth response (cookies are always set; token also returned for CLI/API callers)."""

    access_token: str = ""
    token_type: str = "bearer"
    mfa_required: bool = False
    mfa_challenge_token: str = ""
    username: str = ""
    email: str = ""
    full_name: str = ""
    role: str = ""
    permissions: list[str] = Field(default_factory=list)
    tenant_id: str = ""
    tenant_name: str = ""
    email_verified: bool = True
    dev_verification_token: str = ""


class VerifyEmailRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=160)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)
    new_password: str = Field(..., min_length=8, max_length=128)


class MFAVerifyRequest(BaseModel):
    code: str = Field(..., pattern=r"^\d{6}$")
    challenge_token: str = Field(default="")


class GoogleOAuthCallbackRequest(BaseModel):
    id_token: str = Field(..., min_length=20, max_length=4000)
    business_name: str = Field(default="", max_length=120)


class PasskeyRegisterRequest(BaseModel):
    credential_id: str = Field(..., min_length=8, max_length=255)
    public_key_b64: str = Field(..., min_length=16, max_length=4000)
    label: str = Field(default="Workstation Passkey", max_length=120)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "workspace"


def _client_meta(request: Request) -> tuple[str, str]:
    ip = request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or (
        request.client.host if request.client else "unknown"
    )
    ua = request.headers.get("User-Agent", "Web Client")
    return ip, ua


@router.post("/signup", response_model=TokenResponse, status_code=201)
async def signup_tenant(
    payload: SignupRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Register a brand-new isolated tenant workspace and issue HttpOnly session cookies."""
    existing = await db.execute(
        select(User).where(
            or_(User.username == payload.username.strip(), User.email == payload.email.strip().lower())
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or email is already registered.",
        )

    base_slug = _slugify(payload.business_name)
    slug = base_slug
    counter = 1
    while await db.scalar(select(Tenant.id).where(Tenant.slug == slug)) is not None:
        counter += 1
        slug = f"{base_slug}-{counter}"

    tenant = Tenant(name=payload.business_name.strip(), slug=slug, plan="starter", status="active")
    user = User(
        username=payload.username.strip(),
        email=payload.email.strip().lower(),
        full_name=payload.full_name.strip(),
        hashed_password=await hash_password_async(payload.password),
        role="business_owner",
        is_active=True,
        email_verified=False,
    )
    db.add_all([tenant, user])
    await db.flush()

    db.add_all(
        [
            TenantMember(tenant_id=tenant.id, user_id=user.id, role="business_owner", is_available=True),
            AgentConfiguration(tenant_id=tenant.id, business_name=tenant.name),
            Subscription(tenant_id=tenant.id, plan_name="starter", monthly_call_limit=500, monthly_ticket_limit=1000),
            AuditLog(
                tenant_id=tenant.id,
                actor_user_id=user.id,
                actor_name=user.username,
                action="tenant.signup",
                resource_type="tenant",
                resource_id=tenant.id,
                details_json=f'{{"business_name": "{tenant.name}"}}',
            ),
        ]
    )
    await db.commit()

    verify_token = await create_action_token(db, user.id, "verify_email", ttl_minutes=1440)
    ip, ua = _client_meta(request)
    access, raw_refresh, csrf, _ = await issue_session_tokens(
        db, user=user, tenant_id=tenant.id, role="business_owner", ip_address=ip, user_agent=ua, settings=settings
    )
    set_auth_cookies(response, access, raw_refresh, csrf, settings)

    return TokenResponse(
        access_token=access,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role="business_owner",
        permissions=sorted(get_permissions_for_role("business_owner")),
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        email_verified=user.email_verified,
        dev_verification_token=verify_token if settings.app_env != "production" else "",
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Authenticate user with lockout checks, MFA challenge, and HttpOnly cookie session."""
    content_type = request.headers.get("content-type", "")
    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        username = str(form.get("username", "")).strip()
        password = str(form.get("password", ""))
    else:
        body = await request.json()
        parsed = LoginRequest(**body)
        username = parsed.username.strip()
        password = parsed.password

    ip, ua = _client_meta(request)
    user, err = await authenticate_with_security(db, username, password, ip, ua, settings)
    if user is None:
        code = status.HTTP_423_LOCKED if "locked" in err.lower() else status.HTTP_401_UNAUTHORIZED
        raise HTTPException(
            status_code=code,
            detail=err or "Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.mfa_enabled:
        return TokenResponse(
            mfa_required=True,
            mfa_challenge_token=create_mfa_challenge_token(user.id, settings),
            username=user.username,
            email=user.email,
        )

    membership = await resolve_user_membership(db, user)
    if membership is None:
        raise HTTPException(status_code=403, detail="User is not assigned to an active workspace.")
    tenant, role = membership

    access, raw_refresh, csrf, _ = await issue_session_tokens(
        db, user=user, tenant_id=tenant.id, role=role, ip_address=ip, user_agent=ua, settings=settings
    )
    set_auth_cookies(response, access, raw_refresh, csrf, settings)
    return TokenResponse(
        access_token=access,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=role,
        permissions=sorted(get_permissions_for_role(role)),
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        email_verified=user.email_verified,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Rotate HttpOnly refresh token with CSRF verification and theft-reuse revocation."""
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME, "")
    if not raw_refresh:
        raise HTTPException(status_code=401, detail="Refresh cookie missing.")

    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
    csrf_header = request.headers.get("X-CSRF-Token", "")
    if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(status_code=403, detail="CSRF verification failed on token refresh.")

    new_access, new_refresh, new_csrf, user, tenant, role, _ = await rotate_refresh_token(
        db, raw_refresh, settings
    )
    set_auth_cookies(response, new_access, new_refresh, new_csrf, settings)
    return TokenResponse(
        access_token=new_access,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=role,
        permissions=sorted(get_permissions_for_role(role)),
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        email_verified=user.email_verified,
    )


@router.post("/logout")
async def logout_current_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> dict[str, str]:
    """Revoke active session server-side and clear HttpOnly cookies."""
    if ctx.session_id:
        sess = await db.scalar(select(UserSession).where(UserSession.id == ctx.session_id))
        if sess is not None:
            sess.is_revoked = True
            sess.revoked_at = datetime.now(timezone.utc)
            await db.commit()
        await get_state_store().set_json(f"revoked_sess:{ctx.session_id}", {"revoked": True}, ttl_seconds=86400)
    clear_auth_cookies(response)
    return {"message": "Signed out cleanly."}


@router.post("/logout-all")
async def logout_all_devices(
    response: Response,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> dict[str, object]:
    """Revoke every active device session belonging to the authenticated user."""
    count = await revoke_all_user_sessions(db, ctx.user.id)
    clear_auth_cookies(response)
    return {"message": f"Revoked {count} active session(s) across all devices.", "revoked_count": count}


@router.get("/sessions")
async def list_my_sessions(
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> list[dict[str, object]]:
    """List active & revoked device sessions for the signed-in user."""
    res = await db.execute(
        select(UserSession)
        .where(UserSession.user_id == ctx.user.id)
        .order_by(UserSession.last_seen_at.desc())
        .limit(20)
    )
    return [
        {
            "id": s.id,
            "device_label": s.device_label,
            "ip_address": s.ip_address,
            "is_current": s.id == ctx.session_id,
            "is_revoked": s.is_revoked,
            "last_seen_at": s.last_seen_at.isoformat() if s.last_seen_at else None,
            "created_at": s.created_at.isoformat() if s.created_at else None,
        }
        for s in res.scalars().all()
    ]


@router.delete("/sessions/{session_id}")
async def revoke_specific_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> dict[str, str]:
    """Remotely sign out a single device session owned by the caller."""
    sess = await db.scalar(
        select(UserSession).where(UserSession.id == session_id, UserSession.user_id == ctx.user.id)
    )
    if sess is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    sess.is_revoked = True
    sess.revoked_at = datetime.now(timezone.utc)
    await db.commit()
    await get_state_store().set_json(f"revoked_sess:{sess.id}", {"revoked": True}, ttl_seconds=86400)
    return {"message": "Device session revoked."}


@router.get("/login-history")
async def get_my_login_history(
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> list[dict[str, object]]:
    """Return recent login attempts and suspicious IP notifications."""
    res = await db.execute(
        select(LoginAttempt)
        .where(LoginAttempt.user_id == ctx.user.id)
        .order_by(LoginAttempt.created_at.desc())
        .limit(25)
    )
    return [
        {
            "id": a.id,
            "ip_address": a.ip_address,
            "user_agent": a.user_agent,
            "success": a.success,
            "suspicious": a.suspicious,
            "reason": a.reason,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in res.scalars().all()
    ]


@router.post("/verify-email")
async def verify_email_address(
    payload: VerifyEmailRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Verify a user's email address using a one-time hashed token."""
    th = hash_opaque_token(payload.token.strip())
    rec = await db.scalar(
        select(AuthActionToken).where(
            AuthActionToken.token_hash == th,
            AuthActionToken.purpose == "verify_email",
            AuthActionToken.used.is_(False),
        )
    )
    now = datetime.now(timezone.utc)
    if rec is None:
        raise HTTPException(status_code=400, detail="Invalid or already used verification token.")
    exp = rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc)
    if exp <= now:
        raise HTTPException(status_code=400, detail="Verification token expired.")

    user = await db.scalar(select(User).where(User.id == rec.user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    user.email_verified = True
    rec.used = True
    await db.commit()
    return {"message": "Email verified successfully."}


@router.post("/forgot-password")
async def forgot_password(
    payload: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Generate a short-lived password reset token without leaking email existence."""
    user = await db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    reset_tok = ""
    if user is not None and user.is_active:
        reset_tok = await create_action_token(db, user.id, "reset_password", ttl_minutes=20)
    resp = {"message": "If an account exists for that email, a password reset link has been prepared."}
    if reset_tok and settings.app_env != "production":
        resp["dev_reset_token"] = reset_tok
    return resp


@router.post("/reset-password")
async def reset_password(
    payload: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Reset password via one-time token and immediately revoke all active device sessions."""
    th = hash_opaque_token(payload.token.strip())
    rec = await db.scalar(
        select(AuthActionToken).where(
            AuthActionToken.token_hash == th,
            AuthActionToken.purpose == "reset_password",
            AuthActionToken.used.is_(False),
        )
    )
    now = datetime.now(timezone.utc)
    if rec is None:
        raise HTTPException(status_code=400, detail="Invalid or already used password reset token.")
    exp = rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc)
    if exp <= now:
        raise HTTPException(status_code=400, detail="Password reset token expired.")

    user = await db.scalar(select(User).where(User.id == rec.user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    user.hashed_password = await hash_password_async(payload.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    rec.used = True
    await db.commit()
    await revoke_all_user_sessions(db, user.id)
    return {"message": "Password reset complete. All prior sessions have been signed out."}


@router.post("/mfa/setup")
async def setup_mfa_totp(
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> dict[str, str]:
    """Provision a TOTP secret and otpauth provisioning URI for authenticator apps."""
    secret = pyotp.random_base32()
    ctx.user.mfa_secret = secret
    await db.commit()
    uri = pyotp.totp.TOTP(secret).provisioning_uri(name=ctx.user.email, issuer_name="ShopEase SaaS")
    return {"secret": secret, "otpauth_uri": uri}


@router.post("/mfa/verify", response_model=TokenResponse)
async def verify_mfa_code(
    payload: MFAVerifyRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Enable MFA (when authenticated) OR exchange login MFA challenge + TOTP code for full cookies."""
    if payload.challenge_token.strip():
        decoded = decode_access_token(payload.challenge_token.strip(), settings)
        if decoded.get("typ") != "mfa_challenge":
            raise HTTPException(status_code=401, detail="Invalid MFA challenge token.")
        user = await db.scalar(select(User).where(User.id == decoded.get("uid")))
        if user is None or not user.mfa_secret:
            raise HTTPException(status_code=401, detail="MFA challenge user invalid.")
        if not pyotp.TOTP(user.mfa_secret).verify(payload.code.strip(), valid_window=1):
            raise HTTPException(status_code=401, detail="Invalid authenticator code.")

        membership = await resolve_user_membership(db, user)
        if membership is None:
            raise HTTPException(status_code=403, detail="No active workspace membership.")
        tenant, role = membership
        ip, ua = _client_meta(request)
        access, raw_refresh, csrf, _ = await issue_session_tokens(
            db, user=user, tenant_id=tenant.id, role=role, ip_address=ip, user_agent=ua, settings=settings
        )
        set_auth_cookies(response, access, raw_refresh, csrf, settings)
        return TokenResponse(
            access_token=access,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            role=role,
            permissions=sorted(get_permissions_for_role(role)),
            tenant_id=tenant.id,
            tenant_name=tenant.name,
            email_verified=user.email_verified,
        )

    # Otherwise verify enrollment using active caller session
    ctx = await get_current_tenant_context(request=request, db=db, settings=settings)
    if not ctx.user.mfa_secret:
        raise HTTPException(status_code=400, detail="Start two-step verification setup before entering a code.")
    if not pyotp.TOTP(ctx.user.mfa_secret).verify(payload.code.strip(), valid_window=1):
        raise HTTPException(status_code=400, detail="That verification code did not match. Please try again.")
    ctx.user.mfa_enabled = True
    await db.commit()
    return TokenResponse(
        username=ctx.user.username,
        email=ctx.user.email,
        full_name=ctx.user.full_name,
        role=ctx.role,
        permissions=sorted(get_permissions_for_role(ctx.role)),
        tenant_id=ctx.tenant_id,
        tenant_name=ctx.tenant.name,
        email_verified=ctx.user.email_verified,
    )


@router.post("/mfa/disable")
async def disable_mfa(
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> dict[str, str]:
    """Disable TOTP MFA for the authenticated user."""
    ctx.user.mfa_enabled = False
    ctx.user.mfa_secret = ""
    await db.commit()
    return {"message": "Multi-factor authentication disabled."}


@router.get("/oauth/google/url")
async def get_google_oauth_url(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    """Return Google OAuth authorization endpoint when GOOGLE_CLIENT_ID is configured."""
    if not settings.google_client_id.strip():
        return {
            "configured": False,
            "mode": "unconfigured",
            "note": "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env to enable Google Sign-In.",
        }
    return {
        "configured": True,
        "client_id": settings.google_client_id.strip(),
        "auth_url": f"https://accounts.google.com/o/oauth2/v2/auth?client_id={settings.google_client_id.strip()}&response_type=id_token&scope=openid%20email%20profile",
    }


@router.post("/oauth/google/callback", response_model=TokenResponse)
async def google_oauth_callback(
    payload: GoogleOAuthCallbackRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Verify Google ID token via Google tokeninfo API and sign in / provision workspace."""
    if not settings.google_client_id.strip():
        raise HTTPException(
            status_code=501,
            detail="Google OAuth is not configured on this server (set GOOGLE_CLIENT_ID).",
        )
    async with httpx.AsyncClient(timeout=8.0) as client:
        info_resp = await client.get(
            "https://oauth2.googleapis.com/tokeninfo", params={"id_token": payload.id_token}
        )
    if info_resp.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid Google ID token.")
    claims = info_resp.json()
    if claims.get("aud") != settings.google_client_id.strip():
        raise HTTPException(status_code=401, detail="Google token audience mismatch.")

    email = str(claims.get("email", "")).lower().strip()
    sub = str(claims.get("sub", "")).strip()
    if not email or not claims.get("email_verified"):
        raise HTTPException(status_code=401, detail="Verified Google email is required.")

    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        biz = payload.business_name.strip() or f"{claims.get('name', 'ShopEase')} Workspace"
        tenant = Tenant(name=biz, slug=f"{_slugify(biz)}-{secrets.token_hex(2)}", plan="starter")
        user = User(
            username=re.sub(r"[^a-zA-Z0-9_.-]", "", email.split("@")[0])[:40] + f"_{secrets.token_hex(2)}",
            email=email,
            full_name=str(claims.get("name", email)),
            hashed_password=await hash_password_async(secrets.token_urlsafe(32)),
            role="business_owner",
            is_active=True,
            email_verified=True,
            oauth_provider="google",
            oauth_subject=sub,
        )
        db.add_all([tenant, user])
        await db.flush()
        db.add(TenantMember(tenant_id=tenant.id, user_id=user.id, role="business_owner", is_available=True))
        await db.commit()

    membership = await resolve_user_membership(db, user)
    if membership is None:
        raise HTTPException(status_code=403, detail="Workspace membership not active.")
    tenant, role = membership
    ip, ua = _client_meta(request)
    access, raw_refresh, csrf, _ = await issue_session_tokens(
        db, user=user, tenant_id=tenant.id, role=role, ip_address=ip, user_agent=ua, settings=settings
    )
    set_auth_cookies(response, access, raw_refresh, csrf, settings)
    return TokenResponse(
        access_token=access,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=role,
        permissions=sorted(get_permissions_for_role(role)),
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        email_verified=user.email_verified,
    )


@router.post("/passkeys/challenge")
async def create_passkey_challenge(
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> dict[str, str]:
    """Generate a cryptographic WebAuthn passkey challenge bound to the user."""
    challenge = secrets.token_urlsafe(32)
    await get_state_store().set_json(f"passkey_chal:{ctx.user.id}", {"challenge": challenge}, ttl_seconds=300)
    return {"challenge": challenge, "rp_id": "shopease", "user_id": ctx.user.id}


@router.post("/passkeys/register", status_code=201)
async def register_passkey(
    payload: PasskeyRegisterRequest,
    db: AsyncSession = Depends(get_db),
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> dict[str, object]:
    """Persist an optional WebAuthn passkey public credential for the caller."""
    rec = WebAuthnPasskey(
        user_id=ctx.user.id,
        credential_id=payload.credential_id.strip(),
        public_key_b64=payload.public_key_b64.strip(),
        label=payload.label.strip(),
    )
    db.add(rec)
    await db.commit()
    return {"message": "Passkey registered.", "id": rec.id, "label": rec.label}


@router.get("/me")
async def get_authenticated_profile(
    ctx: TenantContext = Depends(get_current_tenant_context),
) -> dict[str, object]:
    """Return profile, permissions, and active tenant workspace metadata."""
    return {
        "user_id": ctx.user.id,
        "username": ctx.user.username,
        "email": ctx.user.email,
        "full_name": ctx.user.full_name,
        "role": ctx.role,
        "permissions": sorted(get_permissions_for_role(ctx.role)),
        "email_verified": ctx.user.email_verified,
        "mfa_enabled": ctx.user.mfa_enabled,
        "session_id": ctx.session_id,
        "tenant_id": ctx.tenant.id,
        "tenant_name": ctx.tenant.name,
        "plan": ctx.tenant.plan,
    }
