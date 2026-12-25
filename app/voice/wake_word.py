"""Local openWakeWord model management and inference."""

import asyncio
import importlib.util
import math
from pathlib import Path
import tempfile
import threading
from typing import Any

import httpx

MODEL_NAME = "hey_jarvis_v0.1"
FRAME_SAMPLE_COUNT = 1_280
MODEL_FILES = (
    f"{MODEL_NAME}.onnx",
    "embedding_model.onnx",
    "melspectrogram.onnx",
)
MODEL_LICENSE = "CC BY-NC-SA 4.0 (non-commercial use only)"


class WakeWordUnavailableError(RuntimeError):
    """Raised when the optional local wake-word model cannot be used."""


class WakeWordService:
    def __init__(self, model_dir: Path) -> None:
        self.model_dir = model_dir
        self._model: Any | None = None
        self._model_lock = threading.RLock()
        self._validated_signature: tuple[tuple[str, int, int], ...] | None = None
        self._validation_error: str | None = None
        self._listener_lock = asyncio.Lock()

    def status(self) -> dict[str, object]:
        installed = importlib.util.find_spec("openwakeword") is not None
        missing_files = [
            filename
            for filename in MODEL_FILES
            if not (self.model_dir / filename).is_file()
        ]
        validation_error = None
        model_installed = False
        if installed and not missing_files:
            try:
                self._get_validated_model()
                model_installed = True
            except WakeWordUnavailableError as exc:
                validation_error = str(exc)
        elif not installed:
            validation_error = "The openWakeWord runtime is not installed."

        return {
            "provider_installed": installed,
            "model_installed": model_installed,
            "model_loaded": model_installed and self._model is not None,
            "missing_files": missing_files,
            "model_validation_error": validation_error,
            "license": MODEL_LICENSE,
        }

    async def install_model(self) -> None:
        if importlib.util.find_spec("openwakeword") is None:
            raise WakeWordUnavailableError(
                "Install the openWakeWord package before downloading its model."
            )
        await asyncio.to_thread(self._download_model)
        status = await asyncio.to_thread(self.status)
        if status["model_installed"] is not True:
            raise WakeWordUnavailableError(
                str(
                    status["model_validation_error"]
                    or "The downloaded wake-word model failed validation."
                )
            )

    def _download_model(self) -> None:
        try:
            import openwakeword

            self.model_dir.mkdir(parents=True, exist_ok=True)
            asset_urls = (
                openwakeword.MODELS["hey_jarvis"]["download_url"].replace(
                    ".tflite", ".onnx"
                ),
                openwakeword.FEATURE_MODELS["embedding"]["download_url"].replace(
                    ".tflite", ".onnx"
                ),
                openwakeword.FEATURE_MODELS["melspectrogram"]["download_url"].replace(
                    ".tflite", ".onnx"
                ),
            )
            with httpx.Client(timeout=120.0, follow_redirects=True) as client:
                for url in asset_urls:
                    filename = url.rsplit("/", maxsplit=1)[-1]
                    temporary_path: Path | None = None
                    try:
                        with client.stream("GET", url) as response:
                            response.raise_for_status()
                            with tempfile.NamedTemporaryFile(
                                mode="wb",
                                dir=self.model_dir,
                                prefix=f".{filename}.",
                                suffix=".part",
                                delete=False,
                            ) as temporary_file:
                                temporary_path = Path(temporary_file.name)
                                for chunk in response.iter_bytes():
                                    temporary_file.write(chunk)
                        temporary_path.replace(self.model_dir / filename)
                    finally:
                        if temporary_path is not None and temporary_path.exists():
                            temporary_path.unlink()
        except (httpx.HTTPError, OSError) as exc:
            raise WakeWordUnavailableError(
                f"The local wake-word model download failed ({type(exc).__name__})."
            ) from exc

    async def acquire_listener(self) -> bool:
        if self._listener_lock.locked():
            return False
        await self._listener_lock.acquire()
        return True

    def release_listener(self) -> None:
        if self._listener_lock.locked():
            self._listener_lock.release()

    def predict(self, pcm_frame: bytes, threshold: float) -> float:
        model = self._get_validated_model()
        try:
            import numpy as np

            samples = np.frombuffer(pcm_frame, dtype=np.int16)
            return self._run_inference(model, samples, threshold)
        except WakeWordUnavailableError:
            with self._model_lock:
                self._model = None
                self._validated_signature = None
            raise
        except (TypeError, ValueError, OverflowError) as exc:
            raise WakeWordUnavailableError(
                "Local wake-word inference failed."
            ) from exc

    def _get_validated_model(self) -> Any:
        signature = self._asset_signature()
        if signature is None:
            with self._model_lock:
                self._model = None
                self._validated_signature = None
                self._validation_error = None
            raise WakeWordUnavailableError(
                "The local wake-word model files are incomplete."
            )

        with self._model_lock:
            if signature != self._validated_signature:
                self._model = None
                self._validation_error = None
                try:
                    model = self._load_model()
                    import numpy as np

                    self._run_inference(
                        model,
                        np.zeros(FRAME_SAMPLE_COUNT, dtype=np.int16),
                        0.5,
                    )
                except WakeWordUnavailableError as exc:
                    self._validation_error = str(exc)
                    self._validated_signature = signature
                    raise
                self._model = model
                self._validated_signature = signature

            if self._validation_error is not None:
                raise WakeWordUnavailableError(self._validation_error)
            if self._model is None:
                raise WakeWordUnavailableError(
                    "The local wake-word model could not be validated."
                )
            return self._model

    def _asset_signature(self) -> tuple[tuple[str, int, int], ...] | None:
        signature: list[tuple[str, int, int]] = []
        for filename in MODEL_FILES:
            try:
                file_stat = (self.model_dir / filename).stat()
            except FileNotFoundError:
                return None
            except OSError as exc:
                raise WakeWordUnavailableError(
                    "The local wake-word model files could not be inspected."
                ) from exc
            if not (self.model_dir / filename).is_file():
                return None
            signature.append((filename, file_stat.st_size, file_stat.st_mtime_ns))
        return tuple(signature)

    @staticmethod
    def _run_inference(model: Any, samples: Any, threshold: float) -> float:
        try:
            prediction = model.predict(
                samples,
                patience={MODEL_NAME: 2},
                threshold={MODEL_NAME: threshold},
                debounce_time=2.0,
            )
            if MODEL_NAME not in prediction:
                raise ValueError("Expected wake-word score was not returned.")
            score = float(prediction[MODEL_NAME])
            if not math.isfinite(score) or not 0.0 <= score <= 1.0:
                raise ValueError("Wake-word score is outside its valid range.")
            return score
        except Exception as exc:
            raise WakeWordUnavailableError(
                "Local wake-word inference failed."
            ) from exc

    def _load_model(self) -> Any:
        missing_files = [
            filename
            for filename in MODEL_FILES
            if not (self.model_dir / filename).is_file()
        ]
        if missing_files:
            raise WakeWordUnavailableError(
                "Install a compatible, legally licensed Hey JARVIS ONNX "
                "model set before enabling wake word."
            )
        try:
            from openwakeword.model import Model

            return Model(
                wakeword_models=[
                    str(self.model_dir / f"{MODEL_NAME}.onnx")
                ],
                inference_framework="onnx",
                embedding_model_path=str(self.model_dir / "embedding_model.onnx"),
                melspec_model_path=str(self.model_dir / "melspectrogram.onnx"),
            )
        except Exception as exc:
            raise WakeWordUnavailableError(
                "The local wake-word model could not be loaded."
            ) from exc
