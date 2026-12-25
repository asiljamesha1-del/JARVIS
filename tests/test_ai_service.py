"""Tests for the Ollama integration using an in-process HTTP mock."""

import json
from pathlib import Path
import unittest
from unittest.mock import patch

import httpx

from app.core.config import Settings
from app.models.conversation import ConversationMessage
from app.services.ai_service import SYSTEM_PROMPT, chat_with_jarvis


class OllamaServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_chat_sends_history_and_returns_ollama_response(self) -> None:
        captured_payload: dict[str, object] = {}

        def respond(request: httpx.Request) -> httpx.Response:
            captured_payload.update(json.loads(request.content))
            return httpx.Response(
                200,
                json={"message": {"content": "வணக்கம்"}},
            )

        transport = httpx.MockTransport(respond)
        real_async_client = httpx.AsyncClient

        def create_mock_client(**kwargs: object) -> httpx.AsyncClient:
            return real_async_client(transport=transport, **kwargs)

        settings = Settings(
            database_path=Path("memory.sqlite3"),
            ollama_url="http://ollama.test/api/chat",
            ollama_model="qwen3:1.7b",
            ollama_timeout_seconds=10,
            history_limit=20,
            history_char_limit=12,
            timezone_name="Asia/Kolkata",
        )
        messages = [
            ConversationMessage(
                id=1,
                session_id="session",
                role="user",
                content="older",
                created_at="2026-01-01T00:00:00+00:00",
            ),
            ConversationMessage(
                id=2,
                session_id="session",
                role="assistant",
                content="middle",
                created_at="2026-01-01T00:00:01+00:00",
            ),
            ConversationMessage(
                id=3,
                session_id="session",
                role="user",
                content="latest",
                created_at="2026-01-01T00:00:02+00:00",
            ),
        ]

        with (
            patch("app.services.ai_service.get_settings", return_value=settings),
            patch(
                "app.services.ai_service.httpx.AsyncClient",
                side_effect=create_mock_client,
            ),
        ):
            reply = await chat_with_jarvis(messages)

        self.assertEqual(reply, "வணக்கம்")
        sent_messages = captured_payload["messages"]
        self.assertEqual(len(sent_messages), 3)
        self.assertEqual(sent_messages[0]["content"], SYSTEM_PROMPT)
        self.assertEqual(
            sent_messages[1],
            {"role": "assistant", "content": "middle"},
        )
        self.assertEqual(
            sent_messages[2],
            {"role": "user", "content": "latest"},
        )
        self.assertEqual(captured_payload["model"], "qwen3:1.7b")


if __name__ == "__main__":
    unittest.main()
