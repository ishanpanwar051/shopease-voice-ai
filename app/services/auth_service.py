"""Enterprise Authentication, Argon2id/Bcrypt, HttpOnly Cookie Sessions, Refresh Rotation & 7-Role RBAC."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import asyncio
import hashlib
import hmac
import logging
import os
import secrets
import uuid
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db.database import get_db, get_read_db
from app.db.models import (
    DEFAULT_TENANT_ID,
    AgentConfiguration,
    AuthActionToken,
    AuditLog,
    LoginAttempt,
    Notification,
    RefreshTokenRecord,
    Subscription,
    Tenant,
    TenantMember,
    User,
    UserSession,
)
from app.services.state_store import get_state_store

logger = logging.getLogger(__name__)
_argon2 = PasswordHasher()
_HYDRATE_LOCK = asyncio.Lock()


def _is_ephemeral_serverless_sqlite(settings: Settings) -> bool:
    """Return True only when running SQLite inside ephemeral /tmp serverless containers."""
    url = (settings.database_url or "").strip().lower()
    return url.startswith("sqlite") and (
        "////tmp/" in url or ":///tmp/" in url or os.environ.get("VERCEL") == "1"
    )

ACCESS_COOKIE_NAME = "shopease_access"
REFRESH_COOKIE_NAME = "shopease_refresh"
CSRF_COOKIE_NAME = "shopease_csrf"

ROLE_ALIASES: dict[str, str] = {
    "owner": "business_owner",
    "admin": "org_admin",
    "supervisor": "manager",
    "agent": "support_agent",
}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "super_admin": {
        "platform:superadmin",
        "crm:read",
        "crm:write",
        "orders:read",
        "orders:write",
        "refunds:approve",
        "tickets:write",
        "kb:write",
        "analytics:read",
        "team:manage",
        "billing:manage",
        "settings:write",
        "voice:outbound",
        "audit:read",
    },
    "business_owner": {
        "crm:read",
        "crm:write",
        "orders:read",
        "orders:write",
        "refunds:approve",
        "tickets:write",
        "kb:write",
        "analytics:read",
        "team:manage",
        "billing:manage",
        "settings:write",
        "voice:outbound",
        "audit:read",
    },
    "org_admin": {
        "crm:read",
        "crm:write",
        "orders:read",
        "orders:write",
        "refunds:approve",
        "tickets:write",
        "kb:write",
        "analytics:read",
        "team:manage",
        "settings:write",
        "voice:outbound",
        "audit:read",
    },
    "manager": {
        "crm:read",
        "crm:write",
        "orders:read",
        "orders:write",
        "refunds:approve",
        "tickets:write",
        "kb:write",
        "analytics:read",
        "voice:outbound",
        "audit:read",
    },
    "support_agent": {
        "crm:read",
        "crm:write",
        "orders:read",
        "orders:write",
        "tickets:write",
        "analytics:read",
        "voice:outbound",
    },
    "analyst": {
        "crm:read",
        "orders:read",
        "analytics:read",
        "audit:read",
    },
    "read_only": {
        "crm:read",
        "orders:read",
        "analytics:read",
    },
}


def normalize_role(role: str) -> str:
    """Normalize legacy role names ('owner', 'admin', 'agent') to the 7 enterprise roles."""
    cleaned = role.strip().lower()
    return ROLE_ALIASES.get(cleaned, cleaned)


def get_permissions_for_role(role: str) -> set[str]:
    """Return granted permission strings for a normalized role."""
    return ROLE_PERMISSIONS.get(normalize_role(role), set())


@dataclass
class TenantContext:
    """Resolved authenticated user + tenant workspace + enterprise role + session ID."""

    user: User
    tenant: Tenant
    tenant_id: str
    role: str
    session_id: str = ""
    permissions: set[str] | None = None


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _argon2.hash(plain_password)


async def hash_password_async(plain_password: str) -> str:
    """Offload CPU-heavy Argon2id hashing to a thread pool so the event loop stays responsive."""
    return await asyncio.to_thread(hash_password, plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify plaintext password against Argon2id or legacy bcrypt hashes."""
    try:
        if hashed_password.startswith("$argon2"):
            return _argon2.verify(hashed_password, plain_password)
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except (ValueError, VerifyMismatchError):
        return False


