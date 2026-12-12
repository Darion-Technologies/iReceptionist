"""AI speech pipeline factory (STT, LLM, TTS, VAD) driven by ClientConfig."""

from __future__ import annotations

from typing import Any

from livekit import rtc
from livekit.agents import llm as lk_llm
from livekit.agents import stt as lk_stt
from livekit.agents import tts as lk_tts
from livekit.plugins import cartesia, deepgram, elevenlabs, groq, openai, sarvam, silero

from ireceptionist.agent.sarvam_clone_tts import SarvamClonedVoiceTTS
from ireceptionist.config.schema import VoicePipelineProfile
from ireceptionist.settings import AppSettings


def _build_deepgram_stt(profile: VoicePipelineProfile, settings: AppSettings) -> Any:
    lang = (
        profile.stt_language
        if profile.stt_language and profile.stt_language != "unknown"
        else "en-IN"
    )
    kwargs: dict[str, Any] = {
        "model": profile.stt_model if profile.stt_provider == "deepgram" and profile.stt_model else "nova-2",
        "language": lang,
        "smart_format": True,
        "interim_results": True,
    }
    if settings.deepgram_api_key:
        kwargs["api_key"] = settings.deepgram_api_key
    return deepgram.STT(**kwargs)


def build_stt(
    profile: VoicePipelineProfile,
    settings: AppSettings,
    *,
    keyterms: list[str] | None = None,
) -> Any:
    provider = profile.stt_provider
    if provider == "deepgram":
        return _build_deepgram_stt(profile, settings)

    if provider == "groq":
        kwargs = {
            "model": profile.stt_model or "whisper-large-v3-turbo",
            "language": (profile.stt_language or "en").split("-")[0],
        }
        if settings.groq_api_key:
            kwargs["api_key"] = settings.groq_api_key
        return groq.STT(**kwargs)

    if provider == "sarvam":
        kwargs = {
            "model": profile.stt_model or "saaras:v4",
            "language": profile.stt_language or "unknown",
            "flush_signal": True,
            "high_vad_sensitivity": False,
        }
        if keyterms:
            kwargs["keyterms"] = keyterms
        if settings.sarvam_api_key:
            kwargs["api_key"] = settings.sarvam_api_key
        return sarvam.STT(**kwargs)

    raise ValueError(f"Unsupported STT provider: {provider}")


def build_stt_with_fallback(
    profile: VoicePipelineProfile,
    settings: AppSettings,
    *,
    keyterms: list[str] | None = None,
) -> Any:
    """Build primary STT wrapped with cross-provider streaming fallback when spare keys exist."""
    primary = build_stt(profile, settings, keyterms=keyterms)
    fallbacks: list[Any] = []
    if profile.stt_provider != "deepgram" and settings.deepgram_api_key.strip():
        fallbacks.append(_build_deepgram_stt(profile, settings))
    if profile.stt_provider != "sarvam" and settings.sarvam_api_key.strip():
        sarvam_kwargs: dict[str, Any] = {
            "model": "saaras:v4",
            "language": profile.stt_language or "unknown",
            "flush_signal": True,
            "high_vad_sensitivity": False,
            "api_key": settings.sarvam_api_key,
        }
        if keyterms:
            sarvam_kwargs["keyterms"] = keyterms
        fallbacks.append(sarvam.STT(**sarvam_kwargs))
    if not fallbacks:
        return primary
    return lk_stt.FallbackAdapter(
        [primary, *fallbacks],
        attempt_timeout=8.0,
        max_retry_per_stt=0,
        retry_interval=60.0,
    )


def _build_groq_instance(model: str, api_key: str) -> groq.LLM:
    kwargs: dict[str, Any] = {
        "model": model,
        "temperature": 0.6,
        "max_completion_tokens": 160,
        "max_retries": 0,
    }
    if model.startswith("openai/gpt-oss"):
        kwargs["reasoning_effort"] = "low"
    if api_key:
        kwargs["api_key"] = api_key
    return groq.LLM(**kwargs)


def _build_groq_instances(primary: str, settings: AppSettings) -> list[groq.LLM]:
    # Each Groq model has an independent TPM bucket; fast-failover prevents 20s 429 or 404 stalls.
    candidates = list(
        dict.fromkeys(
            m
            for m in (
                primary,
                settings.groq_model,
                "qwen/qwen3.8-27b",
                "openai/gpt-oss-20b",
                "openai/gpt-oss-120b",
            )
            if m and m.strip()
        )
    )
    return [_build_groq_instance(m, settings.groq_api_key) for m in candidates]


