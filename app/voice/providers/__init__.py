"""Concrete local STT and TTS providers."""

from pathlib import Path

from app.core.config import Settings
from app.voice.errors import VoiceProviderUnavailableError
from app.voice.models import SynthesizedAudio, Transcription
from app.voice.providers.faster_whisper import FasterWhisperProvider
from app.voice.providers.piper import PiperProvider
from app.voice.protocols import SpeechToTextProvider, TextToSpeechProvider


class UnavailableSpeechToTextProvider:
    def __init__(self, provider_name: str) -> None:
        self.provider_name = provider_name

    async def transcribe(self, _audio_path: Path) -> Transcription:
        raise VoiceProviderUnavailableError(
            f"The configured STT provider '{self.provider_name}' is not supported."
        )

    def status(self) -> dict[str, object]:
        return {
            "provider": self.provider_name,
            "engine_installed": False,
            "available": False,
            "model_loaded": False,
            "supported_languages": [],
        }


class UnavailableTextToSpeechProvider:
    def __init__(self, provider_name: str) -> None:
        self.provider_name = provider_name

    async def synthesize(
        self,
        text: str,
        *,
        language: str | None = None,
        voice: str | None = None,
    ) -> SynthesizedAudio:
        raise VoiceProviderUnavailableError(
            f"The configured TTS provider '{self.provider_name}' is not supported."
        )

    def status(self) -> dict[str, object]:
        return {
            "provider": self.provider_name,
            "engine_installed": False,
            "available": False,
            "languages": {},
            "supported_languages": [],
        }


def build_stt_provider(settings: Settings) -> SpeechToTextProvider:
    if settings.stt_provider == "faster-whisper":
        return FasterWhisperProvider(
            model_name=settings.stt_model,
            local_files_only=settings.stt_local_files_only,
            device=settings.stt_device,
            compute_type=settings.stt_compute_type,
            model_cache_dir=settings.stt_model_cache_dir,
            cpu_threads=settings.stt_cpu_threads,
        )
    return UnavailableSpeechToTextProvider(settings.stt_provider)


def build_tts_provider(settings: Settings) -> TextToSpeechProvider:
    if settings.tts_provider == "piper":
        return PiperProvider(
            voice_dir=settings.tts_voice_dir,
            voices={
                "en": settings.tts_voice,
                "ta": settings.tts_voice_tamil,
                "hi": settings.tts_voice_hindi,
                "ur": settings.tts_voice_urdu,
            },
            executable=settings.piper_executable,
            timeout_seconds=settings.piper_timeout_seconds,
        )
    return UnavailableTextToSpeechProvider(settings.tts_provider)
