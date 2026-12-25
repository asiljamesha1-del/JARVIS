"""Tests for task management endpoints and SQLite persistence."""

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


class TaskApiTests(unittest.TestCase):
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
        self.client = self._open_client()
        self.addCleanup(self.temporary_directory.cleanup)
        self.addCleanup(self._close_client)

    def _open_client(self) -> TestClient:
        application = create_app(
            database=SQLiteConversationDatabase(self.database_path),
            settings=self.settings,
            task_repository=SQLiteTaskRepository(self.database_path),
            notification_provider=Mock(),
        )
        client = TestClient(application)
        client.__enter__()
        return client

    def _close_client(self) -> None:
        if self.client is not None:
            self.client.__exit__(None, None, None)

    def _create_task(
        self,
        *,
        title: str = "Prepare report",
        description: str = "Summarize project progress",
        due_date: datetime | None = None,
        priority: str | None = None,
    ) -> dict[str, object]:
        payload: dict[str, object] = {
            "title": title,
            "description": description,
        }
        if due_date is not None:
            payload["due_date"] = due_date.isoformat()
        if priority is not None:
            payload["priority"] = priority
        response = self.client.post("/api/tasks", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_create_retrieve_and_list_tasks(self) -> None:
        local_due_date = datetime(
            2027, 1, 5, 15, 30, tzinfo=timezone(timedelta(hours=5, minutes=30))
        )
        created = self._create_task(
            due_date=local_due_date,
            priority="high",
        )

        self.assertEqual(created["title"], "Prepare report")
        self.assertEqual(created["status"], "pending")
        self.assertEqual(created["priority"], "high")
        self.assertEqual(
            datetime.fromisoformat(created["due_date"]),
            local_due_date.astimezone(timezone.utc),
        )

        retrieved = self.client.get(f"/api/tasks/{created['task_id']}")
        listed = self.client.get("/api/tasks")
        self.assertEqual(retrieved.status_code, 200)
        self.assertEqual(retrieved.json()["task_id"], created["task_id"])
        self.assertEqual(len(listed.json()), 1)

    def test_update_details_and_mark_task_completed(self) -> None:
        created = self._create_task(
            due_date=datetime.now(timezone.utc) + timedelta(days=2),
            priority="high",
        )
        updated = self.client.patch(
            f"/api/tasks/{created['task_id']}",
            json={
                "title": "Submit report",
                "description": "Send the final version",
                "priority": "low",
                "status": "in_progress",
                "due_date": None,
            },
        )

        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["title"], "Submit report")
        self.assertEqual(updated.json()["description"], "Send the final version")
        self.assertEqual(updated.json()["priority"], "low")
        self.assertEqual(updated.json()["status"], "in_progress")
        self.assertIsNone(updated.json()["due_date"])

        completed = self.client.patch(
            f"/api/tasks/{created['task_id']}",
            json={"status": "completed"},
        )
        self.assertEqual(completed.status_code, 200)
        self.assertEqual(completed.json()["status"], "completed")

    def test_upcoming_and_overdue_only_include_active_tasks(self) -> None:
        now = datetime.now().astimezone()
        past_due = now - timedelta(hours=2)
        future_due = now + timedelta(days=2)

        overdue_pending = self._create_task(
            title="Overdue pending",
            due_date=past_due,
        )
        overdue_in_progress = self._create_task(
            title="Overdue in progress",
            due_date=past_due,
        )
        self.client.patch(
            f"/api/tasks/{overdue_in_progress['task_id']}",
            json={"status": "in_progress"},
        )
        upcoming = self._create_task(
            title="Upcoming",
            due_date=future_due,
        )
        completed = self._create_task(
            title="Completed overdue",
            due_date=past_due,
        )
        self.client.patch(
            f"/api/tasks/{completed['task_id']}",
            json={"status": "completed"},
        )
        cancelled = self._create_task(
            title="Cancelled upcoming",
            due_date=future_due,
        )
        self.client.patch(
            f"/api/tasks/{cancelled['task_id']}",
            json={"status": "cancelled"},
        )
        self._create_task(title="No due date")

        overdue_response = self.client.get("/api/tasks/overdue")
        upcoming_response = self.client.get("/api/tasks/upcoming")

        self.assertEqual(overdue_response.status_code, 200)
        self.assertEqual(upcoming_response.status_code, 200)
        self.assertEqual(
            {task["task_id"] for task in overdue_response.json()},
            {overdue_pending["task_id"], overdue_in_progress["task_id"]},
        )
        self.assertEqual(
            {task["task_id"] for task in upcoming_response.json()},
            {upcoming["task_id"]},
        )

    def test_delete_removes_task(self) -> None:
        created = self._create_task()

        deleted = self.client.delete(f"/api/tasks/{created['task_id']}")

        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(
            self.client.get(f"/api/tasks/{created['task_id']}").status_code,
            404,
        )
        self.assertEqual(self.client.get("/api/tasks").json(), [])

    def test_invalid_ids_and_task_data_return_validation_errors(self) -> None:
        invalid_id = self.client.get("/api/tasks/not-a-uuid")
        unknown_id = self.client.get(f"/api/tasks/{uuid4()}")
        empty_title = self.client.post(
            "/api/tasks",
            json={"title": "  ", "description": "A valid description"},
        )
        invalid_priority = self.client.post(
            "/api/tasks",
            json={
                "title": "Valid title",
                "description": "Valid description",
                "priority": "urgent",
            },
        )
        naive_due_date = self.client.post(
            "/api/tasks",
            json={
                "title": "Valid title",
                "description": "Valid description",
                "due_date": "2027-01-05T15:30:00",
            },
        )
        empty_patch = self.client.patch(
            f"/api/tasks/{uuid4()}",
            json={},
        )

        self.assertEqual(invalid_id.status_code, 422)
        self.assertEqual(unknown_id.status_code, 404)
        self.assertEqual(empty_title.status_code, 422)
        self.assertEqual(invalid_priority.status_code, 422)
        self.assertEqual(naive_due_date.status_code, 422)
        self.assertEqual(empty_patch.status_code, 422)

    def test_tasks_persist_after_application_restart(self) -> None:
        created = self._create_task(
            title="Persist task",
            due_date=datetime.now(timezone.utc) + timedelta(days=1),
            priority="medium",
        )
        self.client.__exit__(None, None, None)
        self.client = self._open_client()

        retrieved = self.client.get(f"/api/tasks/{created['task_id']}")

        self.assertEqual(retrieved.status_code, 200)
        self.assertEqual(retrieved.json()["title"], "Persist task")
        self.assertEqual(retrieved.json()["priority"], "medium")


if __name__ == "__main__":
    unittest.main()
