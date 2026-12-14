"""Modular LiveKit real-time voice room JWT token generator & status adapter."""

from datetime import datetime, timedelta, timezone
import json
import jwt

from app.config import get_settings


def create_livekit_room_token(
    tenant_id: str,
    identity: str,
    display_name: str,
    room_name: str = "",
) -> dict[str, object]:
    """Generate a LiveKit room JWT token when LIVEKIT_* env keys are configured."""
    settings = get_settings()
    resolved_room = room_name.strip() or f"shopease-{tenant_id[:8]}-voice"

    if not settings.has_livekit_credentials():
        return {
            "livekit_configured": False,
            "mode": "demo-unconfigured",
            "livekit_url": settings.livekit_url or "",
            "room_name": resolved_room,
            "token": "",
            "note": (
                "LiveKit credentials are not configured in .env "
                "(set LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET for real-time WebRTC audio rooms)."
            ),
        }

    now = datetime.now(timezone.utc)
    claims = {
        "iss": settings.livekit_api_key.strip(),
        "sub": identity,
        "name": display_name,
        "nbf": int(now.timestamp()),
        "exp": int((now + timedelta(hours=2)).timestamp()),
        "metadata": json.dumps({"tenant_id": tenant_id}),
        "video": {
            "roomJoin": True,
            "room": resolved_room,
            "canPublish": True,
            "canSubscribe": True,
            "canPublishData": True,
        },
    }
    token = jwt.encode(claims, settings.livekit_api_secret.strip(), algorithm="HS256")
    return {
        "livekit_configured": True,
        "mode": "livekit-webrtc",
        "livekit_url": settings.livekit_url.strip(),
        "room_name": resolved_room,
        "token": token,
        "note": "Signed LiveKit room token ready for WebRTC connection.",
    }
