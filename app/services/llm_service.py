"""Conversational LLM integration supporting Gemini and OpenAI APIs (Phase 3)."""

from dataclasses import dataclass
import asyncio
import json
import logging
import re
import time
import httpx

from app.config import Settings, get_settings
from app.services.metrics_service import record_llm_metric

logger = logging.getLogger(__name__)

ORDER_PATTERN = re.compile(r"\bORD[- ]?([A-Z0-9]{3,12})\b", re.IGNORECASE)
TRK_PATTERN = re.compile(r"\bTRK[- ]?([A-Z0-9-]{3,20})\b", re.IGNORECASE)
DATE_PATTERN = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")


@dataclass
class LLMResult:
    """Response container from LLM generation including token accounting."""

    text: str
    provider: str
    used_fallback: bool = False
    error: str = ""
    tokens_used: int = 0


def _fallback_extract_intent(user_message: str) -> dict[str, object]:
    """Deterministic bilingual keyword & regex extractor with confidence score."""
    text = user_message.lower()
    order_match = ORDER_PATTERN.search(user_message)
    trk_match = TRK_PATTERN.search(user_message)
    date_match = DATE_PATTERN.search(user_message)

    slot = ""
    if "morning" in text or "subah" in text or "10" in text:
        slot = "10:00 AM - 02:00 PM"
    elif "afternoon" in text or "dopahar" in text or "2" in text:
        slot = "02:00 PM - 06:00 PM"
    elif "evening" in text or "shaam" in text or "6" in text:
        slot = "06:00 PM - 09:00 PM"

    intent = "customer_support"
    confidence = 0.55

    if any(
        w in text
        for w in (
            "human", "representative", "manager", "real person", "agent se baat",
            "insaan", "transfer", "escalate", "angry", "lawyer", "legal",
            "इंसान", "ट्रांसफर", "मैनेजर",
        )
    ):
        intent = "human_handoff"
        confidence = 0.92
    elif (
        any(w in text for w in ("policy", "policies", "faq", "rules", "terms", "पॉलिसी", "नियम"))
        and order_match is None
        and not any(w in text for w in ("i want", "karna", "chahiye", "need a refund", "request"))
    ):
        intent = "customer_support"
        confidence = 0.85
    elif any(
        w in text
        for w in (
            "refund", "money back", "return", "paise wapas", "wapsi",
            "रिफंड", "वापसी", "पैसे वापस",
        )
    ):
        intent = "refund"
        confidence = 0.90 if order_match else 0.80
    elif any(
        w in text
        for w in (
            "expedite", "faster delivery", "fast delivery", "jaldi delivery", "jaldi",
            "2 days", "3 days", "where is", "tracking", "track",
            "shipment", "courier", "delayed", "delay", "not arrived", "kahan pahuncha",
            "kahan hai", "kab pahunchega", "kab tak", "late", "location", "dispatch",
            "कहां पहुंचा", "कहाँ", "कहां है", "कहाँ है", "पहुंचेगा", "कब तक", "ट्रैक", "डिलीवरी",
        )
    ) or (trk_match is not None):
        delivery_signals = (
            "expedite", "faster", "fast", "jaldi", "2 days", "3 days", "where is",
            "shipment", "courier", "delay", "location", "kahan", "kab tak",
            "pahunchega", "late", "not arrived", "tracking", "कहां", "कहाँ", "पहुंचेगा", "कब तक",
        )
        # Differentiate explicit "cancel/reschedule order ORD-..." vs location/delay/expedite inquiries:
        if any(w in text for w in ("cancel", "radd", "reschedule", "shift", "slot", "badal")):
            intent = "order_management"
            confidence = 0.88
        elif "order" in text and order_match and not any(w in text for w in delivery_signals):
            intent = "order_management"
            confidence = 0.88
        elif "track" in text and "order" in text and order_match and "where" not in text and "location" not in text and "shipment" not in text:
            intent = "order_management"
            confidence = 0.86
        else:
            intent = "delivery_tracking"
            confidence = 0.90 if (order_match or trk_match) else 0.78
    elif any(
        w in text
        for w in (
            "order", "status", "reschedule", "cancel", "shift", "kab aayega",
            "ऑर्डर", "रद्द", "कब आएगा",
        )
    ) or order_match is not None:
        intent = "order_management"
        confidence = 0.88 if order_match else 0.76
    elif any(
        w in text
        for w in (
            "product", "quality", "review", "rating", "price", "cost", "warranty",
            "stock", "earbuds", "watch", "smartwatch", "keyboard", "charger",
            "kitne ka", "specs", "good", "kaisa", "प्रोडक्ट", "वारंटी", "कीमत",
        )
    ):
        intent = "product_info"
        confidence = 0.84
    elif any(w in text for w in ("policy", "faq", "help", "madad", "namaste", "hello", "hi", "ticket", "complaint", "मदद", "नमस्ते", "पॉलिसी")):
        intent = "customer_support"
        confidence = 0.75
    else:
        confidence = 0.35

    return {
        "intent": intent,
        "confidence": confidence,
        "order_number": f"ORD-{order_match.group(1).upper()}" if order_match else "",
        "tracking_number": f"TRK-{trk_match.group(1).upper()}" if trk_match else "",
        "delivery_date": date_match.group(1) if date_match else "",
        "delivery_slot": slot,
        "product_query": user_message if intent == "product_info" else "",
        "refund_reason": user_message if intent == "refund" else "",
    }


