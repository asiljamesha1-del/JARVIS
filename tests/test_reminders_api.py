"""Reminder API, persistence, and default-reminder behavior."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.database_service import SQLiteConversationDatabase
from app.tasks.sqlite_repository import SQLiteTaskRepository


class ReminderApiTests(unittest.TestCase):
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
            auto_reminders_enabled=False,
            reminder_poll_interval_seconds=3_600,
        )
        self.client = self._open_client(self.settings)
        self.addCleanup(self.temporary_directory.cleanup)
        self.addCleanup(self._close_client)

    def _open_client(self, settings: Settings) -> TestClient:
        application = create_app(
            database=SQLiteConversationDatabase(self.database_path),
            settings=settings,
            task_repository=SQLiteTaskRepository(self.database_path),
            notification_provider=Mock(),
        )
        client = TestClient(application)
        client.__enter__()
        return client

    def _close_client(self) -> None:
        self.client.__exit__(None, None, None)

    def _create_task(self, due_date: datetime | None = None) -> dict[str, object]:
        payload: dict[str, object] = {
            "title": "Prepare presentation",
            "description": "Review slides",
        }
        if due_date is not None:
            payload["due_date"] = due_date.isoformat()
        response = self.client.post("/api/tasks", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_create_list_retrieve_and_prevent_duplicate_reminders(self) -> None:
        due_date = datetime.now(timezone.utc) + timedelta(hours=2)
        task = self._create_task(due_date)
        payload = {"task_id": task["task_id"], "minutes_before": 15}

        created = self.client.post("/api/reminders", json=payload)
        self.assertEqual(created.status_code, 201, created.text)
        reminder = created.json()
        self.assertEqual(reminder["task_title"], "Prepare presentation")
        self.assertEqual(reminder["status"], "scheduled")
        self.assertEqual(reminder["notification_status"], "pending")
        self.assertEqual(
            datetime.fromisoformat(reminder["reminder_time"]),
            due_date - timedelta(minutes=15),
        )

        duplicate = self.client.post("/api/reminders", json=payload)
        listed = self.client.get("/api/reminders")
        retrieved = self.client.get(
            f"/api/reminders/{reminder['reminder_id']}"
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(len(listed.json()), 1)
        self.assertEqual(retrieved.status_code, 200)

    def test_application_lifespan_starts_and_stops_scheduler(self) -> None:
        scheduler = self.client.app.state.reminder_scheduler
        self.assertFalse(scheduler._stop_event.is_set())

        self.client.__exit__(None, None, None)

        self.assertTrue(scheduler._stop_event.is_set())
        self.client = self._open_client(self.settings)

    def test_snooze_cancel_and_history(self) -> None:
        task = self._create_task()
        created = self.client.post(
            "/api/reminders",
            json={
                "task_id": task["task_id"],
                "reminder_time": (
                    datetime.now(timezone.utc) + timedelta(minutes=1)
                ).isoformat(),
            },
        ).json()

        snoozed = self.client.post(
            f"/api/reminders/{created['reminder_id']}/snooze",
            json={"minutes": 5},
        )
        self.assertEqual(snoozed.status_code, 200, snoozed.text)
        snoozed_data = snoozed.json()
        self.assertEqual(snoozed_data["snooze_count"], 1)
        snooze_delta = (
            datetime.fromisoformat(snoozed_data["reminder_time"])
            - datetime.now(timezone.utc)
        )
        self.assertGreater(snooze_delta, timedelta(minutes=4, seconds=55))
        self.assertLess(snooze_delta, timedelta(minutes=5, seconds=5))

        cancelled = self.client.post(
            f"/api/reminders/{created['reminder_id']}/cancel"
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(cancelled.json()["status"], "cancelled")
        self.assertEqual(cancelled.json()["notification_status"], "cancelled")
        self.assertEqual(self.client.get("/api/reminders").json(), [])
        events = self.client.get("/api/reminders/history").json()
        self.assertEqual(
            [event["event_type"] for event in reversed(events)],
            ["created", "snoozed", "cancelled"],
        )

    def test_reminders_persist_across_application_restart(self) -> None:
        due_date = (
            datetime.now(timezone.utc) + timedelta(days=1)
        ).replace(microsecond=0).astimezone(
            timezone(timedelta(hours=5, minutes=30))
        )
        task = self._create_task(due_date)
        created = self.client.post(
            "/api/reminders",
            json={"task_id": task["task_id"], "minutes_before": 15},
        )
        self.assertEqual(created.status_code, 201, created.text)
        reminder_id = created.json()["reminder_id"]
        expected_utc = due_date.astimezone(timezone.utc) - timedelta(minutes=15)
        self.assertEqual(
            datetime.fromisoformat(created.json()["reminder_time"]),
            expected_utc,
        )

        self.client.__exit__(None, None, None)
        self.client = self._open_client(self.settings)
        persisted = self.client.get(f"/api/reminders/{reminder_id}")
        history = self.client.get("/api/reminders/history")

        self.assertEqual(persisted.status_code, 200)
        self.assertEqual(
            datetime.fromisoformat(persisted.json()["reminder_time"]),
            expected_utc,
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json()[0]["event_type"], "created")

    def test_default_reminders_can_be_disabled_per_task_or_globally(self) -> None:
        self.client.__exit__(None, None, None)
        enabled_settings = replace(
            self.settings,
            auto_reminders_enabled=True,
            default_reminder_minutes=20,
        )
        self.client = self._open_client(enabled_settings)
        due_date = datetime.now(timezone.utc) + timedelta(hours=1)

        automatic_task = self.client.post(
            "/api/tasks",
            json={
                "title": "Automatic",
                "description": "Has default reminder",
                "due_date": due_date.isoformat(),
            },
        ).json()
        disabled_task = self.client.post(
            "/api/tasks",
            json={
                "title": "No automatic reminder",
                "description": "Opted out",
                "due_date": due_date.isoformat(),
                "auto_reminder": False,
            },
        ).json()
        reminders = self.client.get("/api/reminders").json()

        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0]["task_id"], automatic_task["task_id"])
        self.assertNotEqual(reminders[0]["task_id"], disabled_task["task_id"])
        self.assertEqual(
            datetime.fromisoformat(reminders[0]["reminder_time"]),
            due_date - timedelta(minutes=20),
        )

    def test_invalid_times_missing_tasks_and_invalid_snooze_are_rejected(self) -> None:
        task_id = str(uuid4())
        missing_task = self.client.post(
            "/api/reminders",
            json={
                "task_id": task_id,
                "reminder_time": datetime.now(timezone.utc).isoformat(),
            },
        )
        task = self._create_task()
        naive_time = self.client.post(
            "/api/reminders",
            json={
                "task_id": task["task_id"],
                "reminder_time": "2026-12-24T17:00:00",
            },
        )
        invalid_snooze = self.client.post(
            f"/api/reminders/{uuid4()}/snooze",
            json={"minutes": 10},
        )
        self.assertEqual(missing_task.status_code, 404)
        self.assertEqual(naive_time.status_code, 422)
        self.assertEqual(invalid_snooze.status_code, 422)


if __name__ == "__main__":
    unittest.main()
