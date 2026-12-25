"""Provider interfaces that keep API and orchestration code engine-agnostic."""

from pathlib import Path
from typing import Protocol

from app.voice.models import SynthesizedAudio, Transcription


class SpeechToTextProvider(Protocol):
    async def transcribe(self, audio_path: Path) -> Transcription: ...

    def status(self) -> dict[str, object]: ...


class TextToSpeechProvider(Protocol):
    async def synthesize(
        self,
        text: str,
        *,
        language: str | None = None,
        voice: str | None = None,
    ) -> SynthesizedAudio: ...

    def status(self) -> dict[str, object]: ...
