"""Lazy-loaded faster-whisper speech recognition provider."""

from __future__ import annotations

import asyncio
import gc
import importlib.util
import logging
from pathlib import Path
import threading
from types import ModuleType
from typing import TYPE_CHECKING, Protocol

from app.voice.errors import (
    LocalSpeechModelUnavailableError,
    NoSpeechDetectedError,
    UnsupportedSpeechLanguageError,
    VoiceProcessingError,
    VoiceProviderUnavailableError,
)
from app.voice.models import SUPPORTED_LANGUAGES, Transcription


logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from faster_whisper import WhisperModel


_KNOWN_FASTER_WHISPER_REPOS: dict[str, str] = {
    "tiny.en": "Systran/faster-whisper-tiny.en",
    "tiny": "Systran/faster-whisper-tiny",
    "base.en": "Systran/faster-whisper-base.en",
    "base": "Systran/faster-whisper-base",
    "small.en": "Systran/faster-whisper-small.en",
    "small": "Systran/faster-whisper-small",
    "medium.en": "Systran/faster-whisper-medium.en",
    "medium": "Systran/faster-whisper-medium",
    "large-v1": "Systran/faster-whisper-large-v1",
    "large-v2": "Systran/faster-whisper-large-v2",
    "large-v3": "Systran/faster-whisper-large-v3",
    "large": "Systran/faster-whisper-large-v3",
    "distil-large-v2": "Systran/faster-distil-whisper-large-v2",
    "distil-medium.en": "Systran/faster-distil-whisper-medium.en",
    "distil-small.en": "Systran/faster-distil-whisper-small.en",
    "distil-large-v3": "Systran/faster-distil-whisper-large-v3",
    "distil-large-v3.5": "distil-whisper/distil-large-v3.5-ct2",
    "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
}


class _TranscriptionSegment(Protocol):
    text: str


class _TranscriptionInfo(Protocol):
    language: str
    language_probability: float
    duration: float | None


