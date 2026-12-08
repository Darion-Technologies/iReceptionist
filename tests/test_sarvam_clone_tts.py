"""Unit tests for SarvamClonedVoiceTTS WebSocket lifecycle, pool hygiene, and failure modes."""

from __future__ import annotations

import asyncio
import base64
import json
from unittest.mock import AsyncMock

import aiohttp
import pytest
from livekit.agents import (
    DEFAULT_API_CONNECT_OPTIONS,
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
)

from ireceptionist.agent.sarvam_clone_tts import (
    ClonedVoiceChunkedStream,
    ClonedVoiceStream,
    SarvamClonedVoiceTTS,
)


class _FakeEmitter:
    def __init__(self) -> None:
        self.initialized = False
        self.segments_started: list[str] = []
        self.segments_ended = 0
        self.pushed: list[bytes] = []
        self.input_ended = False

    def initialize(self, **_kwargs: object) -> None:
        self.initialized = True

    def start_segment(self, *, segment_id: str) -> None:
        self.segments_started.append(segment_id)

    def push(self, data: bytes) -> None:
        self.pushed.append(data)

    def end_segment(self) -> None:
        self.segments_ended += 1

    def end_input(self) -> None:
        self.input_ended = True


class _FakeWS:
    def __init__(self, messages: list[aiohttp.WSMessage], *, close_code: int | None = 1000) -> None:
        self._messages = list(messages)
        self.sent: list[dict[str, object]] = []
        self.closed = False
        self.close_code = close_code

    async def send_str(self, data: str) -> None:
        self.sent.append(json.loads(data))

    async def receive(self, timeout: float | None = None) -> aiohttp.WSMessage:
        if not self._messages:
            raise TimeoutError("no more messages")
        return self._messages.pop(0)

    async def close(self) -> None:
        self.closed = True


class _FakeHttpSession:
    def __init__(self, ws: _FakeWS) -> None:
        self.ws_connect = AsyncMock(return_value=ws)


@pytest.mark.asyncio
async def test_cloned_voice_stream_emits_audio_and_ends_segment() -> None:
    audio_b64 = base64.b64encode(b"\x01\x02\x03\x04").decode("ascii")
    fake_ws = _FakeWS(
        [
            aiohttp.WSMessage(
                aiohttp.WSMsgType.TEXT,
                json.dumps({"type": "audio", "data": {"audio": audio_b64}}),
                None,
            ),
            aiohttp.WSMessage(
                aiohttp.WSMsgType.TEXT,
                json.dumps({"type": "event", "data": {"event_type": "final"}}),
                None,
            ),
        ]
    )
    tts = SarvamClonedVoiceTTS(
        voice_id="svc-test-voice",
        api_key="sarvam-key",
        http_session=_FakeHttpSession(fake_ws),  # type: ignore[arg-type]
    )
    stream = ClonedVoiceStream(tts=tts, conn_options=DEFAULT_API_CONNECT_OPTIONS)
    stream._input_ch.send_nowait("Hello from Darion.")
    stream._input_ch.close()

    emitter = _FakeEmitter()
    await stream._run(emitter)  # type: ignore[arg-type]

    assert emitter.initialized is True
    assert len(emitter.segments_started) == 1
    assert emitter.segments_ended == 1
    assert emitter.pushed == [b"\x01\x02\x03\x04"]
    assert emitter.input_ended is True
    assert fake_ws.sent[0]["type"] == "config"
    assert fake_ws.sent[-1]["type"] == "flush"
    await tts.aclose()