def build_llm(profile: VoicePipelineProfile, settings: AppSettings) -> Any:
    provider = profile.llm_provider
    if provider == "sarvam":
        model = profile.llm_model or settings.sarvam_llm_model
        return openai.LLM(
            model=model,
            base_url="https://api.sarvam.ai/v1",
            api_key=settings.sarvam_api_key,
            temperature=0.65,
            max_completion_tokens=110,
            max_retries=0,
        )

    if provider == "groq":
        primary = profile.llm_model or settings.groq_model
        instances = _build_groq_instances(primary, settings)
        return lk_llm.FallbackAdapter(
            instances,
            attempt_timeout=6.0,
            first_token_timeout=3.5,
        )

    if provider == "openai":
        kwargs = {
            "model": profile.llm_model or settings.openai_model,
            "temperature": 0.6,
            "max_completion_tokens": 160,
        }
        if settings.openai_api_key:
            kwargs["api_key"] = settings.openai_api_key
        return openai.LLM(**kwargs)

    raise ValueError(f"Unsupported LLM provider: {provider}")


def build_llm_with_fallback(profile: VoicePipelineProfile, settings: AppSettings) -> Any:
    """Build primary LLM wrapped with cross-provider fallback when spare API keys are configured."""
    primary = build_llm(profile, settings)
    if profile.llm_provider == "groq":
        return primary

    instances: list[Any] = [primary]
    if settings.groq_api_key.strip():
        instances.extend(_build_groq_instances(settings.groq_model, settings))
    if profile.llm_provider != "openai" and settings.openai_api_key.strip():
        instances.append(
            openai.LLM(
                model=settings.openai_model,
                temperature=0.6,
                max_completion_tokens=160,
                api_key=settings.openai_api_key,
            )
        )
    if len(instances) == 1:
        return primary
    return lk_llm.FallbackAdapter(
        instances,
        attempt_timeout=5.0,
        first_token_timeout=3.0,
        max_retry_per_llm=0,
        retry_interval=60.0,
    )


def build_tts(profile: VoicePipelineProfile, settings: AppSettings) -> Any:
    provider = profile.tts_provider
    if provider == "sarvam":
        voice = (profile.tts_voice or "").strip()
        if voice.startswith("svc-"):
            return SarvamClonedVoiceTTS(
                voice_id=voice,
                target_language_code=profile.tts_language or "en-IN",
                pace=1.02,
                api_key=settings.sarvam_api_key,
            )
        model = profile.tts_model or "bulbul:v4-flash"
        kwargs: dict[str, Any] = {
            "model": model,
            "target_language_code": profile.tts_language or "en-IN",
            "speaker": profile.tts_voice or (
                "simran_en_sales" if model == "bulbul:v4-flash" else "priya"
            ),
            "pace": 1.0,
            "temperature": 0.75,
        }
        if model == "bulbul:v4-flash":
            kwargs.update(
                {
                    "output_audio_codec": "linear16",
                    "speech_sample_rate": 22050,
                    "min_buffer_size": 90,
                    "max_chunk_length": 220,
                    "enable_preprocessing": True,
                }
            )
        if settings.sarvam_api_key:
            kwargs["api_key"] = settings.sarvam_api_key
        return sarvam.TTS(**kwargs)

    if provider == "cartesia":
        kwargs = {
            "voice": profile.tts_voice,
            "language": (profile.tts_language or "en").split("-")[0],
        }
        if settings.cartesia_api_key:
            kwargs["api_key"] = settings.cartesia_api_key
        return cartesia.TTS(**kwargs)

    if provider == "elevenlabs":
        kwargs = {
            "voice_id": profile.tts_voice,
            "language": (profile.tts_language or "en").split("-")[0],
        }
        if settings.eleven_api_key:
            kwargs["api_key"] = settings.eleven_api_key
        return elevenlabs.TTS(**kwargs)

    if provider == "deepgram":
        kwargs = {"model": profile.tts_voice or "aura-2-andromeda-en"}
        if settings.deepgram_api_key:
            kwargs["api_key"] = settings.deepgram_api_key
        return deepgram.TTS(**kwargs)

    raise ValueError(f"Unsupported TTS provider: {provider}")


