"""Twilio webhook signature verification utility (Phase 7 security)."""

import logging
from fastapi import HTTPException, Request, status
from twilio.request_validator import RequestValidator

from app.config import get_settings

logger = logging.getLogger(__name__)


async def verify_twilio_signature(request: Request) -> None:
    """
    Verify X-Twilio-Signature when TWILIO_VALIDATE_SIGNATURE=true.
    Skipped in local dev when disabled so local tunnel/curl testing works smoothly.
    """
    settings = get_settings()
    if not settings.should_validate_twilio_signature():
        return

    auth_token = settings.twilio_auth_token.strip()
    if not auth_token:
        logger.warning("TWILIO_VALIDATE_SIGNATURE is true, but TWILIO_AUTH_TOKEN is empty.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Twilio signature validation enabled without auth token.",
        )

    signature = request.headers.get("X-Twilio-Signature", "")
    if not signature:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing X-Twilio-Signature header.",
        )

    form_data = await request.form()
    params = {str(k): str(v) for k, v in form_data.items()}
    base = settings.public_base_url.strip().rstrip("/")
    url = f"{base}{request.url.path}" if base else str(request.url)

    validator = RequestValidator(auth_token)
    if not validator.validate(url, params, signature):
        logger.warning("Rejected invalid Twilio signature for %s", request.url.path)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Twilio webhook signature.",
        )