_PROVIDER_CIRCUIT_UNTIL: dict[str, float] = {}


class LLMService:
    """Async wrapper for Gemini & OpenAI with multi-provider circuit breaker fallback."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _is_circuit_open(self, provider: str) -> bool:
        return time.monotonic() < _PROVIDER_CIRCUIT_UNTIL.get(provider, 0.0)

    def _trip_circuit(self, provider: str, seconds: float = 30.0) -> None:
        _PROVIDER_CIRCUIT_UNTIL[provider] = time.monotonic() + seconds

    async def generate_reply(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 240,
        provider_override: str = "",
        model_override: str = "",
    ) -> LLMResult:
        """Generate a voice-friendly response with tenant provider override & circuit breaker failover."""
        primary = (provider_override or self.settings.llm_provider).lower()
        secondary = "openai" if primary == "gemini" else "gemini"

        first = await self._invoke_provider(
            primary, system_prompt, messages, temperature, max_tokens, model_override=model_override
        )
        if not first.used_fallback and first.text:
            record_llm_metric(first.provider, ok=True, tokens_used=first.tokens_used)
            return first
        record_llm_metric(first.provider, ok=False)

        # Attempt approved secondary provider ONLY if its API key is configured
        has_sec = (
            bool(self.settings.openai_api_key.strip())
            if secondary == "openai"
            else bool(self.settings.gemini_api_key.strip())
        )
        if has_sec and not self._is_circuit_open(secondary):
            second = await self._invoke_provider(secondary, system_prompt, messages, temperature, max_tokens)
            if not second.used_fallback and second.text:
                record_llm_metric(second.provider, ok=True, tokens_used=second.tokens_used)
                return second
            record_llm_metric(second.provider, ok=False)
        return first

    async def _invoke_provider(
        self,
        provider: str,
        system_prompt: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int = 240,
        model_override: str = "",
    ) -> LLMResult:
        if self._is_circuit_open(provider):
            return LLMResult(
                text="",
                provider=f"{provider}-circuit-open",
                used_fallback=True,
                error=f"{provider} circuit breaker is open.",
            )
        if provider == "openai":
            return await self._call_openai(system_prompt, messages, temperature, max_tokens, model_override=model_override)
        return await self._call_gemini(system_prompt, messages, temperature, max_tokens, model_override=model_override)

    async def _call_gemini(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int = 240,
        model_override: str = "",
    ) -> LLMResult:
        api_key = self.settings.gemini_api_key.strip()
        if not api_key:
            return LLMResult(
                text="",
                provider="gemini-fallback",
                used_fallback=True,
                error="GEMINI_API_KEY is not configured.",
            )

        contents = []
        for msg in messages[-10:]:
            role = "model" if msg.get("role") == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": msg.get("content", "")}]})

        active_model = model_override.strip() or self.settings.gemini_model
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{active_model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }

        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=18.0) as client:
                    resp = await client.post(url, params={"key": api_key}, json=payload)
                    resp.raise_for_status()
                    data = resp.json()

                parts = data["candidates"][0]["content"].get("parts", [])
                text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                tokens = int(data.get("usageMetadata", {}).get("totalTokenCount", 0) or 0)
                return LLMResult(
                    text=text,
                    provider=f"gemini:{active_model}",
                    tokens_used=tokens,
                )
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                if exc.response.status_code in {429, 502, 503, 504} and attempt == 0:
                    await asyncio.sleep(0.25)
                    continue
                self._trip_circuit("gemini")
                break
            except Exception as exc:
                last_exc = exc
                if attempt == 0:
                    await asyncio.sleep(0.2)
                    continue
                self._trip_circuit("gemini")
                break

        logger.error("Gemini API call failed: %s", last_exc)
        return LLMResult(
            text="",
            provider="gemini-fallback",
            used_fallback=True,
            error=str(last_exc or "Gemini request failed"),
        )

    async def _call_openai(
        self,
        system_prompt: str,
        messages: list[dict[str, str]],
        temperature: float,
        max_tokens: int = 240,
        model_override: str = "",
    ) -> LLMResult:
        api_key = self.settings.openai_api_key.strip()
        if not api_key:
            return LLMResult(
                text="",
                provider="openai-fallback",
                used_fallback=True,
                error="OPENAI_API_KEY is not configured.",
            )

        chat_messages = [{"role": "system", "content": system_prompt}] + [
            {"role": m.get("role", "user"), "content": m.get("content", "")}
            for m in messages[-10:]
        ]

        active_model = model_override.strip() or self.settings.openai_model
        try:
            async with httpx.AsyncClient(timeout=18.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": active_model,
                        "messages": chat_messages,
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                    },
                )
                resp.raise_for_status()
                data = resp.json()

            text = data["choices"][0]["message"]["content"].strip()
            tokens = int(data.get("usage", {}).get("total_tokens", 0) or 0)
            return LLMResult(
                text=text,
                provider=f"openai:{active_model}",
                tokens_used=tokens,
            )
        except Exception as exc:
            self._trip_circuit("openai")
            logger.error("OpenAI API call failed: %s", exc)
            return LLMResult(text="", provider="openai-fallback", used_fallback=True, error=str(exc))

    async def classify_intent(
        self,
        user_message: str,
        history: list[dict[str, str]],
        provider_override: str = "",
        model_override: str = "",
    ) -> dict[str, object]:
        """Classify caller intent, confidence score, and structured entities (with offline fallback)."""
        fallback = _fallback_extract_intent(user_message)
        if not self.settings.has_llm_credentials():
            return fallback

        classifier_prompt = (
            "You are an intent router for ShopEase e-commerce voice support. "
            "Phone speech-to-text sometimes mishears 'ORD-1001' as 'Audi 10001' or 'order 1001'; normalize "
            "order IDs to 'ORD-XXXX' when clearly meant. "
            "Classify the user message into exactly one intent from: "
            "order_management, delivery_tracking, refund, product_info, customer_support, human_handoff. "
            "Use delivery_tracking specifically for courier location, shipment tracking, delivery delays, or expedited/faster delivery requests. "
            "Return ONLY valid JSON with keys: intent, confidence (0.0 to 1.0 float), order_number, tracking_number, delivery_date, "
            "delivery_slot, product_query, refund_reason. Use empty string when unknown."
        )
        context_msgs = history[-4:] + [{"role": "user", "content": user_message}]
        result = await self.generate_reply(
            classifier_prompt,
            context_msgs,
            temperature=0.0,
            max_tokens=160,
            provider_override=provider_override,
            model_override=model_override,
        )
        if result.used_fallback or not result.text:
            return fallback

        try:
            raw_json = result.text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            parsed = json.loads(raw_json)
            valid_intents = {
                "order_management",
                "delivery_tracking",
                "refund",
                "product_info",
                "customer_support",
                "human_handoff",
            }
            intent = parsed.get("intent", fallback["intent"])
            if intent not in valid_intents:
                intent = fallback["intent"]
            try:
                conf = min(1.0, max(0.0, float(parsed.get("confidence", 0.85))))
            except (TypeError, ValueError):
                conf = float(fallback["confidence"])
            return {
                "intent": intent,
                "confidence": conf,
                "order_number": str(parsed.get("order_number") or fallback["order_number"]),
                "tracking_number": str(parsed.get("tracking_number") or fallback.get("tracking_number", "")),
                "delivery_date": str(parsed.get("delivery_date") or fallback["delivery_date"]),
                "delivery_slot": str(parsed.get("delivery_slot") or fallback["delivery_slot"]),
                "product_query": str(parsed.get("product_query") or fallback["product_query"]),
                "refund_reason": str(parsed.get("refund_reason") or fallback["refund_reason"]),
            }
        except Exception:
            return fallback

    async def summarize_call(self, transcript_lines: list[str]) -> str:
        """Generate a concise 1-2 sentence post-call summary for the Admin Dashboard."""
        if not transcript_lines:
            return "Call connected with no recorded speech turns."

        if not self.settings.has_llm_credentials():
            preview = " | ".join(transcript_lines[:3])
            return f"Call covered {len(transcript_lines)} turns. Preview: {preview[:220]}"

        prompt = (
            "Summarize this customer support phone call in 1 to 2 concise sentences, "
            "mentioning the customer's issue and resolution."
        )
        res = await self.generate_reply(
            prompt,
            [{"role": "user", "content": "\n".join(transcript_lines)}],
            temperature=0.2,
        )
        if res.used_fallback or not res.text:
            preview = " | ".join(transcript_lines[:3])
            return f"Call covered {len(transcript_lines)} turns. Preview: {preview[:220]}"
        return res.text