def build_tts_with_fallback(
    profile: VoicePipelineProfile, settings: AppSettings
) -> tuple[Any, Any]:
    """Return `(session_tts, primary_tts)` so tools adjust `primary_tts` while session has failover."""
    primary = build_tts(profile, settings)
    fallbacks: list[Any] = []
    if profile.tts_provider != "deepgram" and settings.deepgram_api_key.strip():
        fallbacks.append(
            deepgram.TTS(model="aura-2-andromeda-en", api_key=settings.deepgram_api_key)
        )
    if profile.tts_provider != "cartesia" and settings.cartesia_api_key.strip():
        raw_voice = (profile.tts_voice or "").strip()
        cartesia_voice = (
            raw_voice
            if len(raw_voice) == 36 and raw_voice.count("-") == 4
            else "f786b574-daa5-4673-aa0c-cbe3e8534c02"
        )
        fallbacks.append(
            cartesia.TTS(
                voice=cartesia_voice,
                language=(profile.tts_language or "en").split("-")[0],
                api_key=settings.cartesia_api_key,
            )
        )
    if profile.tts_provider != "elevenlabs" and settings.eleven_api_key.strip():
        raw_voice = (profile.tts_voice or "").strip()
        el_kwargs: dict[str, Any] = {
            "language": (profile.tts_language or "en").split("-")[0],
            "api_key": settings.eleven_api_key,
        }
        if raw_voice and len(raw_voice) >= 16 and not raw_voice.startswith("svc-"):
            el_kwargs["voice_id"] = raw_voice
        fallbacks.append(elevenlabs.TTS(**el_kwargs))
    if not fallbacks:
        return primary, primary
    return lk_tts.FallbackAdapter([primary, *fallbacks], max_retry_per_tts=0), primary


def build_vad() -> silero.VAD:
    # Balanced thresholds prevent distant background chatter from triggering false turns or cutting mid-pause.
    return silero.VAD.load(
        min_speech_duration=0.14,
        min_silence_duration=0.45,
        prefix_padding_duration=0.35,
        activation_threshold=0.68,
        deactivation_threshold=0.50,
    )


class WebRtcNoiseSuppressionProcessor(rtc.FrameProcessor[rtc.AudioFrame]):
    """In-process WebRTC noise suppression + high-pass filter for noisy telephony/mic streams."""

    def __init__(self) -> None:
        self._enabled = True
        self._apm = rtc.AudioProcessingModule(
            echo_cancellation=False,
            noise_suppression=True,
            high_pass_filter=True,
            auto_gain_control=False,
        )

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = bool(value)

    def _process(self, frame: rtc.AudioFrame) -> rtc.AudioFrame:
        if (
            not self._enabled
            or frame.sample_rate <= 0
            or frame.sample_rate % 100 != 0
            or frame.num_channels <= 0
        ):
            return frame

        samples_per_10ms = frame.sample_rate // 100
        if frame.samples_per_channel == samples_per_10ms:
            self._apm.process_stream(frame)
            return frame

        if (
            frame.samples_per_channel < samples_per_10ms
            or frame.samples_per_channel % samples_per_10ms != 0
        ):
            return frame

        raw = bytearray(frame.data.tobytes() if hasattr(frame.data, "tobytes") else frame.data)
        chunk_bytes = samples_per_10ms * frame.num_channels * 2
        if len(raw) < chunk_bytes:
            return frame

        for offset in range(0, len(raw) - chunk_bytes + 1, chunk_bytes):
            sub_frame = rtc.AudioFrame(
                data=bytearray(raw[offset : offset + chunk_bytes]),
                sample_rate=frame.sample_rate,
                num_channels=frame.num_channels,
                samples_per_channel=samples_per_10ms,
            )
            self._apm.process_stream(sub_frame)
            raw[offset : offset + chunk_bytes] = (
                sub_frame.data.tobytes()
                if hasattr(sub_frame.data, "tobytes")
                else bytes(sub_frame.data)
            )

        return rtc.AudioFrame(
            data=raw,
            sample_rate=frame.sample_rate,
            num_channels=frame.num_channels,
            samples_per_channel=frame.samples_per_channel,
        )

    def _close(self) -> None:
        self._enabled = False
