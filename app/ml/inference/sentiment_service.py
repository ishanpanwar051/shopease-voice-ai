"""Lazy-loaded Multilingual Sentiment, Emotion & Urgency NLP service.

Uses compact DistilBERT multilingual sentiment model (`lxyuan/distilbert-base-multilingual-cased-sentiments-student`)
with CPU-safe lazy initialization (fits 7.65 GB RAM comfortably) and honest confidence reporting.
If model weights are unavailable offline, gracefully degrades to a clearly labeled fallback engine.
"""

from __future__ import annotations

import logging
import os

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SentimentPrediction
from app.ml.config import DEFAULT_SENTIMENT_MODEL_ID
from app.ml.features.text_preprocess import detect_script_language, normalize_support_text

logger = logging.getLogger("shopease.ml.sentiment")

_PIPELINE_STATE: dict[str, object] = {
    "loaded": False,
    "pipeline": None,
    "error": "",
    "model_id": DEFAULT_SENTIMENT_MODEL_ID,
}

_ANGER_CUES = (
    "unacceptable", "worst", "fraud", "scam", "twice", "unauthorized", "legal", "lawyer",
    "consumer court", "terrible", "horrible", "ghatiya", "bekar", "thug", "loot", "do baar",
    "kat gaye", "kat gaya", "खराब", "दो बार", "कार्रवाई", "गुस्सा", "धोखा", "टूटा",
)
_FRUSTRATION_CUES = (
    "waiting", "nobody is helping", "no one", "delayed", "delay", "stuck", "broken", "damaged",
    "disappointed", "frustrated", "stopped working", "missing", "wrong item", "late",
    "pareshaan", "pareshan", "nahi aaya", "nahi kar raha", "koi madad", "din se",
    "परेशान", "देरी", "मदद नहीं", "बदलाव नहीं",
)
_URGENCY_HIGH_CUES = (
    "urgent", "urgently", "immediately", "right now", "asap", "escalate", "manager",
    "fraud", "twice", "5 days", "7 days", "week", "turant", "abhi", "do baar",
    "तुरंत", "अभी", "पांच दिन", "दो बार",
)
_URGENCY_MED_CUES = (
    "delayed", "delay", "late", "damaged", "broken", "refund", "address", "wrong",
    "stuck", "pickup", "pareshaan", "din se", "परेशान", "देरी", "रिफंड",
)
_POSITIVE_CUES = (
    "thank", "thanks", "great", "awesome", "amazing", "love", "happy", "smooth", "perfect",
    "five stars", "appreciate", "fast", "good quality", "badhiya", "shukriya", "accha",
    "zabardast", "paisa vasool", "धन्यवाद", "शानदार", "बढ़िया", "पसंद",
)
_NEUTRAL_QUESTION_CUES = (
    "status", "what is", "when", "where", "how", "warranty", "invoice", "tracking", "policy",
    "available", "return window", "change my delivery", "kahan", "kitni", "kya", "कहाँ", "क्या", "कितनी",
)


def _load_transformer_pipeline(allow_download: bool = True):
    if _PIPELINE_STATE["loaded"]:
        return _PIPELINE_STATE["pipeline"]

    _PIPELINE_STATE["loaded"] = True
    if os.environ.get("SHOPEASE_DISABLE_HF_DOWNLOAD") == "1" and not allow_download:
        _PIPELINE_STATE["error"] = "HF download disabled by environment."
        return None
    if os.environ.get("SHOPEASE_DISABLE_TRANSFORMER") == "1":
        _PIPELINE_STATE["error"] = "Transformer disabled via SHOPEASE_DISABLE_TRANSFORMER=1."
        return None

    try:
        from transformers import pipeline

        model_id = os.environ.get("SHOPEASE_SENTIMENT_MODEL", DEFAULT_SENTIMENT_MODEL_ID)
        _PIPELINE_STATE["model_id"] = model_id
        pipe = pipeline(
            "text-classification",
            model=model_id,
            top_k=None,
            device=-1,  # CPU-safe for 7.65 GB RAM laptop
            truncation=True,
            max_length=256,
        )
        _PIPELINE_STATE["pipeline"] = pipe
        logger.info("Loaded multilingual sentiment Transformer: %s", model_id)
        return pipe
    except Exception as exc:
        _PIPELINE_STATE["error"] = str(exc)[:240]
        logger.warning("Could not load Transformer sentiment model (%s); using calibrated fallback.", exc)
        return None