async def verify_password_async(plain_password: str, hashed_password: str) -> bool:
    """Offload CPU-heavy Argon2id/bcrypt verification to a thread pool."""
    return await asyncio.to_thread(verify_password, plain_password, hashed_password)


def hash_opaque_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of opaque refresh/reset/verification tokens."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(
    subject: str,
    role: str,
    tenant_id: str = DEFAULT_TENANT_ID,
    user_id: str = "",
    session_id: str = "",
    settings: Settings | None = None,
    tenant_name: str = "",
    email: str = "",
    full_name: str = "",
) -> str:
    """Issue a short-lived signed JWT access token scoped to user + tenant + role + session."""
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=cfg.access_token_expire_minutes)
    norm_role = normalize_role(role)
    payload = {
        "sub": subject,
        "uid": user_id,
        "tid": tenant_id,
        "role": norm_role,
        "sid": session_id,
        "perms": sorted(get_permissions_for_role(norm_role)),
        "typ": "access",
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    if tenant_name:
        payload["tname"] = tenant_name
    if email:
        payload["email"] = email
    if full_name:
        payload["fname"] = full_name
    return jwt.encode(payload, cfg.jwt_secret_key, algorithm=cfg.jwt_algorithm)


def _create_refresh_secret(
    user: User,
    tenant_id: str,
    tenant_name: str,
    role: str,
    session_id: str,
    family_id: str,
    settings: Settings,
) -> str:
    """Issue opaque refresh secret on persistent DBs, or signed JWT fallback on ephemeral serverless SQLite."""
    if not _is_ephemeral_serverless_sqlite(settings):
        return secrets.token_urlsafe(48)
    now = datetime.now(timezone.utc)
    expire = now + timedelta(days=settings.refresh_token_expire_days)
    token = jwt.encode(
        {
            "sub": user.username,
            "uid": user.id,
            "tid": tenant_id,
            "tname": tenant_name,
            "email": user.email,
            "fname": user.full_name,
            "role": normalize_role(role),
            "sid": session_id,
            "fid": family_id,
            "typ": "refresh",
            "jti": secrets.token_hex(12),
            "iat": int(now.timestamp()),
            "exp": int(expire.timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return f"sv1.{token}"


async def _ensure_serverless_principal(
    db: AsyncSession,
    *,
    username: str,
    user_id: str,
    tenant_id: str,
    tenant_name: str,
    email: str,
    full_name: str,
    role: str,
    session_id: str,
    expires_at: datetime | None = None,
) -> None:
    """Hydrate tenant, user, membership, and session rows into container-local /tmp SQLite from verified JWT claims."""
    async with _HYDRATE_LOCK:
        try:
            tenant = await db.scalar(select(Tenant).where(Tenant.id == tenant_id))
            if tenant is None:
                slug_base = "".join(ch if ch.isalnum() else "-" for ch in (tenant_name or tenant_id).lower()).strip("-") or "workspace"
                tenant = Tenant(
                    id=tenant_id,
                    name=tenant_name or "ShopEase Workspace",
                    slug=f"{slug_base[:60]}-{tenant_id[:6]}",
                    plan="starter",
                    status="active",
                )
                db.add(tenant)
                await db.flush()
                db.add(AgentConfiguration(tenant_id=tenant.id, business_name=tenant.name))
                db.add(
                    Subscription(
                        tenant_id=tenant.id,
                        plan_name="starter",
                        monthly_call_limit=500,
                        monthly_ticket_limit=1000,
                    )
                )

            user = await db.scalar(select(User).where(User.username == username))
            if user is None:
                norm_role = normalize_role(role or "business_owner")
                user = User(
                    id=user_id or str(uuid.uuid4()),
                    username=username,
                    email=(email or f"{username}@shopease.local").lower(),
                    full_name=full_name or username,
                    hashed_password=await hash_password_async(secrets.token_urlsafe(24)),
                    role=norm_role,
                    is_active=True,
                    email_verified=True,
                )
                db.add(user)
                await db.flush()

            membership = await resolve_user_membership(db, user, tenant.id)
            if membership is None:
                norm_role = normalize_role(role or user.role or "business_owner")
                db.add(
                    TenantMember(
                        tenant_id=tenant.id,
                        user_id=user.id,
                        role=norm_role,
                        is_available=True,
                    )
                )
                await db.flush()

            if session_id:
                sess = await db.scalar(select(UserSession).where(UserSession.id == session_id))
                if sess is None:
                    db.add(
                        UserSession(
                            id=session_id,
                            tenant_id=tenant.id,
                            user_id=user.id,
                            device_label="Serverless Web Session",
                            expires_at=expires_at or (datetime.now(timezone.utc) + timedelta(days=7)),
                        )
                    )
            await db.commit()
        except IntegrityError:
            await db.rollback()


def create_mfa_challenge_token(user_id: str, settings: Settings | None = None) -> str:
    """Issue a 5-minute MFA verification challenge token."""
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "uid": user_id,
            "typ": "mfa_challenge",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        },
        cfg.jwt_secret_key,
        algorithm=cfg.jwt_algorithm,
    )


def decode_access_token(token: str, settings: Settings | None = None) -> dict:
    """Decode and validate a JWT access or MFA challenge token."""
    cfg = settings or get_settings()
    try:
        return jwt.decode(token, cfg.jwt_secret_key, algorithms=[cfg.jwt_algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def create_ws_stream_token(
    tenant_id: str,
    call_sid: str,
    settings: Settings | None = None,
) -> str:
    """Issue a short-lived signed token authorizing Twilio/Browser Media Streams WebSocket sessions."""
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "tid": tenant_id,
            "sid": call_sid,
            "typ": "ws_stream",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=2)).timestamp()),
        },
        cfg.jwt_secret_key,
        algorithm=cfg.jwt_algorithm,
    )


