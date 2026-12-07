"""Plivo and Exotel inbound SIP/telephony routing helpers."""

from xml.sax.saxutils import escape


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
