"""Request and response models for voice endpoints."""

from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class VoiceTranscriptionResponse(BaseModel):
    text: str
    language: str
    language_name: str
    confidence: float | None
    duration_seconds: float | None


class VoiceSpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=12_000)
    language: str | None = Field(default=None, max_length=32)
    voice: str | None = Field(default=None, max_length=100)

    @field_validator("text")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("text must contain non-whitespace characters")
        return normalized

    @field_validator("language", "voice")
    @classmethod
    def normalize_optional_value(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class VoiceCommandResponse(BaseModel):
    transcription: VoiceTranscriptionResponse
    assistant: str
    response: str
    session_id: UUID
    tts_status: str
    tts_message: str | None
    tts_language: str | None
    audio_base64: str | None
    audio_content_type: str | None
