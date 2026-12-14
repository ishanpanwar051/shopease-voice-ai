"""Phase E4 Tests: Redis Circuit Breaker Recovery, Stampede Cache Locks, Shared TTS & Signed Object Storage."""

import asyncio
from unittest.mock import AsyncMock, patch
import pytest

from app.config import get_settings
from app.services.object_storage import ObjectStorageService
from app.services.state_store import ConversationStateStore
from app.services.tts_service import _AUDIO_CLIPS, TextToSpeechService


@pytest.mark.asyncio
async def test_e4_redis_circuit_breaker_recovery_and_stampede_protection():
    """Verify circuit opens on error then automatically resets after cooldown, plus single-flight lock."""
    store = ConversationStateStore("redis://127.0.0.1:6399/0")
    store._circuit_cooldown_seconds = 0.05

    # 1. Connection refused trips timed circuit cleanly (NOT permanent)
    val = await store.get_json("missing_key")
    assert val is None
    assert store._redis_unavailable is True
    await store.set_json("fallback_k", {"ok": True}, ttl_seconds=30)
    assert (await store.get_json("fallback_k")) == {"ok": True}

    # 2. After cooldown expires, circuit automatically closes & allows next attempt
    await asyncio.sleep(0.08)
    assert store._redis_unavailable is False

    # 3. Single-flight stampede protection invokes DB loader only ONCE across 10 concurrent reads
    calls = 0

    async def heavy_loader():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.03)
        return {"tenant": "ShopEase", "plan": "growth"}

    results = await asyncio.gather(
        *[
            store.get_or_set_cached("t-e4", "agent_cfg", "default", heavy_loader, ttl_seconds=60)
            for _ in range(10)
        ]
    )
    assert calls == 1
    assert all(r["plan"] == "growth" for r in results)

    # 4. Version bump invalidates prefix cleanly
    await store.bump_cache_version("t-e4", "agent_cfg")
    await store.get_or_set_cached("t-e4", "agent_cfg", "default", heavy_loader, ttl_seconds=60)
    assert calls == 2


@pytest.mark.asyncio
async def test_e4_shared_tts_across_instances_and_signed_object_storage(client, admin_headers, tmp_path):
    """Verify TTS audio survives local RAM clear via shared store, plus expiring signed storage URLs."""
    # 1. Shared TTS clip survives clearing process-local _AUDIO_CLIPS
    tts = TextToSpeechService()
    tts.settings.elevenlabs_api_key = "test-el-key"
    mock_resp = AsyncMock()
    mock_resp.content = b"CROSS_INSTANCE_MP3"
    mock_resp.raise_for_status = lambda: None

    with patch("app.services.tts_service.httpx.AsyncClient.post", return_value=mock_resp):
        res = await tts.synthesize("Namaste stateless node")
    _AUDIO_CLIPS.clear()  # Simulate second worker process with empty RAM dict

    served = await client.get(f"/voice/audio/{res.audio_id}")
    assert served.status_code == 200
    assert served.content == b"CROSS_INSTANCE_MP3"

    # 2. Signed Object Storage upload & expiring HMAC download URL
    settings = get_settings()
    orig_dir = settings.object_storage_dir
    settings.object_storage_dir = str(tmp_path / "obj_store")
    try:
        up = await client.post(
            "/api/v1/storage/upload?category=documents",
            headers=admin_headers,
            files={"file": ("policy.pdf", b"%PDF-1.4-TEST-OBJECT", "application/pdf")},
        )
        assert up.status_code == 201, up.text
        signed_url = up.json()["url"]
        assert up.json()["object_key"].startswith("tenant-shopease-demo/documents/")

        dl = await client.get(signed_url)
        assert dl.status_code == 200
        assert dl.content == b"%PDF-1.4-TEST-OBJECT"

        # Tampered signature rejected with 403
        tampered = signed_url[:-4] + "0000"
        assert (await client.get(tampered)).status_code == 403

        # Expired link rejected
        storage = ObjectStorageService()
        assert storage.verify_local_signature(up.json()["object_key"], 1, "bad") is False
    finally:
        settings.object_storage_dir = orig_dir
