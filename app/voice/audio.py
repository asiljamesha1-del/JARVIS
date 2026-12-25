"""Validation and temporary staging for uploaded audio."""

from io import BytesIO
import logging
from pathlib import Path
import tempfile

from app.voice.errors import (
    AudioTooLargeError,
    AudioValidationError,
    VoiceProviderUnavailableError,
)


logger = logging.getLogger(__name__)

_MIME_FORMATS = {
    "audio/aac": "aac",
    "audio/flac": "flac",
    "audio/mp3": "mp3",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/wave": "wav",
    "audio/webm": "webm",
    "audio/x-flac": "flac",
    "audio/x-m4a": "m4a",
    "audio/x-wav": "wav",
    "audio/vnd.wave": "wav",
}


class AudioProcessingService:
    def __init__(
        self,
        *,
        max_upload_bytes: int,
        max_duration_seconds: int,
    ) -> None:
        self.max_upload_bytes = max_upload_bytes
        self.max_duration_seconds = max_duration_seconds

    def stage(self, content: bytes, content_type: str | None) -> Path:
        if not content:
            raise AudioValidationError("The uploaded audio file is empty.")
        if len(content) > self.max_upload_bytes:
            raise AudioTooLargeError("The audio file exceeds the upload limit.")

        audio_format = _detect_format(content)
        normalized_type = (content_type or "").split(";", maxsplit=1)[0].strip().lower()
        if normalized_type not in _MIME_FORMATS and normalized_type != "application/octet-stream":
            raise AudioValidationError("The uploaded media type is not supported.")
        expected_format = _MIME_FORMATS.get(normalized_type)
        if expected_format is not None and expected_format != audio_format:
            raise AudioValidationError(
                "The uploaded media type does not match the audio content."
            )

        duration = self._inspect_audio(content)
        if duration > self.max_duration_seconds:
            raise AudioTooLargeError("The audio recording exceeds the duration limit.")

        try:
            with tempfile.NamedTemporaryFile(
                suffix=f".{audio_format}", delete=False
            ) as audio_file:
                audio_file.write(content)
                return Path(audio_file.name)
        except OSError as exc:
            logger.exception("Could not stage uploaded audio")
            raise VoiceProviderUnavailableError(
                "Temporary audio storage is unavailable."
            ) from exc

    def cleanup(self, audio_path: Path) -> None:
        try:
            audio_path.unlink(missing_ok=True)
        except OSError:
            logger.exception("Could not remove temporary audio file")

    def _inspect_audio(self, content: bytes) -> float:
        try:
            import av
        except ImportError as exc:
            raise VoiceProviderUnavailableError(
                "The local audio decoder is not installed."
            ) from exc

        try:
            with av.open(BytesIO(content)) as container:
                audio_streams = list(container.streams.audio)
                if not audio_streams:
                    raise AudioValidationError(
                        "The uploaded file does not contain an audio stream."
                    )
                if container.duration is not None:
                    duration = container.duration / av.time_base
                else:
                    stream = audio_streams[0]
                    duration = (
                        float(stream.duration * stream.time_base)
                        if stream.duration is not None
                        and stream.time_base is not None
                        else 0.0
                    )
                if duration <= 0:
                    raise AudioValidationError(
                        "The uploaded audio has no measurable duration."
                    )
                return float(duration)
        except AudioValidationError:
            raise
        except Exception as exc:
            logger.info("Uploaded audio could not be decoded", exc_info=True)
            raise AudioValidationError(
                "The uploaded audio is malformed or corrupted."
            ) from exc


def _detect_format(content: bytes) -> str:
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WAVE":
        return "wav"
    if content.startswith(b"fLaC"):
        return "flac"
    if content.startswith(b"OggS"):
        return "ogg"
    if content.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if len(content) >= 8 and content[4:8] == b"ftyp":
        return "m4a"
    if (
        len(content) >= 2
        and content[0] == 0xFF
        and content[1] & 0xF6 == 0xF0
    ):
        return "aac"
    if content.startswith(b"ID3") or (
        len(content) >= 2
        and content[0] == 0xFF
        and content[1] & 0xE0 == 0xE0
    ):
        return "mp3"
    raise AudioValidationError("The uploaded file is not a supported audio format.")