def decode_ws_stream_token(token: str, settings: Settings | None = None) -> dict | None:
    """Decode and verify a signed Media Streams WebSocket token without raising HTTP exceptions."""
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(token.strip(), cfg.jwt_secret_key, algorithms=[cfg.jwt_algorithm])
        if payload.get("typ") != "ws_stream" or not payload.get("tid"):
            return None
        return payload
    except jwt.PyJWTError:
        return None


def set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    """Set HttpOnly access & refresh cookies alongside readable double-submit CSRF cookie."""
    secure_flag = bool(settings.cookie_secure or settings.app_env.lower() == "production")
    samesite = settings.cookie_samesite
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=secure_flag,
        samesite=samesite,
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=secure_flag,
        samesite=samesite,
        max_age=settings.refresh_token_expire_days * 86400,
        path="/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=secure_flag,
        samesite=samesite,
        max_age=settings.refresh_token_expire_days * 86400,
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    """Clear authentication & CSRF cookies on logout."""
    response.delete_cookie(ACCESS_COOKIE_NAME, path="/")
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/auth")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")


async def authenticate_user(db: AsyncSession, login_identifier: str, password: str) -> User | None:
    """Simple username/email + password helper preserved for backward compatibility."""
    user, err = await authenticate_with_security(db, login_identifier, password, "", "")
    if err:
        return None
    return user


authenticate_admin = authenticate_user