class FasterWhisperProvider:
    def __init__(
        self,
        *,
        model_name: str,
        local_files_only: bool = False,
        device: str,
        compute_type: str,
        model_cache_dir: Path,
        cpu_threads: int,
    ) -> None:
        if device not in {"auto", "cpu", "cuda"}:
            raise ValueError("STT device must be auto, cpu, or cuda.")
        if compute_type not in {"auto", "int8", "int8_float16", "float16", "float32"}:
            raise ValueError("Unsupported faster-whisper compute type.")
        self.model_name = model_name
        self.local_files_only = local_files_only
        self.requested_device = device
        self.requested_compute_type = compute_type
        self.model_cache_dir = model_cache_dir
        self.cpu_threads = cpu_threads
        self._model: WhisperModel | None = None
        self._active_device: str | None = None
        self._active_compute_type: str | None = None
        self._load_lock = threading.Lock()
        self._inference_lock = threading.Lock()

    async def transcribe(self, audio_path: Path) -> Transcription:
        return await asyncio.to_thread(self._transcribe, audio_path)

    def status(self) -> dict[str, object]:
        engine_installed = importlib.util.find_spec("faster_whisper") is not None
        return {
            "provider": "faster-whisper",
            "engine_installed": engine_installed,
            "available": engine_installed,
            "model": self.model_name,
            "model_loaded": self._model is not None,
            "requested_device": self.requested_device,
            "active_device": self._active_device,
            "compute_type": self._active_compute_type
            or self.requested_compute_type,
            "supported_languages": list(SUPPORTED_LANGUAGES),
        }

    def _transcribe(self, audio_path: Path) -> Transcription:
        try:
            with self._inference_lock:
                model = self._get_model()
                try:
                    recognized_segments, info = self._decode(
                        model, audio_path
                    )
                except RuntimeError as exc:
                    if not _is_cuda_runtime_error(exc):
                        raise
                    if self.requested_device != "auto":
                        raise VoiceProviderUnavailableError(
                            "The configured CUDA speech runtime is unavailable."
                        ) from exc
                    logger.warning(
                        "CUDA inference failed; retrying with CPU int8.",
                        exc_info=True,
                    )
                    model = None
                    model = self._load_cpu_model()
                    recognized_segments, info = self._decode(
                        model, audio_path
                    )
            text = " ".join(
                segment.text.strip()
                for segment in recognized_segments
                if segment.text.strip()
            ).strip()
            if not text:
                raise NoSpeechDetectedError("No speech was detected in the audio.")

            language = str(info.language).casefold()
            if language not in SUPPORTED_LANGUAGES:
                raise UnsupportedSpeechLanguageError(language)
            probability = getattr(info, "language_probability", None)
            duration = getattr(info, "duration", None)
            return Transcription(
                text=text,
                language=language,
                confidence=float(probability) if probability is not None else None,
                duration_seconds=float(duration) if duration is not None else None,
            )
        except (
            NoSpeechDetectedError,
            UnsupportedSpeechLanguageError,
            VoiceProviderUnavailableError,
        ):
            raise
        except Exception as exc:
            logger.exception("faster-whisper could not transcribe audio")
            raise VoiceProcessingError(
                "Speech recognition failed while processing the audio."
            ) from exc

    def _decode(
        self, model: WhisperModel, audio_path: Path
    ) -> tuple[list[_TranscriptionSegment], _TranscriptionInfo]:
        segments, info = model.transcribe(
            str(audio_path),
            beam_size=5,
            condition_on_previous_text=False,
            vad_filter=True,
        )
        return list(segments), info

    def _load_cpu_model(self) -> WhisperModel:
        with self._load_lock:
            self._model = None
            gc.collect()
            try:
                from faster_whisper import WhisperModel

                model = WhisperModel(
                    self.model_name,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(self.model_cache_dir),
                    local_files_only=self.local_files_only,
                    cpu_threads=self.cpu_threads,
                )
            except Exception as exc:
                logger.exception("Could not initialize faster-whisper on CPU")
                raise self._model_load_error() from exc
            self._model = model
            self._active_device = "cpu"
            self._active_compute_type = "int8"
            return model

    def _has_local_model(self) -> bool:
        """Check local disk for a matching model before importing heavy runtimes."""
        direct_path = Path(self.model_name)
        if direct_path.is_dir() and (direct_path / "model.bin").is_file():
            return True

        if not self.model_cache_dir.is_dir():
            return False

        if (self.model_cache_dir / "model.bin").is_file():
            return True

        repo_id = (
            self.model_name
            if "/" in self.model_name
            else _KNOWN_FASTER_WHISPER_REPOS.get(self.model_name)
        )
        if repo_id is None:
            return False

        snapshots_dir = (
            self.model_cache_dir
            / f"models--{repo_id.replace('/', '--')}"
            / "snapshots"
        )
        if not snapshots_dir.is_dir():
            return False

        try:
            for snapshot in snapshots_dir.iterdir():
                if snapshot.is_dir() and (snapshot / "model.bin").is_file():
                    return True
        except OSError:
            return False
        return False

    def _get_model(self) -> WhisperModel:
        if self._model is not None:
            return self._model
        with self._load_lock:
            if self._model is not None:
                return self._model
            if self.local_files_only and not self._has_local_model():
                raise self._model_load_error()
            try:
                import ctranslate2
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise VoiceProviderUnavailableError(
                    "The faster-whisper speech engine is not installed."
                ) from exc

            try:
                self.model_cache_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise VoiceProviderUnavailableError(
                    "The speech model cache is unavailable."
                ) from exc
            device = self._select_device(ctranslate2)
            compute_type = self._select_compute_type(device)
            try:
                model = WhisperModel(
                    self.model_name,
                    device=device,
                    compute_type=compute_type,
                    download_root=str(self.model_cache_dir),
                    local_files_only=self.local_files_only,
                    cpu_threads=self.cpu_threads,
                )
            except Exception as exc:
                if (
                    self.requested_device == "auto"
                    and device == "cuda"
                    and not _is_missing_model_error(exc)
                ):
                    logger.warning(
                        "Could not initialize faster-whisper on CUDA; "
                        "falling back to CPU int8.",
                        exc_info=True,
                    )
                    try:
                        model = WhisperModel(
                            self.model_name,
                            device="cpu",
                            compute_type="int8",
                            download_root=str(self.model_cache_dir),
                            local_files_only=self.local_files_only,
                            cpu_threads=self.cpu_threads,
                        )
                        device = "cpu"
                        compute_type = "int8"
                    except Exception as cpu_exc:
                        logger.exception(
                            "Could not initialize faster-whisper on CPU"
                        )
                        raise self._model_load_error() from cpu_exc
                else:
                    logger.exception("Could not initialize faster-whisper")
                    raise self._model_load_error() from exc
            self._model = model
            self._active_device = device
            self._active_compute_type = compute_type
            return model

    def _select_device(self, ctranslate2: ModuleType) -> str:
        if self.requested_device != "auto":
            if self.requested_device == "cuda":
                try:
                    if ctranslate2.get_cuda_device_count() < 1:
                        raise VoiceProviderUnavailableError(
                            "CUDA is not available to the speech engine."
                        )
                except VoiceProviderUnavailableError:
                    raise
                except Exception as exc:
                    raise VoiceProviderUnavailableError(
                        "CUDA is not available to the speech engine."
                    ) from exc
            return self.requested_device

        try:
            return (
                "cuda"
                if ctranslate2.get_cuda_device_count() > 0
                else "cpu"
            )
        except Exception:
            logger.info("CUDA libraries are unavailable; using CPU int8")
            return "cpu"

    def _select_compute_type(self, device: str) -> str:
        if self.requested_compute_type != "auto":
            return self.requested_compute_type
        return "int8_float16" if device == "cuda" else "int8"

    def _model_load_error(self) -> VoiceProviderUnavailableError:
        if self.local_files_only:
            return LocalSpeechModelUnavailableError(
                "The speech recognition model is unavailable in local-only "
                "mode. Install the configured model in the local cache."
            )
        return VoiceProviderUnavailableError(
            "The speech recognition model could not be loaded."
        )


def _is_cuda_runtime_error(error: RuntimeError) -> bool:
    message = str(error).casefold()
    return any(marker in message for marker in ("cuda", "cublas", "cudnn"))


def _is_missing_model_error(error: Exception) -> bool:
    return isinstance(error, FileNotFoundError) or (
        type(error).__name__ == "LocalEntryNotFoundError"
    )
