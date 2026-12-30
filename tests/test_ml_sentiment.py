"""Phase 3 tests: Multilingual sentiment, emotion & urgency detection + PII masking + fallback."""

import pytest

from app.ml.features.text_preprocess import detect_language_bucket, normalize_support_text
from app.ml.inference.sentiment_service import analyze_and_log_sentiment, analyze_sentiment
from app.ml.training.evaluate_sentiment import evaluate_sentiment_benchmark


def test_text_preprocess_masks_pii_and_detects_scripts():
    cleaned = normalize_support_text("Call me at +919876543210 or rahul@example.com ASAP")
    assert "9876543210" not in cleaned
    assert "rahul@example.com" not in cleaned
    assert detect_language_bucket("I need my order status") == "en"
    assert detect_language_bucket("Mera order 5 din se late hai") == "hinglish"
    assert detect_language_bucket("मेरा ऑर्डर देर से आया है") == "hindi_devanagari"


def test_sentiment_emotion_urgency_fallback_and_benchmark():
    neg = analyze_sentiment(
        "I have been waiting for my order for 5 days. Nobody is helping me.",
        force_fallback=True,
    )
    assert neg["sentiment"] == "negative"
    assert neg["emotion"] in {"frustration", "anger"}
    assert neg["urgency"] in {"medium", "high"}
    assert 0.0 <= neg["confidence"] <= 1.0

    pos = analyze_sentiment("Thank you so much! Amazing quality and fast delivery.", force_fallback=True)
    assert pos["sentiment"] == "positive"
    assert pos["emotion"] == "satisfaction"

    hi = analyze_sentiment("मेरे खाते से दो बार पैसे कट गए हैं, तुरंत कार्रवाई करें।", force_fallback=True)
    assert hi["sentiment"] == "negative"
    assert hi["urgency"] == "high"

    bench = evaluate_sentiment_benchmark(force_fallback=True, log_mlflow=False, write_artifact=False)
    assert bench["num_samples"] == 56
    assert bench["sentiment_macro_f1"] >= 0.70
    assert "en" in bench["per_language"]
    assert "hinglish" in bench["per_language"]
    assert "hindi_devanagari" in bench["per_language"]


@pytest.mark.asyncio
async def test_sentiment_prediction_logged_with_masked_text(client):
    from app.db.database import get_session_factory
    from app.db.models import DEFAULT_TENANT_ID

    factory = get_session_factory()
    async with factory() as db:
        out = await analyze_and_log_sentiment(
            db,
            tenant_id=DEFAULT_TENANT_ID,
            text="Terrible delay! Call +919811223344 right now.",
            source_type="ticket_message",
            source_id="TKT-101",
        )
        assert out["prediction_id"] > 0
        assert "9811223344" not in out["text_preview"]
