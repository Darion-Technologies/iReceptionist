"""Structured JSON logging, request correlation IDs, and secret redaction."""

from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="-")

_DSN_PASSWORD_RE = re.compile(r"(postgres(?:ql)?://[^:\s/@]+:)([^@\s]+)(@)", re.IGNORECASE)
_AUTH_HEADER_RE = re.compile(r"\b(Bearer|Basic)\s+[A-Za-z0-9._\-=+/]{6,}", re.IGNORECASE)
_SECRET_KV_RE = re.compile(
    r"(?i)\b((?:api[-_]?key|auth[-_]?token|authkey|secret|password|cashfree[-_]?secret[-_]?key|"
    r"razorpay[-_]?key[-_]?secret|livekit[-_]?api[-_]?secret|google[-_]?client[-_]?secret|"
    r"database[-_]?url|api[-_]?subscription[-_]?key|x[-_]?client[-_]?secret|plivo[-_]?auth[-_]?token|"
    r"exotel[-_]?api[-_]?token|msg91[-_]?auth[-_]?key|token)\s*[:=]\s*[\"']?)"
    r"([^\s,\"';&]+)"
)
_QUERY_TOKEN_RE = re.compile(
    r"(?i)([?&](?:token|authkey|api_key|secret|client_secret|input_token|code|appsecret_proof)=)([^&\s]+)"
)


def redact_sensitive_text(text: str) -> str:
    """Mask database passwords, bearer tokens, and common secret assignments in log strings."""
    if not text:
        return text
    sanitized = _DSN_PASSWORD_RE.sub(r"\1***\3", text)
    sanitized = _AUTH_HEADER_RE.sub(r"\1 ***", sanitized)
    sanitized = _SECRET_KV_RE.sub(r"\1***", sanitized)
    sanitized = _QUERY_TOKEN_RE.sub(r"\1***", sanitized)
    return sanitized


class SecretRedactingFilter(logging.Filter):
    """Logging filter that scrubs credentials from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            scrubbed = redact_sensitive_text(rendered)
            if scrubbed != rendered:
                record.msg = scrubbed
                record.args = ()
        except (TypeError, ValueError):
            return True
        return True


class JsonLogFormatter(logging.Formatter):
    """Render log records as single-line structured JSON with correlation IDs."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "correlation_id": correlation_id_ctx.get(),
            "message": redact_sensitive_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=True)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger with structured JSON output and credential redaction."""
    root = logging.getLogger()
    numeric_level = getattr(logging, (level or "INFO").upper(), logging.INFO)
    root.setLevel(numeric_level)

    redactor = SecretRedactingFilter()
    for handler in root.handlers:
        if isinstance(handler.formatter, JsonLogFormatter):
            if not any(isinstance(f, SecretRedactingFilter) for f in handler.filters):
                handler.addFilter(redactor)
            return

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(numeric_level)
    stream_handler.setFormatter(JsonLogFormatter())
    stream_handler.addFilter(redactor)
    root.handlers = [stream_handler]
