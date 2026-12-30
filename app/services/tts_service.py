"""Text-to-Speech (TTS) service using ElevenLabs Multilingual v2 + shared Redis/Object Storage cache."""

import base64
from dataclasses import dataclass
import logging
import time
import uuid
import httpx

from app.config import Settings, get_settings
from app.services.state_store import get_state_store

logger = logging.getLogger(__name__)

# Process fallback only when Redis is absent in standalone unit tests
_AUDIO_CLIPS: dict[str, tuple[float, bytes, str]] = {}
_MAX_CACHED_CLIPS = 100
_CLIP_TTL_SECONDS = 300


def store_audio_clip(audio_bytes: bytes, media_type: str = "audio/mpeg") -> str:
    """Sync helper storing a short-lived TTS audio clip and returning its ID."""
    now = time.monotonic()
    expired = [cid for cid, (exp, _, _) in _AUDIO_CLIPS.items() if exp < now]
    for cid in expired:
        del _AUDIO_CLIPS[cid]

    if len(_AUDIO_CLIPS) >= _MAX_CACHED_CLIPS:
        oldest_id = next(iter(_AUDIO_CLIPS))
        del _AUDIO_CLIPS[oldest_id]

    clip_id = uuid.uuid4().hex[:16]
    _AUDIO_CLIPS[clip_id] = (now + _CLIP_TTL_SECONDS, audio_bytes, media_type)
    return clip_id


async def store_audio_clip_shared(audio_bytes: bytes, media_type: str = "audio/mpeg") -> str:
    """Store synthesized TTS clip in shared Redis/state store so any stateless instance can serve it."""
    clip_id = store_audio_clip(audio_bytes, media_type)
    b64 = base64.b64encode(audio_bytes).decode("ascii")
    await get_state_store().set_json(
        f"tts_clip:{clip_id}",
        {"b64": b64, "media_type": media_type},
        ttl_seconds=_CLIP_TTL_SECONDS,
    )
    return clip_id


def get_audio_clip(clip_id: str) -> tuple[bytes, str] | None:
    """Retrieve a cached audio clip from local fallback if it has not expired."""
    entry = _AUDIO_CLIPS.get(clip_id)
    if entry is None:
        return None
    expires_at, audio_bytes, media_type = entry
    if expires_at < time.monotonic():
        _AUDIO_CLIPS.pop(clip_id, None)
        return None
    return audio_bytes, media_type


async def get_audio_clip_shared(clip_id: str) -> tuple[bytes, str] | None:
    """Retrieve synthesized TTS clip across any backend instance via shared Redis state store."""
    shared = await get_state_store().get_json(f"tts_clip:{clip_id}")
    if shared and "b64" in shared:
        return base64.b64decode(shared["b64"]), str(shared.get("media_type", "audio/mpeg"))
    return get_audio_clip(clip_id)


@dataclass
class TTSResult:
    """Output of text-to-speech synthesis."""

    audio_bytes: bytes = b""
    media_type: str = "audio/mpeg"
    audio_id: str = ""
    provider: str = "elevenlabs"
    used_fallback: bool = False
    error: str = ""


class TextToSpeechService:
    """Synthesizes natural Hindi & English speech using ElevenLabs API."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def synthesize(
        self,
        text: str,
        output_format: str = "mp3_44100_128",
        voice_id_override: str = "",
    ) -> TTSResult:
        """
        Convert text into natural speech bytes using ElevenLabs.
        Falls back cleanly to Twilio Polly.Aditi if key is missing or fails.
        """
        cleaned = text.strip()
        if not cleaned:
            return TTSResult(used_fallback=True, provider="twilio-polly", error="Empty text")

        api_key = self.settings.elevenlabs_api_key.strip()
        if not api_key:
            return TTSResult(
                used_fallback=True,
                provider="twilio-polly",
                error="ELEVENLABS_API_KEY is not configured; using Twilio Polly fallback.",
            )

        voice_id = voice_id_override.strip() or self.settings.elevenlabs_voice_id.strip()
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
        media_type = "audio/basic" if output_format == "ulaw_8000" else "audio/mpeg"

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    url,
                    params={"output_format": output_format},
                    headers={
                        "xi-api-key": api_key,
                        "Content-Type": "application/json",
                        "Accept": media_type,
                    },
                    json={
                        "text": cleaned,
                        "model_id": self.settings.elevenlabs_model_id,
                        "voice_settings": {
                            "stability": 0.45,
                            "similarity_boost": 0.78,
                        },
                    },
                )
                resp.raise_for_status()
                audio_bytes = resp.content

            clip_id = await store_audio_clip_shared(audio_bytes, media_type)
            return TTSResult(
                audio_bytes=audio_bytes,
                media_type=media_type,
                audio_id=clip_id,
                provider="elevenlabs",
                used_fallback=False,
            )
        except Exception as exc:
            logger.error("ElevenLabs TTS request failed: %s", exc)
            return TTSResult(
                used_fallback=True,
                provider="twilio-polly",
                error=str(exc),
            )
