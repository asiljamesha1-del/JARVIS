"""Tests for chat-driven task tools and confirmation safety."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.models.reminder import ReminderStatus
from app.models.task import TaskPriority
from app.models.task_intent import TaskAction, TaskIntent, TaskLanguage, TaskStatus
from app.services.database_service import SQLiteConversationDatabase
from app.services.task_intent_service import extract_task_intent
from app.tasks.sqlite_repository import SQLiteTaskRepository


class NaturalLanguageTaskChatTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "jarvis.sqlite3"
        self.settings = Settings(
            database_path=self.database_path,
            ollama_url="http://127.0.0.1:11434/api/chat",
            ollama_model="qwen3:1.7b",
            ollama_timeout_seconds=10,
            history_limit=20,
            history_char_limit=16_000,
            timezone_name="Asia/Kolkata",
        )
        application = create_app(
            database=SQLiteConversationDatabase(self.database_path),
            settings=self.settings,
            task_repository=SQLiteTaskRepository(self.database_path),
            notification_provider=Mock(),
        )
        self.client = TestClient(application)
        self.client.__enter__()
        self.addCleanup(self.temporary_directory.cleanup)
        self.addCleanup(self.client.__exit__, None, None, None)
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
        self.chat_patch = patch(
            "app.api.chat.chat_with_jarvis",
            new_callable=AsyncMock,
            return_value="Normal JARVIS response.",
        )
        self.chat_mock = self.chat_patch.start()
        self.addCleanup(self.chat_patch.stop)

    def _chat(
        self, message: str, session_id: str | None = None
    ) -> dict[str, object]:
        payload: dict[str, str] = {"message": message}
        if session_id is not None:
            payload["session_id"] = session_id
        response = self.client.post("/api/chat", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def _intent(self, action: TaskAction, **values: object) -> TaskIntent:
        return TaskIntent(action=action, confidence=0.98, **values)

    def test_creation_requires_clear_intent_and_uses_parsed_due_date(self) -> None:
        self.intent_mock.side_effect = [
            self._intent(
                TaskAction.CREATE,
                explicit_intent=False,
                language=TaskLanguage.TANGLISH,
                title="Python study",
                description="Study Python",
                due_date_expression="tomorrow",
                priority=TaskPriority.MEDIUM,
            ),
            self._intent(
                TaskAction.CREATE,
                explicit_intent=False,
                language=TaskLanguage.TANGLISH,
                title="Macha",
                description="Macha",
                due_date_expression="tomorrow",
                priority=TaskPriority.MEDIUM,
            ),
        ]

        ambiguous = self._chat(
            "Maybe Python study tomorrow.",
        )
        session_id = ambiguous["session_id"]
        self.assertEqual(self.client.get("/api/tasks").json(), [])

        created = self._chat(
            "Macha, tomorrow Python study panna remind pannu.",
            session_id,
        )
        tasks = self.client.get("/api/tasks").json()
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["title"], "Python study")
        self.assertEqual(tasks[0]["priority"], None)
        self.assertIn("Tomorrow Python study task create panniten.", created["response"])
        self.assertEqual(created["session_id"], session_id)
        reminders = self.client.get("/api/reminders").json()
        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0]["task_id"], tasks[0]["task_id"])
        local_due_date = datetime.fromisoformat(
            tasks[0]["due_date"]
        ).astimezone(ZoneInfo(self.settings.timezone_name))
        self.assertEqual((local_due_date.hour, local_due_date.minute), (23, 59))

    def test_read_only_listing_and_updates_use_real_task_records(self) -> None:
        task = self.client.post(
            "/api/tasks",
            json={
                "title": "Project draft",
                "description": "Write the initial draft",
                "priority": "low",
            },
        ).json()
        self._chat("Hello")
        session_id = self.client.get("/api/sessions").json()[0]["session_id"]
        self.intent_mock.side_effect = [
            self._intent(
                TaskAction.LIST_PENDING,
                language=TaskLanguage.ENGLISH,
            ),
            self._intent(
                TaskAction.UPDATE,
                explicit_intent=True,
                language=TaskLanguage.ENGLISH,
                task_reference="Project draft",
                priority=TaskPriority.HIGH,
                due_date_expression="in two days",
            ),
            self._intent(
                TaskAction.COMPLETE,
                explicit_intent=True,
                language=TaskLanguage.ENGLISH,
                task_reference="Project draft",
            ),
        ]

        listed = self._chat("List my pending tasks.", session_id)
        self.assertIn("Project draft", listed["response"])

        updated = self._chat("Set its priority to high and due in two days.", session_id)
        self.assertIn("Updated task", updated["response"])
        current = self.client.get(f"/api/tasks/{task['task_id']}").json()
        self.assertEqual(current["priority"], "high")
        self.assertIsNotNone(current["due_date"])

        completed = self._chat("Mark Project draft complete.", session_id)
        self.assertIn("Marked complete", completed["response"])
        current = self.client.get(f"/api/tasks/{task['task_id']}").json()
        self.assertEqual(current["status"], "completed")

    def test_unmatched_read_only_task_intent_falls_back_to_chat(self) -> None:
        self.intent_mock.return_value = self._intent(
            TaskAction.GET,
            explicit_intent=False,
            language=TaskLanguage.ENGLISH,
        )

        response = self._chat("What language did I ask you to use?")

        self.assertEqual(response["response"], "Normal JARVIS response.")
        self.chat_mock.assert_awaited_once()

    def test_delete_requires_session_bound_explicit_confirmation(self) -> None:
        task = self.client.post(
            "/api/tasks",
            json={
                "title": "Private notes",
                "description": "Review notes",
            },
        ).json()
        session_a = self._chat("Start session A.")["session_id"]
        session_b = self._chat("Start session B.")["session_id"]
        self.intent_mock.side_effect = [
            self._intent(
                TaskAction.DELETE,
                explicit_intent=True,
                language=TaskLanguage.ENGLISH,
                task_reference="Private notes",
            ),
            self._intent(TaskAction.NONE),
        ]

        prompt = self._chat("Delete Private notes.", session_a)
        code_match = re.search(r"DELETE ([0-9A-F]{6})", prompt["response"])
        self.assertIsNotNone(code_match)
        code = code_match.group(1)
        self.assertEqual(
            self.client.get(f"/api/tasks/{task['task_id']}").status_code,
            200,
        )

        self._chat(f"DELETE {code}", session_b)
        self.assertEqual(
            self.client.get(f"/api/tasks/{task['task_id']}").status_code,
            200,
        )

        confirmed = self._chat(f"DELETE {code}", session_a)
        self.assertIn("Deleted task", confirmed["response"])
        self.assertEqual(
            self.client.get(f"/api/tasks/{task['task_id']}").status_code,
            404,
        )
        self.assertEqual(self.intent_mock.await_count, 4)

    def test_reminder_commands_use_explicit_targets_and_real_records(self) -> None:
        task = self.client.post(
            "/api/tasks",
            json={
                "title": "Read project plan",
                "description": "Review the plan",
                "due_date": (
                    datetime.now(timezone.utc) + timedelta(hours=2)
                ).isoformat(),
                "auto_reminder": False,
            },
        ).json()
        session_id = self._chat("Start reminder session.")["session_id"]
        self.intent_mock.side_effect = [
            self._intent(
                TaskAction.CREATE_REMINDER,
                explicit_intent=False,
                language=TaskLanguage.ENGLISH,
                task_reference="Read project plan",
                minutes_before=20,
            ),
            self._intent(
                TaskAction.LIST_REMINDERS,
                language=TaskLanguage.ENGLISH,
            ),
            self._intent(
                TaskAction.SNOOZE_REMINDER,
                explicit_intent=False,
                language=TaskLanguage.ENGLISH,
                reminder_reference="this reminder",
                snooze_minutes=5,
            ),
            self._intent(
                TaskAction.CANCEL_REMINDER,
                explicit_intent=False,
                language=TaskLanguage.ENGLISH,
                reminder_reference="this reminder",
            ),
        ]

        created = self._chat(
            "Remind me 20 minutes before Read project plan.",
            session_id,
        )
        self.assertIn("Created reminder", created["response"])
        reminder = self.client.get("/api/reminders").json()[0]
        self.assertEqual(reminder["task_id"], task["task_id"])

        listed = self._chat("Show my reminders.", session_id)
        self.assertIn("Read project plan", listed["response"])
        snoozed = self._chat(
            "Snooze this reminder for 5 minutes.",
            session_id,
        )
        self.assertIn("5 minutes", snoozed["response"])
        cancelled = self._chat("Cancel this reminder.", session_id)
        self.assertIn("Cancelled the reminder", cancelled["response"])
        self.assertEqual(
            self.client.get("/api/reminders").json(),
            [],
        )
        self.assertEqual(
            self.client.get(
                f"/api/reminders/{reminder['reminder_id']}"
            ).json()["status"],
            ReminderStatus.CANCELLED.value,
        )

    def test_explicit_chat_request_creates_reminder_for_named_task(self) -> None:
        task = self.client.post(
            "/api/tasks",
            json={
                "title": "Review project notes",
                "description": "Check the notes",
                "due_date": (
                    datetime.now(timezone.utc) + timedelta(hours=2)
                ).isoformat(),
                "auto_reminder": False,
            },
        ).json()
        self.intent_mock.side_effect = extract_task_intent
        session_id = self._chat("Show my reminders.")["session_id"]

        created = self._chat(
            "Remind me 15 minutes before Review project notes.",
            session_id,
        )

        self.assertIn("Created reminder", created["response"])
        reminders = self.client.get("/api/reminders").json()
        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0]["task_id"], task["task_id"])

    def test_ambiguous_chat_cancellation_does_not_change_reminders(self) -> None:
        due_date = datetime.now(timezone.utc) + timedelta(hours=2)
        reminders = []
        for title in ("Task A", "Task B"):
            task = self.client.post(
                "/api/tasks",
                json={
                    "title": title,
                    "description": title,
                    "due_date": due_date.isoformat(),
                    "auto_reminder": False,
                },
            ).json()
            reminder = self.client.post(
                "/api/reminders",
                json={
                    "task_id": task["task_id"],
                    "reminder_time": (
                        due_date - timedelta(minutes=10)
                    ).isoformat(),
                },
            ).json()
            reminders.append(reminder)
        session_id = self._chat("Start another session.")["session_id"]
        self.intent_mock.return_value = self._intent(
            TaskAction.CANCEL_REMINDER,
            explicit_intent=True,
            language=TaskLanguage.ENGLISH,
        )

        response = self._chat("Cancel this reminder.", session_id)
        self.assertIn("multiple active reminders", response["response"])
        current = self.client.get("/api/reminders").json()
        self.assertEqual(len(current), 2)
        self.assertTrue(all(item["status"] == "scheduled" for item in current))

        self.intent_mock.side_effect = extract_task_intent
        targeted = self._chat("Cancel reminder for Task A.", session_id)
        self.assertIn("Cancelled the reminder", targeted["response"])
        remaining = self.client.get("/api/reminders").json()
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["task_id"], reminders[1]["task_id"])


if __name__ == "__main__":
    unittest.main()
