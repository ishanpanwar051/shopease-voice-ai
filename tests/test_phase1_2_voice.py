"""Tests for Phase 1 (Twilio Voice Webhooks) and Phase 2 (STT, TTS, Silence, WebSockets)."""

from unittest.mock import AsyncMock, patch
import xml.etree.ElementTree as ET
import pytest
from starlette.testclient import TestClient

from app.main import app
from app.services.stt_service import SpeechToTextService, mulaw_rms_energy
from app.services.tts_service import TextToSpeechService


@pytest.mark.asyncio
async def test_phase1_health_and_incoming_twiml(client):
    health = await client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    resp = await client.post(
        "/voice/incoming",
        data={"CallSid": "CA_P1_01", "From": "+919876543210", "To": "+15551234567", "CallStatus": "ringing"},
    )
    assert resp.status_code == 200
    assert "application/xml" in resp.headers["content-type"]
    root = ET.fromstring(resp.text)
    assert root.tag == "Response"
    assert root.find("Gather") is not None


@pytest.mark.asyncio
async def test_phase1_keypad_menu_routes(client):
    resp_valid = await client.post("/voice/menu", data={"CallSid": "CA_P1_02", "Digits": "1"})
    assert resp_valid.status_code == 200
    assert "ORD 1001" in resp_valid.text

    resp_invalid = await client.post("/voice/menu", data={"CallSid": "CA_P1_02", "Digits": "9"})
    assert resp_invalid.status_code == 200
    assert "Invalid selection" in resp_invalid.text


def test_phase2_stt_silence_unclear_and_bilingual_detection():
    stt = SpeechToTextService()

    silent = stt.assess_twilio_speech("", "")
    assert silent.is_silence is True
    assert silent.is_unclear is False

    unclear = stt.assess_twilio_speech("hm", "0.21")
    assert unclear.is_silence is False
    assert unclear.is_unclear is True

    english = stt.assess_twilio_speech("Where is my order ORD 1001", "0.94")
    assert english.language == "en-IN"
    assert english.is_unclear is False

    hinglish = stt.assess_twilio_speech("Mera order kab aayega batao", "0.92")
    assert hinglish.language == "hi-IN"

    hindi_dev = stt.assess_twilio_speech("मेरा ऑर्डर कब आएगा", "0.91")
    assert hindi_dev.language == "hi-IN"


def test_phase2_mulaw_vad_energy():
    # 0xFF in G.711 mu-law decodes to 0 (silence)
    silent_energy = mulaw_rms_energy(b"\xff" * 160)
    speech_energy = mulaw_rms_energy(b"\x10\x90" * 80)
    assert silent_energy == 0.0
    assert speech_energy > 1000.0


@pytest.mark.asyncio
async def test_phase2_tts_fallback_and_elevenlabs_clip_serving(client):
    tts = TextToSpeechService()
    fallback_res = await tts.synthesize("Hello ShopEase")
    assert fallback_res.used_fallback is True
    assert fallback_res.provider == "twilio-polly"

    tts.settings.elevenlabs_api_key = "test-el-key"
    mock_response = AsyncMock()
    mock_response.content = b"FAKE_MP3_BYTES"
    mock_response.raise_for_status = lambda: None

    with patch("app.services.tts_service.httpx.AsyncClient.post", return_value=mock_response):
        live_res = await tts.synthesize("Namaste customer")

    assert live_res.used_fallback is False
    assert live_res.provider == "elevenlabs"
    assert live_res.audio_id

    audio_resp = await client.get(f"/voice/audio/{live_res.audio_id}")
    assert audio_resp.status_code == 200
    assert audio_resp.content == b"FAKE_MP3_BYTES"


@pytest.mark.asyncio
async def test_phase2_silence_retries_and_unclear_speech_flow(client):
    # First silence -> prompt retry
    r1 = await client.post(
        "/voice/respond",
        data={"CallSid": "CA_SILENCE_1", "From": "+919876543210", "SpeechResult": "", "Confidence": ""},
    )
    assert r1.status_code == 200
    assert "did not hear anything" in r1.text.lower()

    # Exceeds max_silence_retries (default 2) -> 3rd silence hangs up
    await client.post("/voice/respond", data={"CallSid": "CA_SILENCE_1", "From": "+919876543210", "SpeechResult": ""})
    r3 = await client.post("/voice/respond", data={"CallSid": "CA_SILENCE_1", "From": "+919876543210", "SpeechResult": ""})
    assert "<Hangup" in r3.text

    # Unclear low-confidence speech
    r_unclear = await client.post(
        "/voice/respond",
        data={"CallSid": "CA_UNCLEAR_1", "From": "+919876543210", "SpeechResult": "mumble", "Confidence": "0.18"},
    )
    assert "unclear" in r_unclear.text.lower()


@pytest.mark.asyncio
async def test_phase2_process_audio_pipeline(client, admin_headers):
    # Unauthenticated calls must be rejected (401)
    unauth = await client.post(
        "/voice/process-audio",
        data={"text_override": "Track my order ORD-1001", "caller_phone": "+919876543210", "call_sid": "CA_PIPE_UNAUTH"},
    )
    assert unauth.status_code == 401

    resp = await client.post(
        "/voice/process-audio",
        headers=admin_headers,
        data={"text_override": "Track my order ORD-1001", "caller_phone": "+919876543210", "call_sid": "CA_PIPE_1"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["agent"] == "order_management"
    assert "ORD-1001" in body["reply"]


def test_phase2_media_stream_websocket():
    from app.services.auth_service import create_ws_stream_token

    tok = create_ws_stream_token("tenant-shopease-demo", "CA_WS_1")
    with TestClient(app) as sync_client:
        # Unsigned WebSocket frames must close with 4401
        with sync_client.websocket_connect("/voice/media-stream") as ws_bad:
            ws_bad.send_json({"event": "start", "start": {"streamSid": "MZ_BAD", "callSid": "CA_BAD"}})
            msg = ws_bad.receive()
            assert msg["type"] == "websocket.close"
            assert msg["code"] == 4401

        # Signed Media Stream token succeeds cleanly
        with sync_client.websocket_connect(f"/voice/media-stream?token={tok}") as ws:
            ws.send_json({"event": "start", "start": {"streamSid": "MZ123", "callSid": "CA_WS_1"}})
            ws.send_json({"event": "media", "media": {"payload": "////"}})
            ws.send_json({"event": "stop"})
