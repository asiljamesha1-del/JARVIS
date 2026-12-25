"""Mock-based tests for local wake-word API transport and controls."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import numpy as np

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings
from app.main import create_app
from app.services.database_service import SQLiteConversationDatabase
from app.voice.wake_word import MODEL_FILES, WakeWordService


class FakeWakeWordService(WakeWordService):
    def __init__(self, model_dir: Path) -> None:
        super().__init__(model_dir)
        self.active = False
        self.frames: list[bytes] = []
        self.installed = AsyncMock()

    def status(self) -> dict[str, object]:
        return {
            "provider_installed": True,
            "model_installed": True,
            "model_loaded": False,
            "missing_files": [],
            "model_validation_error": None,
            "license": "CC BY-NC-SA 4.0 (non-commercial use only)",
        }

    async def install_model(self) -> None:
        await self.installed()

    async def acquire_listener(self) -> bool:
        if self.active:
            return False
        self.active = True
        return True

    def release_listener(self) -> None:
        self.active = False

    def predict(self, pcm_frame: bytes, threshold: float) -> float:
        self.frames.append(pcm_frame)
        return 0.8 if len(self.frames) == 2 and threshold <= 0.8 else 0.0


class WakeWordApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "wake.sqlite3"
        self.settings = Settings(
            database_path=self.database_path,
            ollama_url="http://127.0.0.1:11434/api/chat",
            ollama_model="qwen3:1.7b",
            ollama_timeout_seconds=10,
            history_limit=20,
            history_char_limit=16_000,
            timezone_name="Asia/Kolkata",
            auto_reminders_enabled=False,
            reminder_poll_interval_seconds=3_600,
        )
        self.wake_service = FakeWakeWordService(
            Path(self.temporary_directory.name) / "models"
        )
        self.client = TestClient(
            create_app(
                database=SQLiteConversationDatabase(self.database_path),
                settings=self.settings,
                notification_provider=Mock(),
                wake_word_service=self.wake_service,
            )
        )
        self.client.__enter__()
        self.addCleanup(self.temporary_directory.cleanup)
        self.addCleanup(self.client.__exit__, None, None, None)

    def test_wake_status_and_explicit_model_download_route(self) -> None:
        status = self.client.get("/api/voice/wake/status")
        self.assertEqual(status.status_code, 200)
        self.assertTrue(status.json()["model_installed"])
        self.assertIn("NON-COMMERCIAL", status.json()["license"].upper())

        downloaded = self.client.post("/api/voice/wake/model")
        self.assertEqual(downloaded.status_code, 202)
        self.wake_service.installed.assert_awaited_once()

    def test_websocket_detects_only_after_valid_local_pcm_frames(self) -> None:
        with self.client.websocket_connect(
            "/api/voice/wake/listen?threshold=0.5",
            headers={"origin": "http://127.0.0.1:5173"},
        ) as socket:
            self.assertEqual(socket.receive_json(), {"type": "listening"})
            socket.send_bytes(b"\x00\x00" * 1_280)
            socket.send_bytes(b"\x00\x00" * 1_280)
            event = socket.receive_json()
            self.assertEqual(event["type"], "wake_detected")
            self.assertEqual(event["score"], 0.8)
        self.assertEqual(len(self.wake_service.frames), 2)
        self.assertFalse(self.wake_service.active)

    def test_websocket_rejects_untrusted_origins(self) -> None:
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect(
                "/api/voice/wake/listen",
                headers={"origin": "https://untrusted.example"},
            ):
                pass
        self.assertFalse(self.wake_service.active)

    def test_model_manager_reports_missing_assets_without_loading(self) -> None:
        service = WakeWordService(Path(self.temporary_directory.name) / "missing")

        status = service.status()

        self.assertFalse(status["model_installed"])
        self.assertFalse(status["model_loaded"])
        self.assertEqual(len(status["missing_files"]), 3)

    def test_model_status_requires_load_and_valid_pcm_inference(self) -> None:
        model_dir = Path(self.temporary_directory.name) / "models"
        model_dir.mkdir()
        for filename in MODEL_FILES:
            (model_dir / filename).write_bytes(b"mock model asset")
        service = WakeWordService(model_dir)
        model = Mock()
        model.predict.return_value = {"hey_jarvis_v0.1": 0.0}

        with patch("openwakeword.model.Model", return_value=model):
            status = service.status()

        self.assertTrue(status["model_installed"])
        self.assertTrue(status["model_loaded"])
        self.assertIsNone(status["model_validation_error"])
        sample = model.predict.call_args.args[0]
        self.assertEqual(sample.dtype, np.int16)
        self.assertEqual(sample.shape, (1_280,))

    def test_model_status_rejects_inference_errors(self) -> None:
        model_dir = Path(self.temporary_directory.name) / "models"
        model_dir.mkdir()
        for filename in MODEL_FILES:
            (model_dir / filename).write_bytes(b"mock model asset")
        service = WakeWordService(model_dir)
        model = Mock()
        model.predict.return_value = {}

        with patch("openwakeword.model.Model", return_value=model):
            status = service.status()
            self.assertFalse(status["model_installed"])
            self.assertFalse(status["model_loaded"])
            self.assertEqual(
                status["model_validation_error"],
                "Local wake-word inference failed.",
            )

            (model_dir / MODEL_FILES[0]).write_bytes(b"changed mock model asset")
            model.predict.side_effect = RuntimeError("invalid ONNX graph")
            status = service.status()

        self.assertFalse(status["model_installed"])
        self.assertFalse(status["model_loaded"])
        self.assertEqual(
            status["model_validation_error"],
            "Local wake-word inference failed.",
        )
        self.assertEqual(model.predict.call_count, 2)

    def test_model_status_revalidates_when_assets_change(self) -> None:
        model_dir = Path(self.temporary_directory.name) / "models"
        model_dir.mkdir()
        for filename in MODEL_FILES:
            (model_dir / filename).write_bytes(b"mock model asset")
        service = WakeWordService(model_dir)
        model = Mock()
        model.predict.return_value = {"hey_jarvis_v0.1": 0.0}

        with patch.object(service, "_load_model", return_value=model) as load_model:
            self.assertTrue(service.status()["model_installed"])
            self.assertTrue(service.status()["model_installed"])
            (model_dir / MODEL_FILES[0]).write_bytes(b"changed mock model asset")
            self.assertTrue(service.status()["model_installed"])

        self.assertEqual(load_model.call_count, 2)
        self.assertEqual(model.predict.call_count, 2)

    def test_inference_uses_configured_threshold_and_two_frame_patience(self) -> None:
        model_dir = Path(self.temporary_directory.name) / "models"
        model_dir.mkdir()
        for filename in MODEL_FILES:
            (model_dir / filename).write_bytes(b"mock model asset")
        service = WakeWordService(model_dir)
        model = Mock()
        model.predict.side_effect = [
            {"hey_jarvis_v0.1": 0.0},
            {"hey_jarvis_v0.1": 0.0},
        ]
        samples = np.zeros(1_280, dtype=np.int16)

        with patch.object(service, "_load_model", return_value=model):
            with patch("numpy.frombuffer", return_value=samples):
                score = service.predict(b"\x00\x00" * 1_280, 0.65)

        self.assertEqual(score, 0.0)
        self.assertEqual(model.predict.call_count, 2)
        self.assertEqual(
            model.predict.call_args_list[1].kwargs,
            {
                "patience": {"hey_jarvis_v0.1": 2},
                "threshold": {"hey_jarvis_v0.1": 0.65},
                "debounce_time": 2.0,
            },
        )


if __name__ == "__main__":
    unittest.main()
