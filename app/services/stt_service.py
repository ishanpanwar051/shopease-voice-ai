"""Speech-to-Text (STT) and Voice Activity Detection service (Phase 2)."""

from dataclasses import dataclass
import logging
import math
import httpx

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

# Minimal G.711 mu-law decode lookup table (pure Python, compatible across Python 3.12+)
_MULAW_EXP_LUT = (0, 132, 396, 924, 1980, 4092, 8316, 16764)

HINDI_KEYWORDS = {
    "mera",
    "meri",
    "mere",
    "mujhe",
    "kahan",
    "kab",
    "aayega",
    "karna",
    "karni",
    "chahiye",
    "namaste",
    "haan",
    "nahi",
    "paise",
    "wapas",
    "batao",
    "bataiye",
    "karo",
    "kijiye",
    "dijiye",
    "baat",
    "samasya",
    "madad",
    "hai",
    "kya",
    "kitne",
    "kal",
    "sham",
    "subah",
    "dopahar",
    "badal",
    "radd",
    "insaan",
    "bhejo",
}


def decode_mulaw_sample(byte_val: int) -> int:
    """Decode one G.711 mu-law byte into signed 16-bit PCM integer."""
    b = (~byte_val) & 0xFF
    sign = b & 0x80
    exponent = (b >> 4) & 0x07
    mantissa = b & 0x0F
    sample = _MULAW_EXP_LUT[exponent] + (mantissa << (exponent + 3))
    return -sample if sign else sample


def mulaw_rms_energy(mulaw_bytes: bytes) -> float:
    """Compute RMS energy of 8kHz mu-law audio bytes for silence / barge-in VAD."""
    if not mulaw_bytes:
        return 0.0
    sq_sum = 0
    for byte_val in mulaw_bytes:
        pcm = decode_mulaw_sample(byte_val)
        sq_sum += pcm * pcm
    return math.sqrt(sq_sum / len(mulaw_bytes))


def detect_language_hint(text: str) -> str:
    """Detect whether customer text is Hindi/Hinglish ('hi-IN') or English ('en-IN')."""
    if not text:
        return "en-IN"
    # Devanagari Unicode block: U+0900..U+097F
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        return "hi-IN"
    tokens = {tok.strip(".,!?").lower() for tok in text.split()}
    if len(tokens & HINDI_KEYWORDS) >= 1:
        return "hi-IN"
    return "en-IN"


@dataclass
class STTResult:
    """Normalized Speech-to-Text output with silence and clarity flags."""

    text: str = ""
    language: str = "en-IN"
    confidence: float = 0.0
    is_silence: bool = False
    is_unclear: bool = False
    provider: str = "twilio-gather"
    error: str = ""


class SpeechToTextService:
    """Handles Twilio speech transcripts plus Deepgram and OpenAI Whisper audio transcription."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def assess_twilio_speech(self, speech_result: str, confidence_raw: str = "") -> STTResult:
        """
        Evaluate speech recognized by Twilio <Gather input='speech'>.
        Flags silence and low-confidence unclear speech cleanly.
        """
        cleaned = speech_result.strip()
        if not cleaned:
            return STTResult(
                text="",
                language="en-IN",
                confidence=0.0,
                is_silence=True,
                is_unclear=False,
                provider="twilio-gather",
            )

        try:
            confidence = float(confidence_raw) if confidence_raw else 0.85
        except ValueError:
            confidence = 0.85

        threshold = self.settings.speech_confidence_threshold
        is_unclear = confidence < threshold or len(cleaned) < 2
        return STTResult(
            text=cleaned,
            language=detect_language_hint(cleaned),
            confidence=confidence,
            is_silence=False,
            is_unclear=is_unclear,
            provider="twilio-gather",
        )

    async def transcribe_audio_bytes(
        self,
        audio_bytes: bytes,
        content_type: str = "audio/wav",
        language_hint: str | None = None,
    ) -> STTResult:
        """
        Transcribe audio bytes using Deepgram or OpenAI Whisper API.
        Detects pure-silence buffers before calling paid APIs.
        """
        if not audio_bytes or len(audio_bytes) < 200:
            return STTResult(is_silence=True, provider=self.settings.stt_provider)

        if content_type == "audio/basic" and mulaw_rms_energy(audio_bytes) < 180.0:
            return STTResult(is_silence=True, provider=self.settings.stt_provider)

        provider = self.settings.stt_provider.lower()
        if provider == "whisper":
            return await self._transcribe_with_whisper(audio_bytes, content_type, language_hint)
        return await self._transcribe_with_deepgram(audio_bytes, content_type, language_hint)

    async def _transcribe_with_deepgram(
        self,
        audio_bytes: bytes,
        content_type: str,
        language_hint: str | None,
    ) -> STTResult:
        api_key = self.settings.deepgram_api_key.strip()
        if not api_key:
            return STTResult(
                provider="deepgram",
                error="DEEPGRAM_API_KEY is not configured.",
                is_unclear=True,
            )

        params: dict[str, str] = {
            "model": "nova-2",
            "smart_format": "true",
        }
        if language_hint:
            params["language"] = language_hint
        else:
            params["detect_language"] = "true"

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.deepgram.com/v1/listen",
                    params=params,
                    headers={
                        "Authorization": f"Token {api_key}",
                        "Content-Type": content_type,
                    },
                    content=audio_bytes,
                )
                resp.raise_for_status()
                data = resp.json()

            channel = data["results"]["channels"][0]
            alt = channel["alternatives"][0]
            transcript = (alt.get("transcript") or "").strip()
            confidence = float(alt.get("confidence", 0.0))
            detected_lang = channel.get("detected_language") or detect_language_hint(transcript)

            if not transcript:
                return STTResult(is_silence=True, provider="deepgram", language=detected_lang)

            return STTResult(
                text=transcript,
                language="hi-IN" if str(detected_lang).startswith("hi") else "en-IN",
                confidence=confidence,
                is_silence=False,
                is_unclear=confidence < self.settings.speech_confidence_threshold,
                provider="deepgram",
            )
        except Exception as exc:
            logger.error("Deepgram STT request failed: %s", exc)
            return STTResult(provider="deepgram", is_unclear=True, error=str(exc))

    async def _transcribe_with_whisper(
        self,
        audio_bytes: bytes,
        content_type: str,
        language_hint: str | None,
    ) -> STTResult:
        api_key = self.settings.openai_api_key.strip()
        if not api_key:
            return STTResult(
                provider="whisper",
                error="OPENAI_API_KEY is not configured for Whisper STT.",
                is_unclear=True,
            )

        ext = "wav" if "wav" in content_type else "mp3"
        form_data: dict[str, str] = {"model": "whisper-1"}
        if language_hint:
            form_data["language"] = "hi" if language_hint.startswith("hi") else "en"

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    data=form_data,
                    files={"file": (f"audio.{ext}", audio_bytes, content_type)},
                )
                resp.raise_for_status()
                data = resp.json()

            transcript = (data.get("text") or "").strip()
            if not transcript:
                return STTResult(is_silence=True, provider="whisper")

            return STTResult(
                text=transcript,
                language=detect_language_hint(transcript),
                confidence=0.9,
                is_silence=False,
                is_unclear=False,
                provider="whisper",
            )
        except Exception as exc:
            logger.error("Whisper STT request failed: %s", exc)
            return STTResult(provider="whisper", is_unclear=True, error=str(exc))
