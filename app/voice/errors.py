"""Errors raised by voice input and output services."""


class VoiceError(Exception):
    """Base class for expected voice-service failures."""


class AudioValidationError(VoiceError):
    """Raised when an uploaded audio file is invalid or unsupported."""


class AudioTooLargeError(AudioValidationError):
    """Raised when audio exceeds configured size or duration limits."""


class NoSpeechDetectedError(VoiceError):
    """Raised when a valid recording contains no detectable speech."""


class VoiceCommandTooLongError(VoiceError):
    """Raised when a transcription exceeds the existing chat message limit."""


class UnsupportedSpeechLanguageError(VoiceError):
    """Raised when recognition detects a language JARVIS voice does not support."""

    def __init__(self, language: str) -> None:
        self.language = language
        super().__init__(f"Detected unsupported language: {language}")


class VoiceProviderUnavailableError(VoiceError):
    """Raised when a local model or provider cannot be loaded."""


class LocalSpeechModelUnavailableError(VoiceProviderUnavailableError):
    """Raised when offline speech recognition has no usable local model."""


class ExternalPiperUnavailableError(VoiceProviderUnavailableError):
    """Raised when the optional external Piper executable is unavailable."""


class VoiceProcessingError(VoiceError):
    """Raised when valid audio fails during speech recognition."""


class VoiceSynthesisUnavailableError(VoiceError):
    """Raised when the requested language or Piper voice is unavailable."""

    def __init__(self, message: str, *, unsupported_language: bool = False) -> None:
        self.unsupported_language = unsupported_language
        super().__init__(message)


class VoiceSynthesisError(VoiceError):
    """Raised when the local TTS engine cannot generate audio."""
