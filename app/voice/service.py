"""Voice orchestration that delegates commands to the existing chat pipeline."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import logging
from uuid import UUID

from app.models.chat import ChatResponse
from app.voice.audio import AudioProcessingService
from app.voice.errors import (
    NoSpeechDetectedError,
    UnsupportedSpeechLanguageError,
    VoiceCommandTooLongError,
    VoiceProviderUnavailableError,
    VoiceSynthesisError,
    VoiceSynthesisUnavailableError,
)
from app.voice.language import detect_response_language
from app.voice.models import SUPPORTED_LANGUAGES, SynthesizedAudio, Transcription
from app.voice.protocols import SpeechToTextProvider, TextToSpeechProvider


logger = logging.getLogger(__name__)


ChatHandler = Callable[[str, UUID | None], Awaitable[ChatResponse]]


@dataclass(frozen=True, slots=True)
class VoiceCommandResult:
    transcription: Transcription
    chat_response: ChatResponse
    audio: SynthesizedAudio | None
    tts_status: str
    tts_message: str | None
    tts_language: str | None


class VoiceOrchestrator:
    def __init__(
        self,
        audio: AudioProcessingService,
        stt: SpeechToTextProvider,
        tts: TextToSpeechProvider,
        *,
        max_transcript_chars: int,
        max_upload_mb: int,
        max_audio_seconds: int,
    ) -> None:
        self.audio = audio
        self.stt = stt
        self.tts = tts
        self.max_transcript_chars = max_transcript_chars
        self.max_upload_mb = max_upload_mb
        self.max_audio_seconds = max_audio_seconds

    async def transcribe(
        self, content: bytes, content_type: str | None
    ) -> Transcription:
        audio_path = await asyncio.to_thread(
            self.audio.stage, content, content_type
        )
        try:
            transcription = await self.stt.transcribe(audio_path)
        finally:
            await asyncio.to_thread(self.audio.cleanup, audio_path)
        if not transcription.text.strip():
            raise NoSpeechDetectedError("No speech was detected in the audio.")
        if transcription.language not in SUPPORTED_LANGUAGES:
            raise UnsupportedSpeechLanguageError(transcription.language)
        return transcription

    async def speak(
        self,
        text: str,
        *,
        language: str | None = None,
        voice: str | None = None,
    ) -> SynthesizedAudio:
        return await self.tts.synthesize(
            text,
            language=language,
            voice=voice,
        )

    async def command(
        self,
        content: bytes,
        content_type: str | None,
        *,
        session_id: UUID | None,
        include_audio: bool,
        chat_handler: ChatHandler,
    ) -> VoiceCommandResult:
        transcription = await self.transcribe(content, content_type)
        if len(transcription.text) > self.max_transcript_chars:
            raise VoiceCommandTooLongError(
                "The transcription is too long to send to chat."
            )

        chat_response = await chat_handler(transcription.text, session_id)
        if not include_audio:
            return VoiceCommandResult(
                transcription=transcription,
                chat_response=chat_response,
                audio=None,
                tts_status="not_requested",
                tts_message=None,
                tts_language=None,
            )

        response_language = detect_response_language(
            chat_response.response,
            fallback=transcription.language,
        )
        try:
            audio = await self.speak(
                chat_response.response,
                language=response_language,
            )
        except VoiceSynthesisUnavailableError as exc:
            return VoiceCommandResult(
                transcription=transcription,
                chat_response=chat_response,
                audio=None,
                tts_status="unavailable",
                tts_message=str(exc),
                tts_language=response_language,
            )
        except VoiceProviderUnavailableError:
            logger.warning("Piper is unavailable for voice command response")
            return VoiceCommandResult(
                transcription=transcription,
                chat_response=chat_response,
                audio=None,
                tts_status="unavailable",
                tts_message="The local speech synthesis engine is unavailable.",
                tts_language=response_language,
            )
        except VoiceSynthesisError:
            logger.exception("Could not synthesize voice command response")
            return VoiceCommandResult(
                transcription=transcription,
                chat_response=chat_response,
                audio=None,
                tts_status="unavailable",
                tts_message="Local speech synthesis failed.",
                tts_language=response_language,
            )

        return VoiceCommandResult(
            transcription=transcription,
            chat_response=chat_response,
            audio=audio,
            tts_status="generated",
            tts_message=None,
            tts_language=audio.language,
        )

    def status(self) -> dict[str, object]:
        return {
            "stt": self.stt.status(),
            "tts": self.tts.status(),
            "supported_languages": SUPPORTED_LANGUAGES,
            "max_upload_mb": self.max_upload_mb,
            "max_audio_seconds": self.max_audio_seconds,
        }
