"""LiveKit TTS adapter for Sarvam AI Instant Voice Cloning (`svc-...` voice IDs)."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import os
import weakref
from dataclasses import dataclass, replace
from typing import Any

import aiohttp
from livekit.agents import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    tokenize,
    tts,
    utils,
)
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS, APIConnectOptions

logger = logging.getLogger(__name__)

_CLONE_WS_URL = "wss://api.sarvam.ai/voices/clone/ws?send_completion_event=true"
_CLONE_STREAM_URL = "https://api.sarvam.ai/voices/clone/stream"
_SAMPLE_RATE = 24000
_NUM_CHANNELS = 1
_KEEPALIVE_INTERVAL = 30.0


@dataclass
class _ClonedTTSOptions:
    voice_id: str
    target_language_code: str
    api_key: str
    pace: float = 1.02
    speech_sample_rate: int = _SAMPLE_RATE
    output_audio_codec: str = "linear16"
    ws_url: str = _CLONE_WS_URL
    stream_url: str = _CLONE_STREAM_URL


class SarvamClonedVoiceTTS(tts.TTS):
    """Streaming LiveKit TTS backed by Sarvam Instant Voice Cloning (`wss://api.sarvam.ai/voices/clone/ws`)."""

    is_cloned_voice: bool = True

    def __init__(
        self,
        *,
        voice_id: str,
        target_language_code: str = "en-IN",
        pace: float = 1.02,
        api_key: str | None = None,
        http_session: aiohttp.ClientSession | None = None,
    ) -> None:
        resolved_key = (api_key or os.environ.get("SARVAM_API_KEY", "")).strip()
        if not resolved_key:
            raise ValueError("Sarvam API key is required for SarvamClonedVoiceTTS.")
        if not voice_id or not voice_id.strip():
            raise ValueError("voice_id is required for SarvamClonedVoiceTTS.")

        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=True),
            sample_rate=_SAMPLE_RATE,
            num_channels=_NUM_CHANNELS,
        )
        self._opts = _ClonedTTSOptions(
            voice_id=voice_id.strip(),
            target_language_code=target_language_code.strip() or "en-IN",
            api_key=resolved_key,
            pace=pace,
        )
        self._session = http_session
        self._streams = weakref.WeakSet[ClonedVoiceStream]()
        self._ws_keepalive_tasks: dict[int, asyncio.Task[None]] = {}
        self._open_ws_ids: set[int] = set()
        self._pool = utils.ConnectionPool[aiohttp.ClientWebSocketResponse](
            connect_cb=self._connect_ws,
            close_cb=self._close_ws,
            max_session_duration=3600,
            mark_refreshed_on_get=False,
        )

    @property
    def voice_id(self) -> str:
        return self._opts.voice_id

    @property
    def model(self) -> str:
        return "sarvam-voice-clone"

    @property
    def provider(self) -> str:
        return "Sarvam"

    def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None:
            self._session = utils.http_context.http_session()
        return self._session

    def update_options(
        self,
        *,
        target_language_code: str | None = None,
        pace: float | None = None,
        **_ignored: Any,
    ) -> None:
        opts = replace(self._opts)
        if target_language_code is not None and target_language_code.strip():
            opts.target_language_code = target_language_code.strip()
        if pace is not None:
            opts.pace = pace
        self._opts = opts

    async def _connect_ws(self, timeout: float) -> aiohttp.ClientWebSocketResponse:
        session = self._ensure_session()
        headers = {"api-subscription-key": self._opts.api_key}
        try:
            ws = await asyncio.wait_for(
                session.ws_connect(
                    self._opts.ws_url,
                    headers=headers,
                    heartbeat=_KEEPALIVE_INTERVAL,
                ),
                timeout,
            )
        except Exception as exc:
            raise APIConnectionError(f"Sarvam clone WebSocket connection failed: {exc}") from exc
        self._start_keepalive(ws)
        self._open_ws_ids.add(id(ws))
        return ws

    async def _close_ws(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        await self._stop_keepalive(ws)
        self._open_ws_ids.discard(id(ws))
        await ws.close()

    def _start_keepalive(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        existing = self._ws_keepalive_tasks.get(id(ws))
        if existing is not None and not existing.done():
            return
        self._ws_keepalive_tasks[id(ws)] = asyncio.create_task(
            self._keepalive_loop(ws), name="sarvam-clone-tts-keepalive"
        )

    async def _stop_keepalive(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        task = self._ws_keepalive_tasks.pop(id(ws), None)
        if task is None or task.done():
            return
        task.cancel()
        with contextlib.suppress(BaseException):
            await task

    async def _keepalive_loop(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        """Send periodic JSON keepalive pings while idle without competing on ws.receive()."""
        try:
            while not ws.closed:
                await asyncio.sleep(_KEEPALIVE_INTERVAL)
                if ws.closed:
                    return
                try:
                    await ws.send_str(json.dumps({"type": "ping"}))
                except asyncio.CancelledError:
                    raise
                except (aiohttp.ClientError, ConnectionError, RuntimeError):
                    with contextlib.suppress(KeyError, ValueError, RuntimeError):
                        self._pool.remove(ws)
                    return
        except asyncio.CancelledError:
            pass

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> ClonedVoiceChunkedStream:
        return ClonedVoiceChunkedStream(tts=self, input_text=text, conn_options=conn_options)

    def stream(
        self, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> ClonedVoiceStream:
        stream = ClonedVoiceStream(tts=self, conn_options=conn_options)
        self._streams.add(stream)
        return stream

    def prewarm(self) -> None:
        self._pool.prewarm()

    async def aclose(self) -> None:
        for stream in list(self._streams):
            await stream.aclose()
        self._streams.clear()
        for task in list(self._ws_keepalive_tasks.values()):
            if not task.done():
                task.cancel()
                with contextlib.suppress(BaseException):
                    await task
        self._ws_keepalive_tasks.clear()
        self._open_ws_ids.clear()
        await self._pool.aclose()


class ClonedVoiceChunkedStream(tts.ChunkedStream):
    def __init__(
        self,
        *,
        tts: SarvamClonedVoiceTTS,
        input_text: str,
        conn_options: APIConnectOptions,
    ) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._tts = tts
        self._opts = replace(tts._opts)

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        form = aiohttp.FormData()
        form.add_field("voice_id", self._opts.voice_id)
        form.add_field("text", self._input_text)
        form.add_field("language_code", self._opts.target_language_code)
        headers = {"api-subscription-key": self._opts.api_key}
        request_id = utils.shortuuid()

        try:
            async with self._tts._ensure_session().post(
                self._opts.stream_url,
                data=form,
                headers=headers,
                timeout=aiohttp.ClientTimeout(
                    total=self._conn_options.timeout,
                    sock_connect=self._conn_options.timeout,
                ),
            ) as res:
                if res.status != 200:
                    body = await res.text()
                    raise APIStatusError(
                        message=f"Sarvam Clone TTS error ({res.status}): {body}",
                        status_code=res.status,
                        body=body,
                    )
                output_emitter.initialize(
                    request_id=request_id,
                    sample_rate=_SAMPLE_RATE,
                    num_channels=_NUM_CHANNELS,
                    mime_type="audio/mpeg",
                )
                async for chunk in res.content.iter_chunked(4096):
                    if chunk:
                        output_emitter.push(chunk)
        except TimeoutError as exc:
            raise APITimeoutError() from exc
        except (aiohttp.ClientError, ConnectionError) as exc:
            raise APIConnectionError(f"Sarvam clone HTTP stream failed: {exc}") from exc


class ClonedVoiceStream(tts.SynthesizeStream):
    def __init__(
        self, *, tts: SarvamClonedVoiceTTS, conn_options: APIConnectOptions
    ) -> None:
        super().__init__(tts=tts, conn_options=conn_options)
        self._tts = tts
        self._opts = replace(tts._opts)
        self._segments_ch = utils.aio.Chan[tokenize.SentenceStream]()

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        self._segments_ch = utils.aio.Chan[tokenize.SentenceStream]()
        request_id = utils.shortuuid()
        output_emitter.initialize(
            request_id=request_id,
            sample_rate=_SAMPLE_RATE,
            num_channels=_NUM_CHANNELS,
            mime_type="audio/pcm",
            stream=True,
            frame_size_ms=50,
        )

        async def _tokenize_input() -> None:
            word_stream: tokenize.SentenceStream | None = None
            tokenizer = tokenize.basic.SentenceTokenizer()
            async for item in self._input_ch:
                if isinstance(item, str):
                    if word_stream is None:
                        word_stream = tokenizer.stream()
                        self._segments_ch.send_nowait(word_stream)
                    word_stream.push_text(item)
                elif isinstance(item, self._FlushSentinel):
                    if word_stream is not None:
                        word_stream.end_input()
                    word_stream = None
            if word_stream is not None:
                word_stream.end_input()
            self._segments_ch.close()

        async def _process_segments() -> None:
            async for word_stream in self._segments_ch:
                await self._run_ws(word_stream, output_emitter)

        tasks = [
            asyncio.create_task(_tokenize_input()),
            asyncio.create_task(_process_segments()),
        ]
        try:
            await asyncio.gather(*tasks)
        except (APIStatusError, APIConnectionError, APITimeoutError):
            raise
        except TimeoutError:
            raise APITimeoutError() from None
        except Exception as exc:
            raise APIConnectionError(f"Sarvam clone TTS stream failed: {exc}") from exc
        finally:
            await utils.aio.gracefully_cancel(*tasks)
            output_emitter.end_input()

    async def _run_ws(
        self,
        word_stream: tokenize.SentenceStream,
        output_emitter: tts.AudioEmitter,
    ) -> None:
        segment_id = utils.shortuuid()
        output_emitter.start_segment(segment_id=segment_id)
        input_sent = asyncio.Event()
        segment_ended = False

        async def _send_task(ws: aiohttp.ClientWebSocketResponse) -> None:
            try:
                config_msg = {
                    "type": "config",
                    "data": {
                        "voice_id": self._opts.voice_id,
                        "target_language_code": self._opts.target_language_code,
                        "speech_sample_rate": self._opts.speech_sample_rate,
                        "output_audio_codec": self._opts.output_audio_codec,
                        "pace": self._opts.pace,
                    },
                }
                await ws.send_str(json.dumps(config_msg))
                input_sent.set()

                started = False
                async for word in word_stream:
                    if not started:
                        self._mark_started()
                        started = True
                    await ws.send_str(
                        json.dumps({"type": "text", "data": {"text": word.token}})
                    )
                await ws.send_str(json.dumps({"type": "flush"}))
            except (aiohttp.ClientError, ConnectionResetError, RuntimeError) as exc:
                raise APIConnectionError(
                    f"Sarvam clone WebSocket closed while sending: {exc}"
                ) from exc
            finally:
                input_sent.set()

        async def _recv_task(ws: aiohttp.ClientWebSocketResponse) -> None:
            nonlocal segment_ended
            await input_sent.wait()
            while True:
                try:
                    msg = await ws.receive(timeout=self._conn_options.timeout)
                except TimeoutError as exc:
                    raise APITimeoutError("Sarvam clone WebSocket receive timeout") from exc

                if msg.type in (
                    aiohttp.WSMsgType.CLOSE,
                    aiohttp.WSMsgType.CLOSED,
                    aiohttp.WSMsgType.CLOSING,
                ):
                    close_code = ws.close_code if ws.close_code is not None else msg.data
                    if close_code not in (1000, 1001, None):
                        raise APIStatusError(
                            message=f"Sarvam clone WebSocket closed unexpectedly ({close_code})",
                            status_code=int(close_code) if isinstance(close_code, int) else -1,
                        )
                    if not segment_ended:
                        output_emitter.end_segment()
                        segment_ended = True
                    break

                if msg.type == aiohttp.WSMsgType.ERROR:
                    raise APIConnectionError(f"Sarvam clone WebSocket error: {msg.data}")

                if msg.type != aiohttp.WSMsgType.TEXT:
                    continue

                resp = json.loads(msg.data)
                msg_type = resp.get("type")
                if msg_type == "audio":
                    b64 = resp.get("data", {}).get("audio", "")
                    if b64:
                        output_emitter.push(base64.b64decode(b64))
                elif msg_type == "error":
                    err_data = resp.get("data", {})
                    err_msg = err_data.get("message", "Unknown clone TTS error")
                    raise APIStatusError(
                        message=f"Sarvam clone TTS API error: {err_msg}",
                        status_code=int(err_data.get("code", 500))
                        if str(err_data.get("code", "")).isdigit()
                        else 500,
                    )
                elif msg_type == "event" and resp.get("data", {}).get("event_type") == "final":
                    if not segment_ended:
                        output_emitter.end_segment()
                        segment_ended = True
                    break

        async with self._tts._pool.connection(timeout=self._conn_options.timeout) as ws:
            self._opts = replace(self._tts._opts)
            await self._tts._stop_keepalive(ws)
            send_t = asyncio.create_task(_send_task(ws))
            recv_t = asyncio.create_task(_recv_task(ws))
            try:
                await asyncio.gather(send_t, recv_t)
            except BaseException:
                with contextlib.suppress(Exception):
                    self._tts._pool.remove(ws)
                with contextlib.suppress(Exception):
                    await ws.close()
                raise
            finally:
                input_sent.set()
                await utils.aio.gracefully_cancel(send_t, recv_t)
            if not ws.closed:
                self._tts._start_keepalive(ws)

    async def aclose(self) -> None:
        self._segments_ch.close()
        await super().aclose()