@pytest.mark.asyncio
async def test_cloned_voice_stream_clean_close_before_final_reports_failure() -> None:
    fake_ws = _FakeWS(
        [aiohttp.WSMessage(aiohttp.WSMsgType.CLOSE, 1000, "")],
        close_code=1000,
    )
    tts = SarvamClonedVoiceTTS(
        voice_id="svc-test-voice",
        api_key="sarvam-key",
        http_session=_FakeHttpSession(fake_ws),  # type: ignore[arg-type]
    )
    stream = ClonedVoiceStream(tts=tts, conn_options=DEFAULT_API_CONNECT_OPTIONS)
    stream._input_ch.send_nowait("Short turn.")
    stream._input_ch.close()

    emitter = _FakeEmitter()
    with pytest.raises(APIConnectionError, match="before synthesis completed"):
        await stream._run(emitter)  # type: ignore[arg-type]

    assert emitter.segments_ended == 0
    assert emitter.input_ended is True
    assert fake_ws.closed is True
    assert not tts._open_ws_ids
    await tts.aclose()


@pytest.mark.asyncio
async def test_cloned_voice_stream_error_evicts_dirty_websocket_from_pool() -> None:
    bad_ws = _FakeWS(
        [
            aiohttp.WSMessage(
                aiohttp.WSMsgType.TEXT,
                json.dumps({"type": "error", "data": {"code": 429, "message": "Rate limit"}}),
                None,
            )
        ]
    )
    tts = SarvamClonedVoiceTTS(
        voice_id="svc-test-voice",
        api_key="sarvam-key",
        http_session=_FakeHttpSession(bad_ws),  # type: ignore[arg-type]
    )
    stream = ClonedVoiceStream(tts=tts, conn_options=DEFAULT_API_CONNECT_OPTIONS)
    stream._input_ch.send_nowait("Test failure eviction.")
    stream._input_ch.close()

    emitter = _FakeEmitter()
    with pytest.raises(APIStatusError, match="Rate limit"):
        await stream._run(emitter)  # type: ignore[arg-type]

    assert bad_ws.closed is True
    assert len(tts._pool._available) == 0  # type: ignore[attr-defined]
    await tts.aclose()


@pytest.mark.asyncio
async def test_cloned_voice_stream_timeout_raises_api_timeout_error() -> None:
    slow_ws = _FakeWS([])  # receive() raises TimeoutError immediately
    tts = SarvamClonedVoiceTTS(
        voice_id="svc-test-voice",
        api_key="sarvam-key",
        http_session=_FakeHttpSession(slow_ws),  # type: ignore[arg-type]
    )
    stream = ClonedVoiceStream(tts=tts, conn_options=DEFAULT_API_CONNECT_OPTIONS)
    stream._input_ch.send_nowait("Timeout test.")
    stream._input_ch.close()

    emitter = _FakeEmitter()
    with pytest.raises(APITimeoutError):
        await stream._run(emitter)  # type: ignore[arg-type]

    assert slow_ws.closed is True
    await tts.aclose()


@pytest.mark.asyncio
async def test_cloned_voice_chunked_stream_wraps_client_error() -> None:
    class _FailingSession:
        def post(self, *_args: object, **_kwargs: object):
            raise aiohttp.ClientConnectionError("network down")

    tts = SarvamClonedVoiceTTS(
        voice_id="svc-test-voice",
        api_key="sarvam-key",
        http_session=_FailingSession(),  # type: ignore[arg-type]
    )
    chunked = ClonedVoiceChunkedStream(
        tts=tts,
        input_text="Hello",
        conn_options=DEFAULT_API_CONNECT_OPTIONS,
    )
    with pytest.raises(APIConnectionError, match="network down"):
        await chunked._run(_FakeEmitter())  # type: ignore[arg-type]
    await tts.aclose()


def test_cloned_voice_tts_requires_key_and_voice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with pytest.raises(ValueError, match="Sarvam API key"):
        SarvamClonedVoiceTTS(voice_id="svc-1", api_key="")
    with pytest.raises(ValueError, match="voice_id"):
        SarvamClonedVoiceTTS(voice_id="", api_key="key-1")
    tts = SarvamClonedVoiceTTS(voice_id="svc-1", api_key="key-1")
    tts.update_options(target_language_code="hi-IN", pace=1.05)
    assert tts._opts.target_language_code == "hi-IN"
    assert tts._opts.pace == 1.05
    asyncio.run(tts.aclose())
