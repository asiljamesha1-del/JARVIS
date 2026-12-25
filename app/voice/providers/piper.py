"""Optional external Piper CLI speech synthesis provider.

Decouples Piper (GPL-3.0-or-later) from the JARVIS process so it can be
installed separately by the user and invoked via ``JARVIS_PIPER_EXECUTABLE``.
"""

from __future__ import annotations

import asyncio
from io import BytesIO
import logging
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import wave

from app.voice.errors import (
    ExternalPiperUnavailableError,
    VoiceSynthesisError,
    VoiceSynthesisUnavailableError,
)
from app.voice.language import detect_response_language
from app.voice.models import SUPPORTED_LANGUAGES, SynthesizedAudio, normalize_language


logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT_SECONDS = 30.0
_NOT_INSTALLED_MESSAGE = (
    "Piper TTS is not installed or configured. "
    "Install Piper separately and set JARVIS_PIPER_EXECUTABLE."
)
_INVALID_EXECUTABLE_MESSAGE = (
    "The configured Piper executable path is invalid."
)


class PiperProvider:
    def __init__(
        self,
        *,
        voice_dir: Path,
        voices: dict[str, str],
        executable: Path | None = None,
        timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("Piper execution timeout must be positive.")
        self.voice_dir = voice_dir
        self.voices = {
            language: voice.strip()
            for language, voice in voices.items()
            if voice.strip()
        }
        self.executable = executable
        self.timeout_seconds = timeout_seconds
        self._voice_locks = {
            voice: threading.Lock() for voice in self.voices.values()
        }

    async def synthesize(
        self,
        text: str,
        *,
        language: str | None = None,
        voice: str | None = None,
    ) -> SynthesizedAudio:
        selected_language, selected_voice = self._select_voice(text, language, voice)
        return await asyncio.to_thread(
            self._synthesize, text, selected_language, selected_voice
        )

    def status(self) -> dict[str, object]:
        executable_path, _ = self._validate_executable()
        engine_installed = executable_path is not None
        language_status = {
            language: {
                "voice": voice,
                "configured": bool(voice),
                "available": self._voice_files_exist(voice),
                "loaded": False,
            }
            for language, voice in self.voices.items()
        }
        return {
            "provider": "piper",
            "mode": "external",
            "executable_configured": self.executable is not None,
            "engine_installed": engine_installed,
            "available": engine_installed,
            "languages": language_status,
            "supported_languages": list(SUPPORTED_LANGUAGES),
        }

    def _validate_executable(self) -> tuple[Path | None, str | None]:
        if self.executable is None:
            return None, _NOT_INSTALLED_MESSAGE
        raw = str(self.executable)
        if not raw.strip() or "\x00" in raw:
            return None, _INVALID_EXECUTABLE_MESSAGE
        try:
            resolved = self.executable.resolve(strict=False)
        except (OSError, ValueError):
            return None, _INVALID_EXECUTABLE_MESSAGE
        if os.name == "nt" and resolved.suffix.casefold() != ".exe":
            return None, _INVALID_EXECUTABLE_MESSAGE
        if not resolved.exists():
            return None, _NOT_INSTALLED_MESSAGE
        if not resolved.is_file():
            return None, _INVALID_EXECUTABLE_MESSAGE
        return resolved, None

    def _select_voice(
        self,
        text: str,
        language: str | None,
        voice: str | None,
    ) -> tuple[str, str]:
        requested_language = (
            normalize_language(language) if language is not None else None
        )
        if voice is not None:
            configured_language = next(
                (
                    code
                    for code, configured_voice in self.voices.items()
                    if configured_voice == voice
                ),
                None,
            )
            if configured_language is None:
                raise VoiceSynthesisUnavailableError(
                    "The requested Piper voice is not configured."
                )
            if (
                requested_language is not None
                and requested_language != configured_language
            ):
                raise VoiceSynthesisUnavailableError(
                    "The requested voice does not match the selected language."
                )
            requested_language = configured_language

        selected_language = requested_language or detect_response_language(text)
        if selected_language not in SUPPORTED_LANGUAGES:
            raise VoiceSynthesisUnavailableError(
                "No matching voice is available for the detected language.",
                unsupported_language=True,
            )
        selected_voice = self.voices.get(selected_language)
        if selected_voice is None:
            raise VoiceSynthesisUnavailableError(
                f"No Piper voice is configured for {SUPPORTED_LANGUAGES[selected_language]}."
            )
        if not self._voice_files_exist(selected_voice):
            raise VoiceSynthesisUnavailableError(
                f"The configured Piper voice for {SUPPORTED_LANGUAGES[selected_language]} "
                "has not been installed."
            )
        return selected_language, selected_voice

    def _synthesize(
        self, text: str, language: str, voice_name: str
    ) -> SynthesizedAudio:
        executable_path, error_message = self._validate_executable()
        if executable_path is None:
            raise ExternalPiperUnavailableError(
                error_message or _NOT_INSTALLED_MESSAGE
            )

        voice_path = self._voice_path(voice_name)
        config_path = Path(f"{voice_path}.json")
        if not self._is_contained_file(voice_path) or not self._is_contained_file(
            config_path
        ):
            raise VoiceSynthesisUnavailableError(
                f"The configured Piper voice for {SUPPORTED_LANGUAGES[language]} "
                "has not been installed."
            )

        resolved_voice = voice_path.resolve(strict=True)
        resolved_config = config_path.resolve(strict=True)
        voice_lock = self._voice_locks.setdefault(voice_name, threading.Lock())
        output_path: Path | None = None
        try:
            with voice_lock:
                with tempfile.NamedTemporaryFile(
                    suffix=".wav", delete=False
                ) as temp_file:
                    output_path = Path(temp_file.name)

                command = [
                    str(executable_path),
                    "--model",
                    str(resolved_voice),
                    "--config",
                    str(resolved_config),
                    "--output_file",
                    str(output_path),
                ]
                completed = subprocess.run(
                    command,
                    input=text.encode("utf-8"),
                    capture_output=True,
                    timeout=self.timeout_seconds,
                    shell=False,
                    check=False,
                )
                if completed.returncode != 0:
                    logger.error(
                        "External Piper process exited with code %s",
                        completed.returncode,
                    )
                    raise VoiceSynthesisError(
                        "Local speech synthesis failed."
                    )

                content = output_path.read_bytes()
                if not content:
                    raise VoiceSynthesisError(
                        "Piper generated an empty audio file."
                    )
                with wave.open(BytesIO(content), "rb") as generated_audio:
                    if generated_audio.getnframes() < 1:
                        raise VoiceSynthesisError(
                            "Piper did not generate speech for the requested text."
                        )
        except ExternalPiperUnavailableError:
            raise
        except VoiceSynthesisError:
            raise
        except subprocess.TimeoutExpired as exc:
            logger.error("External Piper process timed out")
            raise VoiceSynthesisError(
                "Local speech synthesis timed out."
            ) from exc
        except OSError as exc:
            logger.error(
                "Could not execute external Piper process (%s)",
                type(exc).__name__,
            )
            raise ExternalPiperUnavailableError(
                "The external Piper speech engine could not be started."
            ) from exc
        except wave.Error as exc:
            logger.error("External Piper produced invalid WAV output")
            raise VoiceSynthesisError(
                "Local speech synthesis produced invalid audio."
            ) from exc
        finally:
            if output_path is not None:
                try:
                    output_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove temporary Piper output file")

        return SynthesizedAudio(
            content=content,
            language=language,
            voice=voice_name,
        )

    def _voice_path(self, voice_name: str) -> Path:
        if (
            not voice_name
            or "\x00" in voice_name
            or Path(voice_name).name != voice_name
            or voice_name in {".", ".."}
        ):
            raise VoiceSynthesisUnavailableError(
                "The configured Piper voice name is invalid."
            )
        return self.voice_dir / f"{voice_name}.onnx"

    def _is_contained_file(self, candidate: Path) -> bool:
        try:
            root = self.voice_dir.resolve(strict=False)
            resolved = candidate.resolve(strict=False)
            resolved.relative_to(root)
            return resolved.is_file()
        except (OSError, ValueError):
            return False

    def _voice_files_exist(self, voice_name: str) -> bool:
        if (
            not voice_name
            or "\x00" in voice_name
            or Path(voice_name).name != voice_name
            or voice_name in {".", ".."}
        ):
            return False
        model_path = self._voice_path(voice_name)
        config_path = Path(f"{model_path}.json")
        return self._is_contained_file(model_path) and self._is_contained_file(
            config_path
        )