async def authenticate_with_security(
    db: AsyncSession,
    login_identifier: str,
    password: str,
    ip_address: str,
    user_agent: str,
    settings: Settings | None = None,
) -> tuple[User | None, str]:
    """Authenticate user with progressive lockout and suspicious device detection."""
    cfg = settings or get_settings()
    cleaned = login_identifier.strip()
    result = await db.execute(
        select(User).where(or_(User.username == cleaned, User.email == cleaned.lower()))
    )
    user = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if user is None or not user.is_active:
        db.add(
            LoginAttempt(
                login_identifier=cleaned[:160],
                ip_address=ip_address[:64],
                user_agent=user_agent[:255],
                success=False,
                reason="unknown_or_inactive",
            )
        )
        await db.commit()
        return None, "Invalid credentials."

    if user.locked_until is not None:
        locked_until = (
            user.locked_until
            if user.locked_until.tzinfo is not None
            else user.locked_until.replace(tzinfo=timezone.utc)
        )
        if locked_until > now:
            return None, "Account temporarily locked due to repeated failed login attempts."

    if not await verify_password_async(password, user.hashed_password):
        user.failed_login_attempts += 1
        reason = "bad_password"
        if user.failed_login_attempts >= cfg.max_failed_logins:
            user.locked_until = now + timedelta(minutes=cfg.lockout_minutes)
            reason = "account_locked"
        db.add(
            LoginAttempt(
                user_id=user.id,
                login_identifier=cleaned[:160],
                ip_address=ip_address[:64],
                user_agent=user_agent[:255],
                success=False,
                reason=reason,
            )
        )
        await db.commit()
        if reason == "account_locked":
            return None, f"Account locked for {cfg.lockout_minutes} minutes after failed attempts."
        return None, "Invalid credentials."

    user.failed_login_attempts = 0
    user.locked_until = None

    # Suspicious login check: compare with prior successful logins
    prior_res = await db.execute(
        select(LoginAttempt)
        .where(LoginAttempt.user_id == user.id, LoginAttempt.success.is_(True))
        .order_by(LoginAttempt.id.desc())
        .limit(5)
    )
    priors = list(prior_res.scalars().all())
    known_ips = {p.ip_address for p in priors if p.ip_address}
    is_suspicious = bool(priors and ip_address and ip_address not in known_ips)

    membership = await resolve_user_membership(db, user)
    tenant_id = membership[0].id if membership else None

    db.add(
        LoginAttempt(
            tenant_id=tenant_id,
            user_id=user.id,
            login_identifier=cleaned[:160],
            ip_address=ip_address[:64],
            user_agent=user_agent[:255],
            success=True,
            suspicious=is_suspicious,
            reason="new_ip_detected" if is_suspicious else "ok",
        )
    )
    if is_suspicious and tenant_id:
        db.add(
            Notification(
                tenant_id=tenant_id,
                user_id=user.id,
                title="Suspicious login from unfamiliar IP",
                message=f"User {user.username} signed in from IP {ip_address} ({user_agent[:80]}).",
            )
        )
    await db.commit()
    return user, ""


