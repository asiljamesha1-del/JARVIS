"""Typed values shared by voice providers and the orchestration service."""

from dataclasses import dataclass


SUPPORTED_LANGUAGES: dict[str, str] = {
    "en": "English",
    "ta": "Tamil",
    "hi": "Hindi",
    "ur": "Urdu",
}

LANGUAGE_ALIASES: dict[str, str] = {
    "english": "en",
    "tamil": "ta",
    "hindi": "hi",
    "urdu": "ur",
}


@dataclass(frozen=True, slots=True)
class Transcription:
    text: str
    language: str
    confidence: float | None
    duration_seconds: float | None


@dataclass(frozen=True, slots=True)
class SynthesizedAudio:
    content: bytes
    language: str
    voice: str
    content_type: str = "audio/wav"


def normalize_language(language: str) -> str:
    normalized = language.strip().casefold().replace("_", "-")
    if normalized in LANGUAGE_ALIASES:
        return LANGUAGE_ALIASES[normalized]
    return normalized.split("-", maxsplit=1)[0]
