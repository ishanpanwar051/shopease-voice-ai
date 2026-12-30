"""Bilingual English/Hinglish/Devanagari text preprocessing & PII masking."""

from __future__ import annotations

import re
import unicodedata

from app.utils.security_filters import mask_pii_text

_MULTISPACE_RE = re.compile(r"\s+")
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_ORD_ID_RE = re.compile(r"\bORD-[A-Z0-9]{3,12}\b", re.IGNORECASE)


def normalize_support_text(text: str, mask_pii: bool = True, replace_order_ids: bool = False) -> str:
    """Clean Unicode, collapse whitespace, drop URLs, and optionally mask PII for ML logging/inference."""
    cleaned = unicodedata.normalize("NFKC", text or "").strip()
    if mask_pii:
        cleaned = mask_pii_text(cleaned)
    cleaned = _URL_RE.sub(" ", cleaned)
    if replace_order_ids:
        cleaned = _ORD_ID_RE.sub(" ORDER_ID ", cleaned)
    cleaned = _MULTISPACE_RE.sub(" ", cleaned).strip()
    return cleaned


def detect_script_language(text: str) -> str:
    """Detect Devanagari Hindi, Hinglish, or Indian English for evaluation breakdowns."""
    if not text:
        return "en-IN"
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        return "hi-IN"
    low = text.lower()
    hinglish_markers = (
        "mera", "meri", "mere", "mujhe", "kahan", "kab", "nahi", "nhi", "paise", "wapas",
        "kat", "gaya", "toota", "saman", "turant", "baat", "karao", "pareshaan", "ghatiya",
        "badhiya", "shukriya", "accha", "zyada", "jaldi", "din se", "koi madad", "mila",
    )
    if any(marker in low for marker in hinglish_markers):
        return "hi-IN"
    return "en-IN"


def detect_language_bucket(text: str) -> str:
    """Fine-grained bucket ('en', 'hinglish', 'hindi_devanagari') for per-language eval reports."""
    if any("\u0900" <= ch <= "\u097f" for ch in (text or "")):
        return "hindi_devanagari"
    if detect_script_language(text) == "hi-IN":
        return "hinglish"
    return "en"
