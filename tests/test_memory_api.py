"""Tests for conversation persistence and HTTP endpoints."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import UUID

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.models.task_intent import TaskAction, TaskIntent
from app.services.database_service import SQLiteConversationDatabase


class ConversationApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "memory.sqlite3"
        self.database = SQLiteConversationDatabase(self.database_path)
        settings = Settings(
            database_path=self.database_path,
            ollama_url="http://localhost:11434/api/chat",
            ollama_model="qwen3:1.7b",
            ollama_timeout_seconds=10,
            history_limit=2,
            history_char_limit=16_000,
            timezone_name="Asia/Kolkata",
        )
        self.client = TestClient(
            create_app(
                self.database,
                settings,
                notification_provider=Mock(),
            )
        )
        self.client.__enter__()
        self.addCleanup(self.temporary_directory.cleanup)
        self.addCleanup(self.client.__exit__, None, None, None)
        self.ai_mock = patch(
            "app.api.chat.chat_with_jarvis",
            new_callable=AsyncMock,
            return_value="JARVIS reply",
        )
        self.chat_mock = self.ai_mock.start()
        self.addCleanup(self.ai_mock.stop)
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

    def test_new_conversation_saves_and_retrieves_messages(self) -> None:
        response = self.client.post("/api/chat", json={"message": "வணக்கம்"})

        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["assistant"], "JARVIS")
        self.assertIn("response", result)
        session_id = result["session_id"]
        UUID(session_id)
        self.assertEqual(result["response"], "JARVIS reply")

        history_response = self.client.get(f"/api/history/{session_id}")
        self.assertEqual(history_response.status_code, 200)
        messages = history_response.json()["messages"]
        self.assertEqual(
            [(message["role"], message["content"]) for message in messages],
            [("user", "வணக்கம்"), ("assistant", "JARVIS reply")],
        )

    def test_existing_home_endpoint_remains_available(self) -> None:
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"assistant": "JARVIS", "status": "online"},
        )

    def test_cors_allows_desktop_origins_only(self) -> None:
        allowed = self.client.options(
            "/api/chat",
            headers={
                "Origin": "jarvis://app",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        disallowed = self.client.options(
            "/api/chat",
            headers={
                "Origin": "https://example.invalid",
                "Access-Control-Request-Method": "POST",
            },
        )

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(
            allowed.headers["access-control-allow-origin"],
            "jarvis://app",
        )
        self.assertNotIn("access-control-allow-origin", disallowed.headers)

    def test_session_continuity_sends_recent_history_once(self) -> None:
        first = self.client.post("/api/chat", json={"message": "first"})
        session_id = first.json()["session_id"]
        self.chat_mock.reset_mock()

        second = self.client.post(
            "/api/chat",
            json={"message": "second", "session_id": session_id},
        )

        self.assertEqual(second.status_code, 200)
        messages = self.chat_mock.await_args.args[0]
        self.assertEqual(
            [(message.role, message.content) for message in messages],
            [
                ("assistant", "JARVIS reply"),
                ("user", "second"),
            ],
        )

        third = self.client.post(
            "/api/chat",
            json={"message": "third", "session_id": session_id},
        )

        self.assertEqual(third.status_code, 200)
        messages = self.chat_mock.await_args.args[0]
        self.assertEqual(
            [(message.role, message.content) for message in messages],
            [
                ("assistant", "JARVIS reply"),
                ("user", "third"),
            ],
        )

    def test_multiple_sessions_are_independent(self) -> None:
        first = self.client.post("/api/chat", json={"message": "alpha"}).json()
        second = self.client.post("/api/chat", json={"message": "beta"}).json()

        self.assertNotEqual(first["session_id"], second["session_id"])
        first_history = self.client.get(
            f"/api/history/{first['session_id']}"
        ).json()["messages"]
        second_history = self.client.get(
            f"/api/history/{second['session_id']}"
        ).json()["messages"]
        self.assertEqual(first_history[0]["content"], "alpha")
        self.assertEqual(second_history[0]["content"], "beta")

        sessions = self.client.get("/api/sessions").json()
        self.assertEqual(len(sessions), 2)

    def test_conversation_persists_across_database_instances(self) -> None:
        response = self.client.post("/api/chat", json={"message": "persistent"})
        session_id = response.json()["session_id"]

        reopened_database = SQLiteConversationDatabase(self.database_path)
        reopened_app = create_app(
            reopened_database,
            Settings(
                database_path=self.database_path,
                ollama_url="http://localhost:11434/api/chat",
                ollama_model="qwen3:1.7b",
                ollama_timeout_seconds=10,
                history_limit=2,
                history_char_limit=16_000,
                timezone_name="Asia/Kolkata",
            ),
            notification_provider=Mock(),
        )
        with TestClient(reopened_app) as reopened_client:
            history = reopened_client.get(f"/api/history/{session_id}")

        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.json()["messages"]), 2)

    def test_ollama_failure_is_sanitized_and_preserves_session_id(self) -> None:
        from app.services.ai_service import OllamaUnavailableError

        self.chat_mock.side_effect = OllamaUnavailableError("private connection detail")
        response = self.client.post("/api/chat", json={"message": "hello"})

        self.assertEqual(response.status_code, 503)
        detail = response.json()["detail"]
        self.assertEqual(detail["message"], "The AI service is unavailable.")
        self.assertNotIn("private connection detail", str(detail))
        history = self.client.get(f"/api/history/{detail['session_id']}")
        self.assertEqual(len(history.json()["messages"]), 1)

    def test_invalid_or_unknown_sessions_are_reported(self) -> None:
        invalid = self.client.get("/api/history/not-a-uuid")
        unknown = self.client.get(
            "/api/history/00000000-0000-0000-0000-000000000000"
        )

        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(unknown.status_code, 404)

    def test_delete_removes_session_and_messages(self) -> None:
        session_id = self.client.post(
            "/api/chat", json={"message": "remove me"}
        ).json()["session_id"]

        deleted = self.client.delete(f"/api/history/{session_id}")

        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.json()["deleted"])
        self.assertEqual(
            self.client.get(f"/api/history/{session_id}").status_code,
            404,
        )


if __name__ == "__main__":
    unittest.main()
