"""Twilio Voice webhooks, Media Streams WebSocket, and Speech-Agent-Speech pipeline (Phases 1-4)."""

import asyncio
import base64
import json
import logging
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from twilio.base.exceptions import TwilioRestException
from twilio.rest import Client
from twilio.twiml.voice_response import Connect, Gather, Stream, VoiceResponse

from app.agents.graph import VoiceAgentOrchestrator
from app.config import Settings, get_settings
from app.db.database import get_db, get_session_factory
from app.db.models import DEFAULT_TENANT_ID, AgentConfiguration, CallRecord
from app.services import business_service
from app.services.auth_service import (
    TenantContext,
    create_ws_stream_token,
    decode_ws_stream_token,
    get_current_tenant_context,
    require_permissions,
)
from app.services.llm_service import LLMService
from app.services.state_store import get_state_store
from app.services.stt_service import SpeechToTextService, detect_language_hint, mulaw_rms_energy
from app.services.tts_service import TextToSpeechService, get_audio_clip_shared
from app.utils.twilio_security import verify_twilio_signature

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/voice", tags=["Voice"])

VOICE_NAME = "Polly.Aditi"
SPEECH_HINTS = "order, status, reschedule, delivery, refund, cancel, earbuds, smartwatch, keyboard, charger, hindi, human, agent"

MENU_RESPONSES: dict[str, tuple[str, str]] = {
    "1": (
        "Please state your order number, such as ORD 1001, to check status or reschedule delivery.",
        "कृपया अपना ऑर्डर नंबर बताएं, जैसे ORD 1001, ताकि हम ऑर्डर स्टेटस या डिलीवरी चेक कर सकें।",
    ),
    "2": (
        "Please state your order number and the reason for your refund request.",
        "कृपया अपना ऑर्डर नंबर और रिफंड का कारण बताएं।",
    ),
}


class OutgoingCallRequest(BaseModel):
    """Request body for initiating an outgoing call via Twilio."""

    to_number: str = Field(
        ...,
        pattern=r"^\+[1-9]\d{6,14}$",
        description="Destination phone number in E.164 format, e.g. +919876543210",
    )


def _xml_response(twiml: VoiceResponse, status_code: int = 200) -> Response:
    """Serialize TwiML response as application/xml."""
    return Response(content=str(twiml), media_type="application/xml", status_code=status_code)


def _resolve_base_url(request: Request, settings: Settings) -> str:
    """Resolve public HTTPS base URL from settings or incoming request headers."""
    configured = settings.public_base_url.strip().rstrip("/")
    if configured:
        return configured
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host", request.url.netloc)
    return f"{proto}://{host}".rstrip("/")


async def _resolve_tenant_voice_id(
    db: AsyncSession, tenant_id: str, settings: Settings
) -> str:
    """Resolve tenant's configured ElevenLabs voice ID with global fallback."""
    cfg_voice = await db.scalar(
        select(AgentConfiguration.voice_id).where(AgentConfiguration.tenant_id == tenant_id)
    )
    return (cfg_voice or "").strip() or settings.elevenlabs_voice_id


async def _speak_or_play(
    target: VoiceResponse | Gather,
    text: str,
    language: str,
    tts_service: TextToSpeechService,
    base_url: str,
    voice_id_override: str = "",
) -> bool:
    """Use ElevenLabs <Play> audio if configured; return True when Twilio <Say> fallback was used."""
    tts = await tts_service.synthesize(text, voice_id_override=voice_id_override)
    if not tts.used_fallback and tts.audio_id and base_url:
        target.play(f"{base_url}/voice/audio/{tts.audio_id}")
        return False
    target.say(text, voice=VOICE_NAME, language=language)
    return True


def _respond_url(base_url: str) -> str:
    """Build absolute /voice/respond URL so Twilio Trial proxies always resolve callbacks."""
    return f"{base_url}/voice/respond" if base_url else "/voice/respond"


def _build_speech_gather(action: str = "/voice/respond") -> Gather:
    """Construct a bilingual speech + keypad <Gather> container."""
    return Gather(
        input="speech dtmf",
        speech_timeout="auto",
        language="en-IN",
        hints=SPEECH_HINTS,
        action=action,
        method="POST",
        timeout=6,
    )


