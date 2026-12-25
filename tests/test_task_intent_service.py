"""Tests for local task intent extraction and relative date parsing."""

import json
from datetime import datetime, timezone
from pathlib import Path
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx

from app.core.config import Settings
from app.models.conversation import ConversationMessage
from app.models.task_intent import TaskAction, TaskLanguage
from app.services.task_intent_service import (
    TaskIntentError,
    extract_task_intent,
)
from app.tools.date_parser import parse_due_date


class RelativeDateParserTests(unittest.TestCase):
    def setUp(self) -> None:
        self.zone = ZoneInfo("Asia/Kolkata")
        self.now = datetime(2026, 12, 23, 16, 0, tzinfo=self.zone)

    def local_due_date(self, expression: str) -> datetime | None:
        result = parse_due_date(
            expression,
            timezone_name="Asia/Kolkata",
            now=self.now,
        )
        return result.astimezone(self.zone) if result is not None else None

    def test_required_relative_dates_use_asia_kolkata_local_time(self) -> None:
        expected_dates = {
            "today": datetime(2026, 12, 23, 23, 59, tzinfo=self.zone),
            "tomorrow": datetime(2026, 12, 24, 23, 59, tzinfo=self.zone),
            "next Monday": datetime(2026, 12, 28, 23, 59, tzinfo=self.zone),
            "in two days": datetime(2026, 12, 25, 23, 59, tzinfo=self.zone),
            "this weekend": datetime(2026, 12, 26, 23, 59, tzinfo=self.zone),
        }

        for expression, expected in expected_dates.items():
            with self.subTest(expression=expression):
                self.assertEqual(self.local_due_date(expression), expected)

    def test_tanglish_phrase_and_explicit_time_are_supported(self) -> None:
        self.assertEqual(
            self.local_due_date("tomorrow Python study panna"),
            datetime(2026, 12, 24, 23, 59, tzinfo=self.zone),
        )
        self.assertEqual(
            self.local_due_date("tomorrow at 5pm"),
            datetime(2026, 12, 24, 17, 0, tzinfo=self.zone),
        )
        self.assertIsNone(self.local_due_date("sometime later"))

    def test_iso_date_without_time_uses_local_end_of_day(self) -> None:
        self.assertEqual(
            self.local_due_date("2026-12-24"),
            datetime(2026, 12, 24, 23, 59, tzinfo=self.zone),
        )

    def test_naive_reference_time_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            parse_due_date(
                "tomorrow",
                timezone_name="Asia/Kolkata",
                now=datetime(2026, 12, 23, 16, 0),
            )


class TaskIntentServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_clear_reminder_phrases_produce_validated_intents_locally(self) -> None:
        cases = (
            (
                "Show my reminders.",
                TaskAction.LIST_REMINDERS,
                None,
                None,
            ),
            (
                "Remind me 15 minutes before review report.",
                TaskAction.CREATE_REMINDER,
                15,
                None,
            ),
            (
                "Snooze this reminder for five minutes.",
                TaskAction.SNOOZE_REMINDER,
                None,
                5,
            ),
            (
                "Cancel this reminder.",
                TaskAction.CANCEL_REMINDER,
                None,
                None,
            ),
            (
                "Snooze this reminder for 10 minutes.",
                TaskAction.SNOOZE_REMINDER,
                None,
                None,
            ),
        )
        for index, (content, action, minutes_before, snooze_minutes) in enumerate(
            cases, start=1
        ):
            with self.subTest(content=content):
                intent = await extract_task_intent(
                    [
                        ConversationMessage(
                            id=index,
                            session_id="session",
                            role="user",
                            content=content,
                            created_at=datetime.now(timezone.utc).isoformat(),
                        )
                    ]
                )
                self.assertEqual(intent.action, action)
                self.assertTrue(intent.explicit_intent)
                self.assertEqual(intent.minutes_before, minutes_before)
                self.assertEqual(intent.snooze_minutes, snooze_minutes)
                if action is TaskAction.CREATE_REMINDER:
                    self.assertEqual(intent.task_reference, "review report")
        self.assertEqual(intent.task_reference, None)

    async def test_reminder_target_and_one_hour_snooze_are_extracted(self) -> None:
        messages = (
            (
                "Cancel reminder for Review project notes.",
                TaskAction.CANCEL_REMINDER,
                "review project notes",
                None,
            ),
            (
                "Snooze reminder for Review project notes for one hour.",
                TaskAction.SNOOZE_REMINDER,
                "review project notes",
                60,
            ),
        )

        for index, (content, action, reference, snooze_minutes) in enumerate(
            messages, start=1
        ):
            with self.subTest(content=content):
                intent = await extract_task_intent(
                    [
                        ConversationMessage(
                            id=index,
                            session_id="session",
                            role="user",
                            content=content,
                            created_at=datetime.now(timezone.utc).isoformat(),
                        )
                    ]
                )
                self.assertEqual(intent.action, action)
                self.assertEqual(intent.reminder_reference, reference)
                self.assertEqual(intent.snooze_minutes, snooze_minutes)

    async def test_extracts_validated_structured_intent_from_ollama(self) -> None:
        captured: dict[str, object] = {}

        def respond(request: httpx.Request) -> httpx.Response:
            captured.update(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "message": {
                        "content": json.dumps(
                            {
                                "action": "create_task",
                                "confidence": 0.96,
                                "explicit_intent": True,
                                "language": "tanglish",
                                "title": "Python study",
                                "description": "Study Python",
                                "due_date_expression": "tomorrow",
                            }
                        )
                    }
                },
            )

        transport = httpx.MockTransport(respond)
        real_async_client = httpx.AsyncClient

        def create_mock_client(**kwargs: object) -> httpx.AsyncClient:
            return real_async_client(transport=transport, **kwargs)

        settings = Settings(
            database_path=Path("tasks.sqlite3"),
            ollama_url="http://ollama.test/api/chat",
            ollama_model="qwen3:1.7b",
            ollama_timeout_seconds=10,
            history_limit=20,
            history_char_limit=16_000,
            timezone_name="Asia/Kolkata",
        )
        messages = [
            ConversationMessage(
                id=1,
                session_id="session",
                role="user",
                content="Macha, tomorrow Python study panna remind pannu.",
                created_at="2026-12-23T10:00:00+00:00",
            )
        ]

        with (
            patch(
                "app.services.task_intent_service.get_settings",
                return_value=settings,
            ),
            patch(
                "app.services.task_intent_service.httpx.AsyncClient",
                side_effect=create_mock_client,
            ),
        ):
            intent = await extract_task_intent(messages)

        self.assertEqual(intent.action, TaskAction.CREATE)
        self.assertEqual(intent.language, TaskLanguage.TANGLISH)
        self.assertEqual(intent.title, "Python study")
        self.assertEqual(intent.due_date_expression, "tomorrow")
        self.assertEqual(captured["format"], "json")
        self.assertNotIn("sql", captured)

    async def test_unexpected_sql_argument_is_rejected(self) -> None:
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "message": {
                        "content": json.dumps(
                            {"action": "list_tasks", "sql": "DROP TABLE tasks"}
                        )
                    }
                },
            )
        )
        real_async_client = httpx.AsyncClient

        def create_mock_client(**kwargs: object) -> httpx.AsyncClient:
            return real_async_client(transport=transport, **kwargs)

        settings = Settings(
            database_path=Path("tasks.sqlite3"),
            ollama_url="http://ollama.test/api/chat",
            ollama_model="qwen3:1.7b",
            ollama_timeout_seconds=10,
            history_limit=20,
            history_char_limit=16_000,
            timezone_name="Asia/Kolkata",
        )
        messages = [
            ConversationMessage(
                id=1,
                session_id="session",
                role="user",
                content="List my tasks",
                created_at=datetime.now(timezone.utc).isoformat(),
            )
        ]

        with (
            patch(
                "app.services.task_intent_service.get_settings",
                return_value=settings,
            ),
            patch(
                "app.services.task_intent_service.httpx.AsyncClient",
                side_effect=create_mock_client,
            ),
        ):
            with self.assertRaises(TaskIntentError):
                await extract_task_intent(messages)
