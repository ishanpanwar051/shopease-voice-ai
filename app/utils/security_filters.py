"""Security utilities: PII redaction logging filter and SSRF webhook URL validator."""

import ipaddress
import logging
import re
import socket
from urllib.parse import urlparse

PHONE_RE = re.compile(r"(\+?\d{1,3}[-\s]?)(\d{3,8})(\d{4})")
EMAIL_RE = re.compile(r"([a-zA-Z0-9_.+-])[a-zA-Z0-9_.+-]*(@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)")
BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/=]+", re.IGNORECASE)
SECRET_KV_RE = re.compile(r"((?:api_key|token|secret|password|authorization)=)([^\s&]+)", re.IGNORECASE)


def mask_pii_text(text: str) -> str:
    """Redact phone numbers, emails, bearer tokens, and secrets before logging."""
    masked = BEARER_RE.sub(r"\1[REDACTED]", text)
    masked = SECRET_KV_RE.sub(r"\1[REDACTED]", masked)
    masked = EMAIL_RE.sub(r"\1***\2", masked)
    masked = PHONE_RE.sub(r"\1******\3", masked)
    return masked


class PIIMaskingFilter(logging.Filter):
    """Logging filter that strips sensitive PII and credentials from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        record.msg = mask_pii_text(msg)
        record.args = ()
        return True


def _is_disallowed_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_safe_external_url(url: str, resolve_dns: bool = False) -> str:
    """
    Guard against Server-Side Request Forgery (SSRF) when validating customer/merchant URLs.
    Rejects non-HTTPS URLs, localhost/internal domains, AWS IMDS IPs, and private subnets.
    """
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise ValueError("External integration URLs must use HTTPS.")
    host = (parsed.hostname or "").strip().lower()
    if not host or host in {"localhost", "metadata.google.internal", "host.docker.internal"}:
        raise ValueError("Disallowed internal hostname.")
    if host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("Disallowed internal domain suffix.")

    # Direct IP literal check
    try:
        ipaddress.ip_address(host)
        if _is_disallowed_ip(host):
            raise ValueError("Disallowed private, loopback, or link-local IP address.")
        return cleaned
    except ValueError as exc:
        if "Disallowed" in str(exc):
            raise

    if resolve_dns:
        try:
            addrs = socket.getaddrinfo(host, None)
            for info in addrs:
                resolved_ip = info[4][0]
                if _is_disallowed_ip(resolved_ip):
                    raise ValueError(f"Hostname resolves to restricted internal IP ({resolved_ip}).")
        except socket.gaierror as exc:
            raise ValueError(f"Could not resolve hostname: {host}") from exc

    return cleaned
