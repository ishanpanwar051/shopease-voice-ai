"""Phase 4 SaaS tests: LiveKit WebRTC tokens, live calls monitor, team RBAC & integrations."""

from unittest.mock import patch
import pytest


async def _signup_headers(client, slug: str, username: str) -> dict[str, str]:
    res = await client.post(
        "/auth/signup",
        json={
            "business_name": f"{slug.title()} Store",
            "tenant_slug": slug,
            "full_name": f"{username} Owner",
            "username": username,
            "email": f"{username}@example.com",
            "password": "StrongPassword123!",
        },
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


@pytest.mark.asyncio
async def test_phase4_livekit_live_calls_team_rbac_and_integrations(client):
    """Verify LiveKit token generation, live queue, RBAC on /api/team, and /api/integrations."""
    hdr = await _signup_headers(client, "phase4-ops", "ops_owner")

    # 1. LiveKit demo mode vs configured WebRTC JWT token
    lk_demo = await client.post("/api/voice/livekit-token", headers=hdr, json={"room_name": "room-1"})
    assert lk_demo.status_code == 200
    assert lk_demo.json()["mode"] == "demo-unconfigured"
    assert lk_demo.json()["livekit_configured"] is False

    with patch("app.services.livekit_service.get_settings") as mock_get:
        cfg = mock_get.return_value
        cfg.has_livekit_credentials.return_value = True
        cfg.livekit_url = "wss://demo.livekit.cloud"
        cfg.livekit_api_key = "devkey"
        cfg.livekit_api_secret = "super-secret-livekit-signing-key-2026"
        lk_live = await client.post("/api/voice/livekit-token", headers=hdr, json={"room_name": "room-2"})
        assert lk_live.status_code == 200
        assert lk_live.json()["livekit_configured"] is True
        assert lk_live.json()["mode"] == "livekit-webrtc"
        assert len(lk_live.json()["token"]) > 20

    # 2. Invite an agent member via /api/team and verify RBAC restricts agent from inviting users
    add_res = await client.post(
        "/api/team",
        headers=hdr,
        json={
            "full_name": "Kavita Support",
            "username": "kavita_agent",
            "email": "kavita@example.com",
            "password": "AgentPassword123!",
            "role": "agent",
        },
    )
    assert add_res.status_code == 201, add_res.text
    member_id = add_res.json()["member_id"]

    # Toggle agent availability
    tog = await client.patch(
        f"/api/team/{member_id}",
        headers=hdr,
        json={"is_available": False},
    )
    assert tog.status_code == 200
    assert tog.json()["is_available"] is False

    # Sign in as agent and verify /api/team POST is blocked with 403
    login_agent = await client.post(
        "/auth/login",
        json={"username": "kavita_agent", "password": "AgentPassword123!"},
    )
    assert login_agent.status_code == 200
    agent_hdr = {"Authorization": f"Bearer {login_agent.json()['access_token']}"}
    forbidden_invite = await client.post(
        "/api/team",
        headers=agent_hdr,
        json={
            "full_name": "Blocked User",
            "username": "blocked_u",
            "email": "blocked@example.com",
            "password": "Password123!",
            "role": "agent",
        },
    )
    assert forbidden_invite.status_code == 403

    # 3. Live call monitoring & integrations readiness
    live_res = await client.get("/api/calls/live", headers=hdr)
    assert live_res.status_code == 200
    assert len(live_res.json()["agents"]) == 2

    int_res = await client.get("/api/integrations", headers=hdr)
    assert int_res.status_code == 200
    int_body = int_res.json()
    assert int_body["is_platform_admin"] is False
    providers = int_body["providers"]
    ids = {p["id"] for p in providers}
    assert {"twilio", "stt", "tts", "llm", "livekit", "qdrant", "redis"}.issubset(ids)
    assert all(p.get("audience") in {"merchant", "admin"} for p in providers)
    twilio_item = next(p for p in providers if p["id"] == "twilio")
    if not twilio_item["configured"]:
        assert "Phone calling is not connected yet" in twilio_item["detail"]
    for p in providers:
        assert "AUTH_TOKEN" not in p["detail"] and "API_SECRET" not in p["detail"]

    # Non-super_admin cannot assign super_admin role via /api/team
    escalate_res = await client.post(
        "/api/team",
        headers=hdr,
        json={
            "full_name": "Rogue Super",
            "username": "rogue_super_test",
            "email": "rogue_super@example.com",
            "password": "Password123!",
            "role": "super_admin",
        },
    )
    assert escalate_res.status_code in (403, 422)

    ws_res = await client.patch("/api/workspace", headers=hdr, json={"name": "Phase4 Ops Renamed"})
    assert ws_res.status_code == 200
    assert ws_res.json()["name"] == "Phase4 Ops Renamed"