def _derive_emotion_and_urgency(text: str, sentiment: str, sent_conf: float) -> tuple[str, str]:
    low = text.lower()
    if sentiment == "negative":
        if any(cue in low for cue in _ANGER_CUES):
            emotion = "anger"
        else:
            emotion = "frustration"
    elif sentiment == "positive":
        emotion = "satisfaction"
    else:
        emotion = "neutral"

    if any(cue in low for cue in _URGENCY_HIGH_CUES) or emotion == "anger":
        urgency = "high"
    elif any(cue in low for cue in _URGENCY_MED_CUES) or (emotion == "frustration" and sent_conf >= 0.55):
        urgency = "medium"
    else:
        urgency = "low"
    return emotion, urgency


def _fallback_sentiment(text: str) -> tuple[str, float]:
    low = text.lower()
    neg_hits = sum(1 for c in _ANGER_CUES + _FRUSTRATION_CUES if c in low)
    pos_hits = sum(1 for c in _POSITIVE_CUES if c in low)
    neu_hits = sum(1 for c in _NEUTRAL_QUESTION_CUES if c in low)
    if neg_hits > pos_hits:
        return "negative", round(min(0.92, 0.58 + 0.12 * neg_hits), 4)
    if pos_hits > neg_hits and pos_hits > 0:
        return "positive", round(min(0.92, 0.58 + 0.12 * pos_hits), 4)
    if neu_hits > 0:
        return "neutral", round(min(0.84, 0.60 + 0.06 * neu_hits), 4)
    return "neutral", 0.52


def analyze_sentiment(text: str, force_fallback: bool = False) -> dict[str, object]:
    """
    Analyze sentiment, emotion, and urgency for English, Hinglish, or Hindi text.
    Never claims perfection; returns transparent confidence and engine metadata.
    """
    clean = normalize_support_text(text, mask_pii=True)
    lang = detect_script_language(text)
    if not clean:
        return {
            "sentiment": "neutral",
            "emotion": "neutral",
            "urgency": "low",
            "confidence": 0.0,
            "sentiment_score": 0.0,
            "language": lang,
            "model_version": "empty-input",
            "engine": "guard",
        }

    pipe = None if force_fallback else _load_transformer_pipeline()
    if pipe is not None:
        raw_scores = pipe(clean)[0]  # list of {"label": ..., "score": ...}
        score_map = {str(item["label"]).lower(): float(item["score"]) for item in raw_scores}
        # Normalize label names if model emits negative/neutral/positive
        pos = score_map.get("positive", 0.0)
        neu = score_map.get("neutral", 0.0)
        neg = score_map.get("negative", 0.0)
        label, conf = max((("positive", pos), ("neutral", neu), ("negative", neg)), key=lambda x: x[1])
        signed_score = round(pos - neg, 4)
        model_version = str(_PIPELINE_STATE["model_id"])
        engine = "transformer"
    else:
        label, conf = _fallback_sentiment(clean)
        signed_score = round(conf if label == "positive" else (-conf if label == "negative" else 0.0), 4)
        model_version = "bilingual-lexical-fallback-v1"
        engine = "fallback_lexical"

    emotion, urgency = _derive_emotion_and_urgency(clean, label, conf)
    return {
        "sentiment": label,
        "emotion": emotion,
        "urgency": urgency,
        "confidence": round(conf, 4),
        "sentiment_score": signed_score,
        "language": lang,
        "model_version": model_version,
        "engine": engine,
        "caveat": (
            "Multilingual sentiment scores are probabilistic; sarcasm or nuanced Hinglish phrases can reduce accuracy."
        ),
    }


async def analyze_and_log_sentiment(
    db: AsyncSession,
    *,
    tenant_id: str,
    text: str,
    source_type: str = "manual",
    source_id: str = "",
) -> dict[str, object]:
    """Run sentiment/emotion detection and persist masked preview into SentimentPrediction."""
    result = analyze_sentiment(text)
    masked_preview = normalize_support_text(text, mask_pii=True)[:280]
    row = SentimentPrediction(
        tenant_id=tenant_id,
        source_type=source_type[:32],
        source_id=str(source_id)[:64],
        text_preview=masked_preview,
        language=str(result["language"]),
        sentiment=str(result["sentiment"]),
        emotion=str(result["emotion"]),
        urgency=str(result["urgency"]),
        confidence=float(result["confidence"]),  # type: ignore[arg-type]
        model_version=str(result["model_version"]),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {
        "prediction_id": row.id,
        "text_preview": masked_preview,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        **result,
    }