async def issue_session_tokens(
    db: AsyncSession,
    user: User,
    tenant_id: str,
    role: str,
    ip_address: str,
    user_agent: str,
    settings: Settings,
) -> tuple[str, str, str, UserSession]:
    """Create persistent UserSession + rotating refresh token family + access JWT."""
    now = datetime.now(timezone.utc)
    tenant_name = await db.scalar(select(Tenant.name).where(Tenant.id == tenant_id)) or ""
    session = UserSession(
        tenant_id=tenant_id,
        user_id=user.id,
        device_label=(user_agent or "API Client")[:120],
        ip_address=ip_address[:64],
        user_agent=user_agent[:255],
        expires_at=now + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(session)
    await db.flush()

    family_id = str(uuid.uuid4())
    raw_refresh = _create_refresh_secret(
        user, tenant_id, tenant_name, role, session.id, family_id, settings
    )
    db.add(
        RefreshTokenRecord(
            session_id=session.id,
            family_id=family_id,
            token_hash=hash_opaque_token(raw_refresh),
            expires_at=now + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    await db.commit()

    access = create_access_token(
        subject=user.username,
        role=role,
        tenant_id=tenant_id,
        user_id=user.id,
        session_id=session.id,
        settings=settings,
        tenant_name=tenant_name,
        email=user.email,
        full_name=user.full_name,
    )
    csrf_token = secrets.token_urlsafe(24)
    return access, raw_refresh, csrf_token, session


async def rotate_refresh_token(
    db: AsyncSession,
    raw_refresh_token: str,
    settings: Settings,
) -> tuple[str, str, str, User, Tenant, str, str]:
    """Rotate refresh token strictly once; revoke entire token family & session on reuse."""
    token_hash = hash_opaque_token(raw_refresh_token)
    rec = await db.scalar(
        select(RefreshTokenRecord).where(RefreshTokenRecord.token_hash == token_hash)
    )
    now = datetime.now(timezone.utc)
    if rec is None:
        if _is_ephemeral_serverless_sqlite(settings) and raw_refresh_token.startswith("sv1."):
            try:
                rpayload = jwt.decode(
                    raw_refresh_token[4:], settings.jwt_secret_key, algorithms=[settings.jwt_algorithm]
                )
            except jwt.PyJWTError as exc:
                raise HTTPException(status_code=401, detail="Invalid refresh token.") from exc
            if rpayload.get("typ") != "refresh" or not rpayload.get("sub") or not rpayload.get("tid"):
                raise HTTPException(status_code=401, detail="Invalid refresh token.")
            sid = str(rpayload.get("sid") or "")
            if sid and await get_state_store().get_json(f"revoked_sess:{sid}"):
                raise HTTPException(status_code=401, detail="Session expired or revoked.")
            if sid:
                existing_sess = await db.scalar(select(UserSession).where(UserSession.id == sid))
                if existing_sess is not None and existing_sess.is_revoked:
                    raise HTTPException(status_code=401, detail="Session expired or revoked.")
            await _ensure_serverless_principal(
                db,
                username=str(rpayload["sub"]),
                user_id=str(rpayload.get("uid") or ""),
                tenant_id=str(rpayload["tid"]),
                tenant_name=str(rpayload.get("tname") or ""),
                email=str(rpayload.get("email") or ""),
                full_name=str(rpayload.get("fname") or ""),
                role=str(rpayload.get("role") or "business_owner"),
                session_id=sid,
            )
            user = await db.scalar(select(User).where(User.username == str(rpayload["sub"])))
            membership = (
                await resolve_user_membership(db, user, str(rpayload["tid"]))
                if user is not None
                else None
            )
            if user is None or not user.is_active or membership is None:
                raise HTTPException(status_code=401, detail="Session user inactive or missing.")
            tenant, role = membership
            family_id = str(rpayload.get("fid") or uuid.uuid4())
            new_refresh = _create_refresh_secret(
                user, tenant.id, tenant.name, role, sid, family_id, settings
            )
            if sid:
                try:
                    db.add_all(
                        [
                            RefreshTokenRecord(
                                session_id=sid,
                                family_id=family_id,
                                token_hash=token_hash,
                                is_used=True,
                                expires_at=now + timedelta(days=settings.refresh_token_expire_days),
                            ),
                            RefreshTokenRecord(
                                session_id=sid,
                                family_id=family_id,
                                token_hash=hash_opaque_token(new_refresh),
                                expires_at=now + timedelta(days=settings.refresh_token_expire_days),
                            ),
                        ]
                    )
                    await db.commit()
                except IntegrityError:
                    await db.rollback()
            new_access = create_access_token(
                subject=user.username,
                role=role,
                tenant_id=tenant.id,
                user_id=user.id,
                session_id=sid,
                settings=settings,
                tenant_name=tenant.name,
                email=user.email,
                full_name=user.full_name,
            )
            return new_access, new_refresh, secrets.token_urlsafe(24), user, tenant, role, sid
        raise HTTPException(status_code=401, detail="Invalid refresh token.")

    session = await db.scalar(select(UserSession).where(UserSession.id == rec.session_id))
    if session is None:
        raise HTTPException(status_code=401, detail="Session does not exist.")

    if rec.is_used or rec.is_revoked:
        # Refresh token reuse detected -> revoke entire family & kill session immediately
        await db.execute(
            update(RefreshTokenRecord)
            .where(RefreshTokenRecord.family_id == rec.family_id)
            .values(is_revoked=True)
        )
        session.is_revoked = True
        session.revoked_at = now
        db.add(
            AuditLog(
                tenant_id=session.tenant_id,
                actor_user_id=session.user_id,
                actor_name="security-engine",
                action="auth.refresh_token_reuse_detected",
                resource_type="user_session",
                resource_id=session.id,
            )
        )
        await db.commit()
        await get_state_store().set_json(f"revoked_sess:{session.id}", {"revoked": True}, ttl_seconds=86400)
        raise HTTPException(
            status_code=401,
            detail="Refresh token reuse detected. All sessions in family revoked; please sign in again.",
        )

    rec_exp = rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc)
    if session.is_revoked or rec_exp <= now:
        raise HTTPException(status_code=401, detail="Session expired or revoked.")

    user = await db.scalar(select(User).where(User.id == session.user_id))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User inactive or missing.")

    membership = await resolve_user_membership(db, user, session.tenant_id)
    if membership is None:
        raise HTTPException(status_code=403, detail="Tenant membership no longer active.")
    tenant, role = membership

    # Rotate: mark current token used and insert new token in same family
    rec.is_used = True
    session.last_seen_at = now
    new_refresh = _create_refresh_secret(
        user, tenant.id, tenant.name, role, session.id, rec.family_id, settings
    )
    db.add(
        RefreshTokenRecord(
            session_id=session.id,
            family_id=rec.family_id,
            token_hash=hash_opaque_token(new_refresh),
            expires_at=now + timedelta(days=settings.refresh_token_expire_days),
        )
    )
    await db.commit()

    new_access = create_access_token(
        subject=user.username,
        role=role,
        tenant_id=tenant.id,
        user_id=user.id,
        session_id=session.id,
        settings=settings,
        tenant_name=tenant.name,
        email=user.email,
        full_name=user.full_name,
    )
    new_csrf = secrets.token_urlsafe(24)
    return new_access, new_refresh, new_csrf, user, tenant, role, session.id


async def revoke_all_user_sessions(db: AsyncSession, user_id: str) -> int:
    """Revoke every active session & refresh token belonging to a user."""
    now = datetime.now(timezone.utc)
    sessions = list(
        (
            await db.execute(
                select(UserSession).where(UserSession.user_id == user_id, UserSession.is_revoked.is_(False))
            )
        ).scalars().all()
    )
    store = get_state_store()
    for sess in sessions:
        sess.is_revoked = True
        sess.revoked_at = now
        await db.execute(
            update(RefreshTokenRecord)
            .where(RefreshTokenRecord.session_id == sess.id)
            .values(is_revoked=True)
        )
        await store.set_json(f"revoked_sess:{sess.id}", {"revoked": True}, ttl_seconds=86400)
    await db.commit()
    return len(sessions)


async def create_action_token(db: AsyncSession, user_id: str, purpose: str, ttl_minutes: int = 30) -> str:
    """Issue a one-time hashed token for email verification or password reset."""
    raw = secrets.token_urlsafe(32)
    db.add(
        AuthActionToken(
            user_id=user_id,
            purpose=purpose,
            token_hash=hash_opaque_token(raw),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes),
        )
    )
    await db.commit()
    return raw


async def resolve_user_membership(
    db: AsyncSession, user: User, preferred_tenant_id: str | None = None
) -> tuple[Tenant, str] | None:
    """Fetch user's active Tenant and normalized enterprise membership role."""
    stmt = (
        select(TenantMember, Tenant)
        .join(Tenant, TenantMember.tenant_id == Tenant.id)
        .where(TenantMember.user_id == user.id)
    )
    if preferred_tenant_id:
        stmt = stmt.where(TenantMember.tenant_id == preferred_tenant_id)
    result = await db.execute(stmt.limit(1))
    row = result.first()
    if row is None:
        return None
    member, tenant = row
    return tenant, normalize_role(member.role)


async def _resolve_tenant_context(
    request: Request,
    db: AsyncSession,
    settings: Settings,
) -> TenantContext:
    """Validate Bearer JWT or HttpOnly Cookie (+ CSRF header), session status, and tenant membership."""
    auth_header = request.headers.get("Authorization", "")
    token = ""
    auth_mode = ""

    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        auth_mode = "bearer"
    elif ACCESS_COOKIE_NAME in request.cookies:
        token = request.cookies.get(ACCESS_COOKIE_NAME, "").strip()
        auth_mode = "cookie"

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if auth_mode == "cookie" and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
        csrf_header = request.headers.get("X-CSRF-Token", "")
        if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF verification failed.")

    payload = decode_access_token(token, settings)
    if payload.get("typ") not in (None, "access"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type.")

    serverless_sqlite = _is_ephemeral_serverless_sqlite(settings)
    session_id = str(payload.get("sid") or "")
    if session_id:
        if await get_state_store().get_json(f"revoked_sess:{session_id}"):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session revoked.")
        sess = await db.scalar(select(UserSession).where(UserSession.id == session_id))
        if sess is None:
            if not serverless_sqlite:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or revoked.")
        elif sess.is_revoked:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or revoked.")

    username = payload.get("sub")
    if not username:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload.")

    user = await db.scalar(select(User).where(User.username == username))
    if serverless_sqlite and (
        user is None
        or await resolve_user_membership(db, user, payload.get("tid")) is None
        or (session_id and await db.scalar(select(UserSession).where(UserSession.id == session_id)) is None)
    ):
        await _ensure_serverless_principal(
            db,
            username=str(username),
            user_id=str(payload.get("uid") or ""),
            tenant_id=str(payload.get("tid") or DEFAULT_TENANT_ID),
            tenant_name=str(payload.get("tname") or ""),
            email=str(payload.get("email") or ""),
            full_name=str(payload.get("fname") or ""),
            role=str(payload.get("role") or "business_owner"),
            session_id=session_id,
        )
        user = await db.scalar(select(User).where(User.username == username))

    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive.")

    membership = await resolve_user_membership(db, user, payload.get("tid"))
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tenant membership not active.")

    tenant, norm_role = membership
    return TenantContext(
        user=user,
        tenant=tenant,
        tenant_id=tenant.id,
        role=norm_role,
        session_id=session_id,
        permissions=get_permissions_for_role(norm_role),
    )


async def get_current_tenant_context(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TenantContext:
    """Primary-DB tenant authentication dependency (for transactional write/mixed endpoints)."""
    return await _resolve_tenant_context(request, db, settings)


async def get_read_tenant_context(
    request: Request,
    db: AsyncSession = Depends(get_read_db),
    settings: Settings = Depends(get_settings),
) -> TenantContext:
    """Read-replica tenant authentication dependency sharing the route's get_read_db session."""
    return await _resolve_tenant_context(request, db, settings)


async def get_current_admin(ctx: TenantContext = Depends(get_current_tenant_context)) -> User:
    """Enforce admin/owner/agent authenticated access."""
    if ctx.role not in ROLE_PERMISSIONS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions.")
    return ctx.user


def require_roles(*allowed_roles: str):
    """Factory dependency enforcing normalized enterprise roles (with legacy aliases)."""
    normalized_allowed = {normalize_role(r) for r in allowed_roles} | {"super_admin"}

    async def _checker(ctx: TenantContext = Depends(get_current_tenant_context)) -> TenantContext:
        if normalize_role(ctx.role) not in normalized_allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{ctx.role}' lacks permission for this action.",
            )
        return ctx

    return _checker


def require_permissions(*required_perms: str, read_only: bool = False):
    """Factory dependency enforcing fine-grained server-side RBAC permissions."""
    ctx_dep = get_read_tenant_context if read_only else get_current_tenant_context

    async def _perm_checker(ctx: TenantContext = Depends(ctx_dep)) -> TenantContext:
        granted = ctx.permissions if ctx.permissions is not None else get_permissions_for_role(ctx.role)
        missing = [p for p in required_perms if p not in granted]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission(s): {', '.join(missing)}",
            )
        return ctx

    return _perm_checker
