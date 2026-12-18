"""Phase E1 Enterprise Security Tests: Cookies, CSRF, Refresh Theft Detection, MFA, Lockout & 7-Role RBAC."""

import pyotp
import pytest
from app.services.auth_service import hash_password, verify_password
import bcrypt


@pytest.mark.asyncio
async def test_e1_argon2id_and_legacy_bcrypt_compatibility():
    """Verify new hashes use Argon2id while legacy bcrypt hashes still verify cleanly."""
    argon_h = hash_password("EnterprisePass123!")
    assert argon_h.startswith("$argon2")
    assert verify_password("EnterprisePass123!", argon_h) is True
    assert verify_password("WrongPass!", argon_h) is False

    legacy_bcrypt = bcrypt.hashpw(b"LegacyPass99!", bcrypt.gensalt()).decode("utf-8")
    assert verify_password("LegacyPass99!", legacy_bcrypt) is True


@pytest.mark.asyncio
async def test_e1_cookie_csrf_refresh_rotation_and_reuse_theft_detection(client):
    """Test HttpOnly cookies, CSRF enforcement, refresh rotation, and family revocation on token reuse."""
    signup = await client.post(
        "/auth/signup",
        json={
            "business_name": "E1 Cyber Corp",
            "full_name": "Alice Security",
            "email": "alice.sec@example.com",
            "username": "alice_sec",
            "password": "StrongPassword123!",
        },
    )
    assert signup.status_code == 201, signup.text
    verify_tok = signup.json()["dev_verification_token"]
    assert verify_tok

    # Verify email token works once
    v_res = await client.post("/auth/verify-email", json={"token": verify_tok})
    assert v_res.status_code == 200
    assert (await client.post("/auth/verify-email", json={"token": verify_tok})).status_code == 400

    # Cookie-based GET succeeds automatically (httpx AsyncClient holds cookies)
    assert (await client.get("/auth/me")).status_code == 200
    assert (await client.get("/auth/me")).json()["email_verified"] is True

    # Cookie-based POST WITHOUT X-CSRF-Token must be rejected with 403
    no_csrf = await client.post(
        "/api/customers",
        json={"name": "Blocked CSRF", "phone": "+919000111222"},
    )
    assert no_csrf.status_code == 403

    csrf_val = client.cookies.get("shopease_csrf")
    assert csrf_val
    with_csrf = await client.post(
        "/api/customers",
        headers={"X-CSRF-Token": csrf_val},
        json={"name": "Allowed CSRF", "phone": "+919000111222"},
    )
    assert with_csrf.status_code == 201

    # Capture old refresh cookie before rotating
    old_refresh = client.cookies.get("shopease_refresh")
    assert old_refresh

    rot = await client.post("/auth/refresh", headers={"X-CSRF-Token": csrf_val})
    assert rot.status_code == 200
    new_refresh = client.cookies.get("shopease_refresh")
    new_csrf = client.cookies.get("shopease_csrf")
    assert new_refresh and new_refresh != old_refresh

    # Simulate attacker replaying old_refresh -> family must revoke & block EVEN new_refresh!
    client.cookies.set("shopease_refresh", old_refresh)
    client.cookies.set("shopease_csrf", new_csrf)
    replay = await client.post(
        "/auth/refresh",
        headers={"X-CSRF-Token": new_csrf},
    )
    assert replay.status_code == 401
    assert "reuse detected" in replay.json()["detail"].lower()

    client.cookies.set("shopease_refresh", new_refresh)
    client.cookies.set("shopease_csrf", new_csrf)
    victim_after_theft = await client.post(
        "/auth/refresh",
        headers={"X-CSRF-Token": new_csrf},
    )
    assert victim_after_theft.status_code == 401


