"""API tests for speech endpoints and existing chat/task integration."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import UUID
import wave
from io import BytesIO

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.models.task import TaskPriority
from app.models.task_intent import TaskAction, TaskIntent, TaskLanguage
from app.services.database_service import SQLiteConversationDatabase
from app.tasks.sqlite_repository import SQLiteTaskRepository
from app.voice.errors import (
    ExternalPiperUnavailableError,
    LocalSpeechModelUnavailableError,
    VoiceProviderUnavailableError,
)
from app.voice.models import SynthesizedAudio, Transcription


def make_wav() -> bytes:
    output = BytesIO()
    with wave.open(output, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(16_000)
        wav_file.writeframes(b"\x00\x00" * 16_000)
    return output.getvalue()


class FakeSTTProvider:
    def __init__(
        self,
        text: str = "Show my pending tasks.",
        language: str = "en",
        error: Exception | None = None,
    ) -> None:
        self.text = text
        self.language = language
        self.error = error

    async def transcribe(self, audio_path: Path) -> Transcription:
        if self.error is not None:
            raise self.error
        return Transcription(self.text, self.language, 0.97, 1.0)

    def status(self) -> dict[str, object]:
        return {"provider": "fake-stt", "available": True}


class FakeTTSProvider:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None, str | None]] = []
        self.error: Exception | None = None

    async def synthesize(
        self,
        text: str,
        *,
        language: str | None = None,
        voice: str | None = None,
    ) -> SynthesizedAudio:
        self.calls.append((text, language, voice))
        if self.error is not None:
            raise self.error
        return SynthesizedAudio(
            content=make_wav(),
            language=language or "en",
            voice=voice or "test-voice",
        )

    def status(self) -> dict[str, object]:
        return {"provider": "fake-tts", "available": True}


class VoiceApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "voice.sqlite3"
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
            voice_max_upload_mb=1,
        )
        self.stt = FakeSTTProvider()
        self.tts = FakeTTSProvider()
        self.client = TestClient(
            create_app(
                database=SQLiteConversationDatabase(self.database_path),
                settings=self.settings,
                task_repository=SQLiteTaskRepository(self.database_path),
                notification_provider=Mock(),
                speech_to_text_provider=self.stt,
                text_to_speech_provider=self.tts,
            )
        )
        self.client.__enter__()
        self.addCleanup(self.temporary_directory.cleanup)
        self.addCleanup(self.client.__exit__, None, None, None)
        self.chat_patch = patch(
            "app.api.chat.chat_with_jarvis",
            new_callable=AsyncMock,
            side_effect=["First reply.", "Second reply."],
        )
        self.chat_mock = self.chat_patch.start()
        self.addCleanup(self.chat_patch.stop)
        self.intent_patch = patch(
            "app.api.chat.extract_task_intent",
            new_callable=AsyncMock,
            return_value=TaskIntent(
                action=TaskAction.NONE,
                confidence=1.0,
            ),
        )
        self.intent_mock = self.intent_patch.start()
        self.addCleanup(self.intent_patch.stop)

    def _command(
        self,
        *,
        session_id: str | None = None,
        include_audio: bool = False,
    ):
        data: dict[str, str] = {"include_audio": str(include_audio).lower()}
        if session_id is not None:
            data["session_id"] = session_id
        return self.client.post(
            "/api/voice/command",
            files={"file": ("sample.wav", make_wav(), "audio/wav")},
            data=data,
        )

    def test_status_transcribe_and_speak_endpoints(self) -> None:
        status_response = self.client.get("/api/voice/status")
        self.assertEqual(status_response.status_code, 200)
        self.assertEqual(
            set(status_response.json()["supported_languages"]),
            {"en", "ta", "hi", "ur"},
        )

        transcription = self.client.post(
            "/api/voice/transcribe",
            files={"file": ("sample.wav", make_wav(), "audio/wav")},
        )
        self.assertEqual(transcription.status_code, 200, transcription.text)
        self.assertEqual(transcription.json()["text"], "Show my pending tasks.")
        self.assertEqual(transcription.json()["language"], "en")
        self.assertAlmostEqual(transcription.json()["confidence"], 0.97)

        speech = self.client.post(
            "/api/voice/speak",
            json={"text": "Hello JARVIS.", "language": "en"},
        )
        self.assertEqual(speech.status_code, 200, speech.text)
        self.assertEqual(speech.headers["content-type"], "audio/wav")
        self.assertTrue(speech.content.startswith(b"RIFF"))

    def test_invalid_uploads_oversize_and_provider_errors_are_reported(self) -> None:
        invalid = self.client.post(
            "/api/voice/transcribe",
            files={"file": ("bad.wav", b"not audio", "audio/wav")},
        )
        self.assertEqual(invalid.status_code, 422)

        wrong_type = self.client.post(
            "/api/voice/transcribe",
            files={"file": ("sample.wav", make_wav(), "image/png")},
        )
        self.assertEqual(wrong_type.status_code, 422)

        oversized = self.client.post(
            "/api/voice/transcribe",
            files={
                "file": (
                    "large.wav",
                    b"x" * (1024 * 1024 + 1),
                    "audio/wav",
                )
            },
        )
        self.assertEqual(oversized.status_code, 413)

        self.stt.error = VoiceProviderUnavailableError(
            "private model path must not be exposed"
        )
        unavailable = self.client.post(
            "/api/voice/transcribe",
            files={"file": ("sample.wav", make_wav(), "audio/wav")},
        )
        self.assertEqual(unavailable.status_code, 503)
        self.assertNotIn("private model path", unavailable.text)

        self.stt.error = LocalSpeechModelUnavailableError(
            "The speech recognition model is unavailable in local-only mode. "
            "Install the configured model in the local cache."
        )
        offline_model = self.client.post(
            "/api/voice/transcribe",
            files={"file": ("sample.wav", make_wav(), "audio/wav")},
        )
        self.assertEqual(offline_model.status_code, 503)
        self.assertIn("local-only mode", offline_model.json()["detail"])

    def test_voice_commands_share_chat_memory_and_session_continuity(self) -> None:
        first = self._command()
        self.assertEqual(first.status_code, 200, first.text)
        session_id = first.json()["session_id"]

        second = self._command(session_id=session_id)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertEqual(second.json()["response"], "Second reply.")

        history = self.client.get(f"/api/history/{session_id}")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(
            [(item["role"], item["content"]) for item in history.json()["messages"]],
            [
                ("user", "Show my pending tasks."),
                ("assistant", "First reply."),
                ("user", "Show my pending tasks."),
                ("assistant", "Second reply."),
            ],
        )

    def test_task_creation_from_voice_uses_existing_chat_tool(self) -> None:
        self.stt.text = "Create a task to review the project notes."
        self.intent_mock.return_value = TaskIntent(
            action=TaskAction.CREATE,
            confidence=0.99,
            explicit_intent=True,
            language=TaskLanguage.ENGLISH,
            title="Review project notes",
            description="Review project notes",
        )

        result = self._command()

        self.assertEqual(result.status_code, 200, result.text)
        tasks = self.client.get("/api/tasks").json()
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["title"], "Review project notes")

    def test_reminder_creation_from_voice_uses_existing_chat_tool(self) -> None:
        due_date = datetime.now(timezone.utc) + timedelta(hours=2)
        task = self.client.post(
            "/api/tasks",
            json={
                "title": "Review report",
                "description": "Review final report",
                "due_date": due_date.isoformat(),
                "auto_reminder": False,
                "priority": TaskPriority.MEDIUM.value,
            },
        ).json()
        self.stt.text = "Remind me 15 minutes before Review report."
        self.intent_mock.return_value = TaskIntent(
            action=TaskAction.CREATE_REMINDER,
            confidence=0.99,
            explicit_intent=True,
            language=TaskLanguage.ENGLISH,
            task_reference="Review report",
            minutes_before=15,
        )

        result = self._command()

        self.assertEqual(result.status_code, 200, result.text)
        reminders = self.client.get("/api/reminders").json()
        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0]["task_id"], task["task_id"])

    def test_voice_delete_request_keeps_existing_confirmation_gate(self) -> None:
        task = self.client.post(
            "/api/tasks",
            json={
                "title": "Private notes",
                "description": "Review private notes",
            },
        ).json()
        self.stt.text = "Delete Private notes."
        self.intent_mock.return_value = TaskIntent(
            action=TaskAction.DELETE,
            confidence=0.99,
            explicit_intent=True,
            language=TaskLanguage.ENGLISH,
            task_reference="Private notes",
        )

        result = self._command()

        self.assertEqual(result.status_code, 200, result.text)
        self.assertIn("confirm", result.json()["response"].casefold())
        self.assertEqual(
            self.client.get(f"/api/tasks/{task['task_id']}").status_code,
            200,
        )

    def test_requested_audio_falls_back_without_failing_chat(self) -> None:
        self.tts.error = VoiceProviderUnavailableError(
            "private engine information"
        )

        result = self._command(include_audio=True)

        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["tts_status"], "unavailable")
        self.assertIsNone(result.json()["audio_base64"])
        self.assertNotIn("private engine information", result.text)

    def test_speak_reports_uninstalled_external_piper_clearly(self) -> None:
        self.tts.error = ExternalPiperUnavailableError(
            "Piper TTS is not installed or configured. "
            "Install Piper separately and set JARVIS_PIPER_EXECUTABLE."
        )
        response = self.client.post(
            "/api/voice/speak",
            json={"text": "Hello JARVIS.", "language": "en"},
        )
        self.assertEqual(response.status_code, 503)
        self.assertIn("JARVIS_PIPER_EXECUTABLE", response.json()["detail"])