async def _resolve_tenant_by_called_number(
    db: AsyncSession, to_number: str, call_sid: str = ""
) -> str:
    """Resolve tenant workspace from existing CallRecord or dialed inbound DID number."""
    if call_sid and call_sid != "unknown":
        existing_tid = await db.scalar(
            select(CallRecord.tenant_id).where(CallRecord.call_sid == call_sid)
        )
        if existing_tid:
            return str(existing_tid)

    cleaned = (to_number or "").strip()
    if cleaned and cleaned != "unknown":
        digits = "".join(ch for ch in cleaned if ch.isdigit())
        cfgs = (
            await db.execute(
                select(AgentConfiguration).where(AgentConfiguration.inbound_phone_number != "")
            )
        ).scalars().all()
        for cfg in cfgs:
            num = cfg.inbound_phone_number.strip()
            num_digits = "".join(ch for ch in num if ch.isdigit())
            if num == cleaned or (len(digits) >= 10 and len(num_digits) >= 10 and digits[-10:] == num_digits[-10:]):
                return cfg.tenant_id
    return DEFAULT_TENANT_ID


@router.post("/incoming", dependencies=[Depends(verify_twilio_signature)])
async def handle_incoming_call(
    request: Request,
    CallSid: str = Form(default="unknown"),
    From: str = Form(default="unknown"),
    To: str = Form(default="unknown"),
    CallStatus: str = Form(default="ringing"),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """
    Twilio incoming call webhook.
    Logs call in DB and starts either Twilio Media Streams WebSocket or conversational <Gather>.
    """
    try:
        tenant_id = await _resolve_tenant_by_called_number(db, To, CallSid)
        logger.info(
            "Incoming call | CallSid=%s | From=%s | To=%s | Tenant=%s | Status=%s",
            CallSid,
            From,
            To,
            tenant_id,
            CallStatus,
        )
        store = get_state_store()
        active_key = f"voice_active:{tenant_id}"
        active_map = await store.get_json(active_key) or {"calls": []}
        active_calls = [c for c in list(active_map.get("calls", [])) if c != CallSid]
        if len(active_calls) >= settings.tenant_max_concurrent_calls:
            busy_twiml = VoiceResponse()
            busy_twiml.say(
                "All AI voice lines are currently busy handling customers. Please try again in a minute.",
                voice=VOICE_NAME,
                language="en-IN",
            )
            busy_twiml.hangup()
            return _xml_response(busy_twiml)
        active_calls.append(CallSid)
        await store.set_json(active_key, {"calls": active_calls}, ttl_seconds=1800)

        call_record = await business_service.get_or_create_call_record(
            db, call_sid=CallSid, direction="inbound", from_number=From, to_number=To, tenant_id=tenant_id
        )
        base_url = _resolve_base_url(request, settings)

        response = VoiceResponse()
        if settings.use_media_streams and base_url.startswith("https://"):
            ws_token = create_ws_stream_token(tenant_id, CallSid, settings)
            ws_url = base_url.replace("https://", "wss://", 1) + f"/voice/media-stream?token={ws_token}"
            response.say(
                "Namaste! Welcome to ShopEase AI support. Connecting live voice stream.",
                voice=VOICE_NAME,
                language="en-IN",
            )
            connect = Connect()
            stream = Stream(url=ws_url)
            stream.parameter(name="ws_token", value=ws_token)
            connect.append(stream)
            response.append(connect)
            return _xml_response(response)

        agent_cfg = await db.scalar(
            select(AgentConfiguration).where(AgentConfiguration.tenant_id == tenant_id)
        )
        greeting_en = (
            agent_cfg.greeting_en
            if agent_cfg and agent_cfg.greeting_en.strip()
            else (
                "Namaste! You are speaking with the ShopEase AI assistant. "
                "Tell me, how can I help you today?"
            )
        )
        greeting_hi = (
            agent_cfg.greeting_hi
            if agent_cfg and agent_cfg.greeting_hi.strip()
            else (
                "नमस्ते! मैं शॉप-ईज़ से आपका एआई असिस्टेंट बोल रहा हूँ। "
                "बताइए, आज मैं आपकी क्या मदद कर सकता हूँ?"
            )
        )
        await business_service.append_transcript(
            db,
            call_id=call_record.id,
            speaker="ai",
            agent_name="supervisor",
            text=greeting_en,
            language="en-IN",
            tenant_id=tenant_id,
        )

        respond_url = _respond_url(base_url)
        gather = _build_speech_gather(respond_url)
        tts = TextToSpeechService(settings)
        tenant_voice_id = (
            agent_cfg.voice_id.strip()
            if agent_cfg and agent_cfg.voice_id.strip()
            else settings.elevenlabs_voice_id
        )
        used_fallback = await _speak_or_play(
            gather, greeting_en, "en-IN", tts, base_url, voice_id_override=tenant_voice_id
        )
        if used_fallback:
            gather.say(greeting_hi, voice=VOICE_NAME, language="hi-IN")
        response.append(gather)

        # Redirect once to /voice/respond so silence retries are counted uniformly
        response.redirect(respond_url, method="POST")
        return _xml_response(response)
    except Exception:
        logger.exception("Error handling incoming call | CallSid=%s", CallSid)
        fallback = VoiceResponse()
        fallback.say(
            "Sorry, we are facing a temporary technical issue. Please call back shortly.",
            voice=VOICE_NAME,
            language="en-IN",
        )
        fallback.hangup()
        return _xml_response(fallback)


@router.post("/respond", dependencies=[Depends(verify_twilio_signature)])
async def handle_voice_turn(
    request: Request,
    CallSid: str = Form(default="unknown"),
    From: str = Form(default="unknown"),
    To: str = Form(default="unknown"),
    SpeechResult: str = Form(default=""),
    Confidence: str = Form(default=""),
    Digits: str = Form(default=""),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """
    Conversational turn handler: processes customer speech, handles silence/unclear speech,
    invokes the LangGraph Multi-Agent system, and responds via ElevenLabs or Polly.
    """
    try:
        base_url = _resolve_base_url(request, settings)
        respond_url = _respond_url(base_url)
        customer_phone = To if From == settings.twilio_phone_number else From
        tenant_id = await _resolve_tenant_by_called_number(db, To, CallSid)
        call_record = await business_service.get_or_create_call_record(
            db, call_sid=CallSid, direction="inbound", from_number=From, to_number=To, tenant_id=tenant_id
        )
        state_store = get_state_store()
        state_key = f"call_state:{CallSid}"
        cached = await state_store.get_json(state_key) or {"history": [], "silence_count": 0}
        tts = TextToSpeechService(settings)
        response = VoiceResponse()

        # Keypad shortcut handling inside conversational gather
        if Digits.strip() and not SpeechResult.strip():
            digit = Digits.strip()
            if digit == "0":
                SpeechResult = "Transfer me to a human agent"
            elif digit in MENU_RESPONSES:
                en_msg, hi_msg = MENU_RESPONSES[digit]
                gather = _build_speech_gather(respond_url)
                tenant_voice_id = await _resolve_tenant_voice_id(db, tenant_id, settings)
                used_fallback = await _speak_or_play(
                    gather, en_msg, "en-IN", tts, base_url, voice_id_override=tenant_voice_id
                )
                if used_fallback:
                    gather.say(hi_msg, voice=VOICE_NAME, language="hi-IN")
                response.append(gather)
                response.redirect(respond_url, method="POST")
                return _xml_response(response)

        stt = SpeechToTextService(settings).assess_twilio_speech(SpeechResult, Confidence)

        # 1. Silence handling
        if stt.is_silence:
            silence_count = int(cached.get("silence_count", 0)) + 1
            cached["silence_count"] = silence_count
            await state_store.set_json(state_key, cached, ttl_seconds=3600)

            if silence_count <= settings.max_silence_retries:
                gather = _build_speech_gather(respond_url)
                prompt_en = "I did not hear anything. Please tell me how I can help you today."
                used_fallback = await _speak_or_play(gather, prompt_en, "en-IN", tts, base_url)
                if used_fallback:
                    gather.say("मुझे आपकी आवाज़ नहीं आई। कृपया बताएं मैं क्या मदद करूँ?", voice=VOICE_NAME, language="hi-IN")
                response.append(gather)
                response.redirect(respond_url, method="POST")
                return _xml_response(response)

            await business_service.finalize_call_record(
                db, call_sid=CallSid, status="completed", summary="Call ended after repeated customer silence."
            )
            response.say("We could not hear you. Thank you for calling ShopEase. Goodbye!", voice=VOICE_NAME, language="en-IN")
            response.hangup()
            return _xml_response(response)

        # 2. Unclear / low-confidence speech handling
        if stt.is_unclear:
            gather = _build_speech_gather(respond_url)
            await _speak_or_play(
                gather,
                "Sorry, your voice was a bit unclear. Could you please repeat that in English or Hindi?",
                "en-IN",
                tts,
                base_url,
            )
            response.append(gather)
            response.redirect(respond_url, method="POST")
            return _xml_response(response)

        # 3. Valid customer utterance -> save transcript & invoke LangGraph agents
        await business_service.append_transcript(
            db,
            call_id=call_record.id,
            speaker="customer",
            text=stt.text,
            language=stt.language,
            confidence=stt.confidence,
            tenant_id=tenant_id,
        )

        orchestrator = VoiceAgentOrchestrator(state_store=state_store)
        turn = await orchestrator.process_turn(
            db=db,
            call_sid=CallSid,
            caller_phone=customer_phone,
            user_message=stt.text,
            language=stt.language,
            tenant_id=tenant_id,
        )

        await business_service.append_transcript(
            db,
            call_id=call_record.id,
            speaker="ai",
            agent_name=turn.agent_name,
            text=turn.reply_text,
            language=turn.language,
            tenant_id=tenant_id,
        )

        await business_service.record_turn_metering(
            db,
            call_sid=CallSid,
            tenant_id=tenant_id,
            latency_ms=turn.latency_ms,
            llm_tokens=turn.tokens_used,
            tts_chars=len(turn.reply_text),
        )

        # 4. Human Handoff routing
        if turn.handoff_required:
            await business_service.finalize_call_record(
                db,
                call_sid=CallSid,
                status="transferred",
                handoff_required=True,
                handoff_reason=turn.handoff_reason,
                summary=f"Escalated to human agent: {turn.handoff_reason}",
            )
            tenant_voice_id = await _resolve_tenant_voice_id(db, tenant_id, settings)
            await _speak_or_play(
                response, turn.reply_text, turn.language, tts, base_url, voice_id_override=tenant_voice_id
            )
            if settings.human_support_phone_number.strip():
                response.dial(settings.human_support_phone_number.strip())
            else:
                response.hangup()
            return _xml_response(response)

        # 5. Continue conversation loop
        gather = _build_speech_gather(respond_url)
        tenant_voice_id = await _resolve_tenant_voice_id(db, tenant_id, settings)
        used_fallback = await _speak_or_play(
            gather, turn.reply_text, turn.language, tts, base_url, voice_id_override=tenant_voice_id
        )
        followup = "Is there anything else I can help you with?" if turn.language == "en-IN" else "क्या मैं आपकी कोई और मदद कर सकता हूँ?"
        if used_fallback:
            gather.say(followup, voice=VOICE_NAME, language=turn.language)
        response.append(gather)
        response.say("Thank you for calling ShopEase. Goodbye!", voice=VOICE_NAME, language="en-IN")
        response.hangup()
        return _xml_response(response)
    except Exception:
        logger.exception("Error during conversational turn | CallSid=%s", CallSid)
        fallback = VoiceResponse()
        fallback.say("Sorry, something went wrong. Please call again.", voice=VOICE_NAME, language="en-IN")
        fallback.hangup()
        return _xml_response(fallback)


@router.post("/menu", dependencies=[Depends(verify_twilio_signature)])
async def handle_menu_selection(
    request: Request,
    CallSid: str = Form(default="unknown"),
    Digits: str = Form(default=""),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Phase 1 keypad menu callback preserved for DTMF compatibility."""
    selected = Digits.strip()
    logger.info("Menu digit received | CallSid=%s | Digits=%s", CallSid, selected)
    response = VoiceResponse()
    messages = MENU_RESPONSES.get(selected)
    if messages is None:
        response.say("Invalid selection. Thank you for calling ShopEase. Goodbye!", voice=VOICE_NAME, language="en-IN")
        response.hangup()
        return _xml_response(response)

    respond_url = _respond_url(_resolve_base_url(request, settings))
    gather = _build_speech_gather(respond_url)
    gather.say(messages[0], voice=VOICE_NAME, language="en-IN")
    gather.say(messages[1], voice=VOICE_NAME, language="hi-IN")
    response.append(gather)
    response.hangup()
    return _xml_response(response)


@router.post("/outgoing")
async def make_outgoing_call(
    payload: OutgoingCallRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    ctx: TenantContext = Depends(require_permissions("voice:outbound")),
) -> dict[str, str]:
    """Initiate an authenticated outgoing call via Twilio REST API and log it in DB."""
    ok_q, msg_q = await business_service.check_subscription_quota(db, ctx.tenant_id, "calls_count")
    if not ok_q:
        raise HTTPException(status_code=429, detail=msg_q)
    if not settings.has_twilio_credentials():
        raise HTTPException(
            status_code=400,
            detail="Phone calling is not connected yet. Complete the setup to start receiving and making calls.",
        )

    base_url = settings.public_base_url.strip().rstrip("/")
    if not base_url.startswith("https://"):
        raise HTTPException(
            status_code=400,
            detail="Your live calling address is not configured yet. Please complete phone setup in Connected Services.",
        )

    try:
        def _create_twilio_call():
            client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
            try:
                return client.calls.create(
                    to=payload.to_number,
                    from_=settings.twilio_phone_number,
                    url=f"{base_url}/voice/incoming",
                    method="POST",
                    status_callback=f"{base_url}/voice/status",
                    status_callback_method="POST",
                )
            except TwilioRestException as exc:
                if "limited parameter access" not in (exc.msg or "").lower():
                    raise
                logger.warning("Twilio trial blocked status_callback; retrying with minimal parameters.")
                return client.calls.create(
                    to=payload.to_number,
                    from_=settings.twilio_phone_number,
                    url=f"{base_url}/voice/incoming",
                )

        call = await asyncio.to_thread(_create_twilio_call)
        await business_service.get_or_create_call_record(
            db,
            call_sid=call.sid,
            direction="outbound",
            from_number=settings.twilio_phone_number,
            to_number=payload.to_number,
            tenant_id=ctx.tenant_id,
        )
        return {
            "status": "initiated",
            "call_sid": call.sid,
            "to": payload.to_number,
            "from": settings.twilio_phone_number,
        }
    except TwilioRestException as exc:
        logger.error("Twilio API error during outgoing call: %s", exc.msg)
        raise HTTPException(status_code=502, detail=f"Twilio API error: {exc.msg}") from exc


@router.post("/status", dependencies=[Depends(verify_twilio_signature)])
async def handle_call_status_callback(
    CallSid: str = Form(default="unknown"),
    CallStatus: str = Form(default="completed"),
    CallDuration: str = Form(default="0"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Twilio status callback invoked when a call finishes; persists duration & AI summary."""
    try:
        duration = int(CallDuration)
    except ValueError:
        duration = 0

    result = await db.execute(
        select(CallRecord)
        .options(selectinload(CallRecord.transcripts))
        .where(CallRecord.call_sid == CallSid)
    )
    record = result.scalar_one_or_none()
    summary = ""
    if record and not record.summary and record.transcripts:
        lines = [f"{t.speaker}: {t.text}" for t in record.transcripts]
        summary = await LLMService().summarize_call(lines)

    await business_service.finalize_call_record(
        db,
        call_sid=CallSid,
        status=CallStatus,
        duration_seconds=duration,
        summary=summary,
    )
    if CallStatus in {"completed", "failed", "busy", "no-answer", "canceled", "transferred"}:
        store = get_state_store()
        tid = record.tenant_id if record else DEFAULT_TENANT_ID
        active_key = f"voice_active:{tid}"
        active_map = await store.get_json(active_key) or {"calls": []}
        remaining = [c for c in list(active_map.get("calls", [])) if c != CallSid]
        await store.set_json(active_key, {"calls": remaining}, ttl_seconds=1800)
    return {"status": "recorded", "call_sid": CallSid}


@router.get("/audio/{audio_id}")
async def serve_audio_clip(audio_id: str) -> Response:
    """Serve cached ElevenLabs synthesized MP3 clip across stateless instances via shared store."""
    clip = await get_audio_clip_shared(audio_id)
    if clip is None:
        raise HTTPException(status_code=404, detail="Audio clip expired or not found.")
    audio_bytes, media_type = clip
    return Response(content=audio_bytes, media_type=media_type)


@router.post("/process-audio")
async def process_audio_turn(
    request: Request,
    audio: UploadFile | None = File(default=None),
    text_override: str = Form(default=""),
    caller_phone: str = Form(default="+919876543210"),
    call_sid: str = Form(default="API-AUDIO-TEST"),
    ctx: TenantContext = Depends(require_permissions("voice:outbound")),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """
    End-to-end Phase 2-4 pipeline endpoint (tenant-authenticated):
    Audio (Deepgram/Whisper STT) -> LangGraph Multi-Agent -> ElevenLabs TTS.
    """
    ok_q, msg_q = await business_service.check_subscription_quota(db, ctx.tenant_id, "calls_count")
    if not ok_q:
        raise HTTPException(status_code=429, detail=msg_q)
    stt_service = SpeechToTextService(settings)
    if audio is not None:
        raw_bytes = await audio.read()
        stt = await stt_service.transcribe_audio_bytes(
            raw_bytes, content_type=audio.content_type or "audio/wav"
        )
    elif text_override.strip():
        stt = stt_service.assess_twilio_speech(text_override, "0.95")
    else:
        raise HTTPException(status_code=400, detail="Provide an audio file or text_override.")

    if stt.is_silence:
        return {
            "status": "silence_detected",
            "transcript": "",
            "reply": "I didn't catch anything. Could you please speak again?",
            "agent": "stt_guard",
        }
    if stt.is_unclear:
        return {
            "status": "unclear_speech",
            "transcript": stt.text,
            "confidence": stt.confidence,
            "reply": "Your audio sounded unclear. Please repeat clearly.",
            "agent": "stt_guard",
            "error": stt.error,
        }

    turn = await VoiceAgentOrchestrator().process_turn(
        db=db,
        call_sid=call_sid,
        caller_phone=caller_phone,
        user_message=stt.text,
        language=stt.language,
        tenant_id=ctx.tenant_id,
    )
    tenant_voice_id = await _resolve_tenant_voice_id(db, ctx.tenant_id, settings)
    tts = await TextToSpeechService(settings).synthesize(turn.reply_text, voice_id_override=tenant_voice_id)
    await business_service.record_turn_metering(
        db,
        call_sid=call_sid,
        tenant_id=ctx.tenant_id,
        latency_ms=turn.latency_ms,
        llm_tokens=turn.tokens_used,
        tts_chars=len(turn.reply_text),
    )
    base_url = _resolve_base_url(request, settings)
    audio_url = f"{base_url}/voice/audio/{tts.audio_id}" if tts.audio_id else ""

    return {
        "status": "ok",
        "transcript": stt.text,
        "language": turn.language,
        "agent": turn.agent_name,
        "intent": turn.intent,
        "reply": turn.reply_text,
        "requires_human_approval": turn.requires_human_approval,
        "handoff_required": turn.handoff_required,
        "tts_provider": tts.provider,
        "audio_url": audio_url,
    }


@router.websocket("/media-stream")
async def twilio_media_stream(websocket: WebSocket) -> None:
    """
    Real-time Twilio Media Streams WebSocket (Phase 2).
    Requires signed ws_stream JWT (?token=... or Twilio customParameters.ws_token),
    detects voice activity (VAD), silence completion, and caller barge-in interruptions.
    """
    await websocket.accept()
    settings = get_settings()
    query_tok = websocket.query_params.get("token", "").strip()
    verified_tenant_id = ""
    if query_tok:
        claims = decode_ws_stream_token(query_tok, settings)
        if claims is None:
            await websocket.close(code=4401, reason="Invalid Media Stream token.")
            return
        verified_tenant_id = str(claims["tid"])

    stt_service = SpeechToTextService(settings)
    tts_service = TextToSpeechService(settings)
    orchestrator = VoiceAgentOrchestrator()

    stream_sid = ""
    call_sid = "WS-UNKNOWN"
    caller_phone = ""
    audio_buffer = bytearray()
    is_speaking = False
    ai_playing = False
    silent_frames = 0

    try:
        while True:
            raw_msg = await websocket.receive_text()
            event = json.loads(raw_msg)
            event_type = event.get("event")

            if event_type == "start":
                start_meta = event.get("start", {})
                stream_sid = start_meta.get("streamSid", "")
                call_sid = start_meta.get("callSid", call_sid)
                custom_params = start_meta.get("customParameters", {})
                caller_phone = custom_params.get("from", "")
                ws_param_tok = str(custom_params.get("ws_token", "")).strip()
                if not verified_tenant_id:
                    claims = decode_ws_stream_token(ws_param_tok, settings) if ws_param_tok else None
                    if claims is None:
                        await websocket.close(code=4401, reason="Missing or invalid Media Stream token.")
                        return
                    verified_tenant_id = str(claims["tid"])
                logger.info(
                    "Media stream started | StreamSid=%s | CallSid=%s | Tenant=%s",
                    stream_sid,
                    call_sid,
                    verified_tenant_id,
                )

            elif event_type == "media":
                if not verified_tenant_id:
                    await websocket.close(code=4401, reason="Unauthenticated Media Stream frame.")
                    return
                payload_b64 = event.get("media", {}).get("payload", "")
                chunk = base64.b64decode(payload_b64) if payload_b64 else b""
                energy = mulaw_rms_energy(chunk)

                if energy >= 350.0:
                    # Barge-in / Interruption handling: stop Twilio playback immediately
                    if ai_playing and stream_sid:
                        await websocket.send_text(json.dumps({"event": "clear", "streamSid": stream_sid}))
                        ai_playing = False
                        logger.info("Barge-in detected on stream %s; cleared AI playback.", stream_sid)
                    is_speaking = True
                    silent_frames = 0
                    audio_buffer.extend(chunk)
                elif is_speaking:
                    silent_frames += 1
                    audio_buffer.extend(chunk)
                    # ~16 frames (~320ms) of trailing silence lowers end-to-end voice turnaround latency
                    if silent_frames >= 16 and len(audio_buffer) >= 1200:
                        utterance = bytes(audio_buffer)
                        audio_buffer.clear()
                        is_speaking = False
                        silent_frames = 0

                        stt = await stt_service.transcribe_audio_bytes(utterance, content_type="audio/basic")
                        if not stt.is_silence and not stt.is_unclear and stt.text:
                            factory = get_session_factory()
                            async with factory() as db:
                                turn = await orchestrator.process_turn(
                                    db=db,
                                    call_sid=call_sid,
                                    caller_phone=caller_phone,
                                    user_message=stt.text,
                                    language=detect_language_hint(stt.text),
                                    tenant_id=verified_tenant_id,
                                )
                                tenant_voice_id = await _resolve_tenant_voice_id(db, verified_tenant_id, settings)
                            tts = await tts_service.synthesize(
                                turn.reply_text,
                                output_format="ulaw_8000",
                                voice_id_override=tenant_voice_id,
                            )
                            if not tts.used_fallback and tts.audio_bytes and stream_sid:
                                ai_playing = True
                                encoded = base64.b64encode(tts.audio_bytes).decode("ascii")
                                await websocket.send_text(
                                    json.dumps(
                                        {
                                            "event": "media",
                                            "streamSid": stream_sid,
                                            "media": {"payload": encoded},
                                        }
                                    )
                                )
                                await asyncio.sleep(0)

            elif event_type == "stop":
                logger.info("Media stream stopped | StreamSid=%s | CallSid=%s", stream_sid, call_sid)
                break
    except WebSocketDisconnect:
        logger.info("Media stream WebSocket disconnected | CallSid=%s", call_sid)