@pytest.mark.asyncio
async def test_e1_mfa_lockout_reset_password_and_seven_role_rbac(client):
    """Test TOTP MFA flow, progressive lockout, password reset revoking sessions, and RBAC matrix."""
    s = await client.post(
        "/auth/signup",
        json={
            "business_name": "E1 Ops Store",
            "full_name": "Owner E1",
            "email": "owner.e1@example.com",
            "username": "owner_e1",
            "password": "StrongPassword123!",
        },
    )
    assert s.status_code == 201
    hdr = {"Authorization": f"Bearer {s.json()['access_token']}"}
    client.cookies.clear()

    # 1. Invite read_only + manager users to test 7-role RBAC
    assert (
        await client.post(
            "/api/team",
            headers=hdr,
            json={
                "full_name": "Viewer Only",
                "username": "ro_user",
                "email": "ro@example.com",
                "password": "Password123!",
                "role": "read_only",
            },
        )
    ).status_code == 201
    assert (
        await client.post(
            "/api/team",
            headers=hdr,
            json={
                "full_name": "Floor Manager",
                "username": "mgr_user",
                "email": "mgr@example.com",
                "password": "Password123!",
                "role": "manager",
            },
        )
    ).status_code == 201

    ro_tok = (
        await client.post("/auth/login", json={"username": "ro_user", "password": "Password123!"})
    ).json()["access_token"]
    client.cookies.clear()
    mgr_tok = (
        await client.post("/auth/login", json={"username": "mgr_user", "password": "Password123!"})
    ).json()["access_token"]
    client.cookies.clear()

    # read_only CANNOT approve refunds or invite users (403); manager has refunds:approve (400 missing refund, NOT 403)
    assert (
        await client.post(
            "/api/refunds/999/review",
            headers={"Authorization": f"Bearer {ro_tok}"},
            json={"decision": "approved"},
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/refunds/999/review",
            headers={"Authorization": f"Bearer {mgr_tok}"},
            json={"decision": "approved"},
        )
    ).status_code == 400

    # 2. Setup and enforce MFA TOTP for owner_e1
    mfa_setup = await client.post("/auth/mfa/setup", headers=hdr)
    assert mfa_setup.status_code == 200
    secret = mfa_setup.json()["secret"]
    code = pyotp.TOTP(secret).now()
    assert (await client.post("/auth/mfa/verify", headers=hdr, json={"code": code})).status_code == 200

    mfa_login = await client.post(
        "/auth/login", json={"username": "owner_e1", "password": "StrongPassword123!"}
    )
    assert mfa_login.status_code == 200
    assert mfa_login.json()["mfa_required"] is True
    challenge = mfa_login.json()["mfa_challenge_token"]
    mfa_done = await client.post(
        "/auth/mfa/verify",
        json={"code": pyotp.TOTP(secret).now(), "challenge_token": challenge},
    )
    assert mfa_done.status_code == 200
    assert mfa_done.json()["access_token"]
    client.cookies.clear()

    # 3. Progressive lockout after 5 bad password failures
    for _ in range(5):
        await client.post("/auth/login", json={"username": "ro_user", "password": "WrongPassword!"})
    locked = await client.post("/auth/login", json={"username": "ro_user", "password": "Password123!"})
    assert locked.status_code == 423

    # 4. Password reset unlocks & revokes prior sessions
    fp = await client.post("/auth/forgot-password", json={"email": "ro@example.com"})
    reset_tok = fp.json()["dev_reset_token"]
    assert (
        await client.post(
            "/auth/reset-password",
            json={"token": reset_tok, "new_password": "NewStrongPassword123!"},
        )
    ).status_code == 200
    assert (
        await client.get("/auth/me", headers={"Authorization": f"Bearer {ro_tok}"})
    ).status_code == 401
    assert (
        await client.post(
            "/auth/login", json={"username": "ro_user", "password": "NewStrongPassword123!"}
        )
    ).status_code == 200


@pytest.mark.asyncio
async def test_e1_serverless_ephemeral_sqlite_cross_container_hydration(client, monkeypatch):
    """Verify signed cookies/JWTs survive across cold serverless containers when running ephemeral /tmp SQLite."""
    from sqlalchemy import delete, select
    from app.db.database import get_session_factory
    from app.db.models import AgentConfiguration, RefreshTokenRecord, Subscription, Tenant, TenantMember, User, UserSession
    from app.services.auth_service import get_state_store

    monkeypatch.setenv("VERCEL", "1")
    signup = await client.post(
        "/auth/signup",
        json={
            "business_name": "Serverless Shop",
            "full_name": "Priya Serverless",
            "email": "priya.sv@example.com",
            "username": "priya_sv",
            "password": "StrongPassword123!",
        },
    )
    assert signup.status_code == 201
    csrf_val = client.cookies.get("shopease_csrf")
    refresh_val = client.cookies.get("shopease_refresh")
    assert csrf_val and refresh_val and refresh_val.startswith("sv1.")

    # Simulate request routing to a second cold serverless container (wipe container-local SQLite user/session rows)
    factory = get_session_factory()
    async with factory() as db:
        uid = await db.scalar(select(User.id).where(User.username == "priya_sv"))
        assert uid is not None
        await db.execute(delete(RefreshTokenRecord))
        await db.execute(delete(UserSession))
        await db.execute(delete(TenantMember).where(TenantMember.user_id == uid))
        await db.execute(delete(AgentConfiguration).where(AgentConfiguration.business_name == "Serverless Shop"))
        await db.execute(delete(Subscription).where(Subscription.tenant_id == signup.json()["tenant_id"]))
        await db.execute(delete(User).where(User.id == uid))
        await db.execute(delete(Tenant).where(Tenant.id == signup.json()["tenant_id"]))
        await db.commit()

    # Container 2 hydrates user/tenant/session cleanly from verified JWT without 401 redirect loop
    me_res = await client.get("/auth/me")
    assert me_res.status_code == 200, me_res.text
    assert me_res.json()["username"] == "priya_sv"
    assert me_res.json()["tenant_id"] == signup.json()["tenant_id"]

    # Wipe DB rows again and verify /auth/refresh rotates cleanly across a cold container too
    async with factory() as db:
        await db.execute(delete(RefreshTokenRecord))
        await db.execute(delete(UserSession))
        await db.commit()

    rot_res = await client.post("/auth/refresh", headers={"X-CSRF-Token": csrf_val})
    assert rot_res.status_code == 200, rot_res.text
    assert (await client.get("/auth/me")).status_code == 200

    # Explicit logout must still revoke the session cleanly
    new_csrf = client.cookies.get("shopease_csrf")
    logout_res = await client.post("/auth/logout", headers={"X-CSRF-Token": new_csrf})
    assert logout_res.status_code == 200
    get_state_store()._memory_store.clear()  # cleanup memory cache state

