"""Plivo and Exotel inbound SIP/telephony routing & webhook signature helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
from collections.abc import Mapping
from urllib.parse import parse_qs, unquote, urlsplit
from xml.sax.saxutils import escape


def verify_plivo_signature(
    *,
    request_url: str,
    nonce: str,
    signature: str,
    auth_token: str,
    form: Mapping[str, str],
) -> bool:
    """Verify a Plivo V3 POST with the canonical URL and complete form."""
    if not (auth_token and nonce and signature and request_url):
        return False
    url = urlsplit(request_url)
    query = parse_qs(url.query, keep_blank_values=True)
    canonical = f"{url.scheme}://{url.netloc}{unquote(url.path)}"
    if query or form:
        canonical += "?" + "&".join(f"{name}={query[name][0]}" for name in sorted(query))
    if query and form:
        canonical += "."
    canonical += "".join(f"{name}{form[name]}" for name in sorted(form))
    digest = hmac.new(
        auth_token.encode("utf-8"),
        f"{canonical}.{nonce}".encode(),
        hashlib.sha256,
    ).digest()
    expected = base64.b64encode(digest)
    return any(hmac.compare_digest(expected, token.strip().encode()) for token in signature.split(","))


def verify_exotel_signature(
    *,
    payload_str: str,
    signature: str = "",
    token_param: str = "",
    api_token: str = "",
) -> bool:
    """Verify Exotel webhook via `X-Exotel-Signature` HMAC-SHA256 or shared token."""
    if not api_token:
        return False
    if signature:
        digest_b64 = base64.b64encode(
            hmac.new(
                api_token.encode("utf-8"),
                payload_str.encode("utf-8"),
                hashlib.sha256,
            ).digest()
        ).decode("ascii")
        digest_hex = hmac.new(
            api_token.encode("utf-8"),
            payload_str.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        sig_clean = signature.strip()
        return hmac.compare_digest(digest_b64, sig_clean) or hmac.compare_digest(
            digest_hex, sig_clean.lower()
        )
    if token_param:
        return hmac.compare_digest(api_token, token_param.strip())
    return False


def build_plivo_sip_xml(
    *,
    sip_uri: str,
    caller_id: str,
    greeting_text: str = "",
) -> str:
    """Return Plivo XML that routes an inbound PSTN call to LiveKit SIP."""
    safe_sip = escape(sip_uri.strip())
    safe_caller_id = escape(caller_id.strip())
    speak_block = (
        f"  <Speak>{escape(greeting_text.strip())}</Speak>\n"
        if greeting_text.strip()
        else ""
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        f"{speak_block}"
        f'  <Dial callerId="{safe_caller_id}" timeLimit="1800">\n'
        f"    <User>{safe_sip}</User>\n"
        "  </Dial>\n"
        "</Response>\n"
    )


def build_exotel_sip_payload(
    *,
    sip_uri: str,
    caller_number: str,
    called_did: str,
    call_sid: str,
) -> dict[str, str]:
    """Return structured Exotel routing instructions pointing to LiveKit SIP."""
    return {
        "provider": "exotel",
        "action": "connect_sip",
        "call_sid": call_sid,
        "from": caller_number,
        "to": called_did,
        "sip_uri": sip_uri,
    }
