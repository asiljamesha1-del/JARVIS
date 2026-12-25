"""Reminder scheduler claim, delivery, and restart behavior."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from app.models.reminder import NotificationStatus, ReminderStatus
from app.models.task import TaskPriority
from app.reminders.notifications import NotificationError
from app.reminders.scheduler import ReminderScheduler
from app.reminders.sqlite_repository import SQLiteReminderRepository
from app.services.database_service import SQLiteConversationDatabase
from app.tasks.sqlite_repository import SQLiteTaskRepository


class RecordingNotifier:
    def __init__(self, *, failure: bool = False) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self.failure = failure

    def notify(self, reminder, task) -> None:
        if self.failure:
            raise NotificationError("test notification failure")
        self.calls.append((reminder.id, task.title, reminder.message))


class ReminderSchedulerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "jarvis.sqlite3"
        self.conversations = SQLiteConversationDatabase(self.database_path)
        self.tasks = SQLiteTaskRepository(self.database_path)
        self.reminders = SQLiteReminderRepository(self.database_path)
        await self.conversations.initialize()
        await self.tasks.initialize()
        await self.reminders.initialize()

    async def asyncTearDown(self) -> None:
        self.temporary_directory.cleanup()

    async def _create_due_reminder(self) -> tuple[str, str]:
        due_date = datetime.now(timezone.utc) + timedelta(hours=1)
        task = await self.tasks.create_task(
            title="Notify me",
            description="Scheduler test task",
            due_date=due_date,
            priority=TaskPriority.MEDIUM,
        )
        reminder = await self.reminders.create_reminder(
            task_id=task.id,
            reminder_time=datetime.now(timezone.utc) - timedelta(seconds=1),
            message="Reminder test message.",
        )
        return task.id, reminder.id

    def _scheduler(
        self, notifier: RecordingNotifier
    ) -> ReminderScheduler:
        return ReminderScheduler(
            self.reminders,
            self.tasks,
            notifier,
            poll_interval_seconds=30,
            lease_seconds=90,
        )

    async def test_due_reminder_is_delivered_once_and_persisted(self) -> None:
        _, reminder_id = await self._create_due_reminder()
        notifier = RecordingNotifier()
        scheduler = self._scheduler(notifier)

        await scheduler._run_once()

        reminder = await self.reminders.get_reminder(reminder_id)
        self.assertEqual(len(notifier.calls), 1)
        self.assertEqual(notifier.calls[0][1], "Notify me")
        self.assertEqual(notifier.calls[0][2], "Reminder test message.")
        self.assertEqual(reminder.status, ReminderStatus.DELIVERED)
        self.assertEqual(
            reminder.notification_status, NotificationStatus.DELIVERED
        )
        self.assertIsNotNone(reminder.last_notification_at)

    async def test_second_scheduler_cannot_duplicate_delivery(self) -> None:
        await self._create_due_reminder()
        first_notifier = RecordingNotifier()
        second_notifier = RecordingNotifier()
        first = self._scheduler(first_notifier)
        second = self._scheduler(second_notifier)

        await first._run_once()
        await second._run_once()

        self.assertEqual(len(first_notifier.calls), 1)
        self.assertEqual(second_notifier.calls, [])

    async def test_restart_recovers_inflight_delivery_without_resending(self) -> None:
        _, reminder_id = await self._create_due_reminder()
        claimed = await self.reminders.claim_due_reminders(
            datetime.now(timezone.utc)
        )
        self.assertEqual(len(claimed), 1)
        notifier = RecordingNotifier()
        scheduler = self._scheduler(notifier)

        await scheduler._run_once()

        reminder = await self.reminders.get_reminder(reminder_id)
        history = await self.reminders.get_history()
        self.assertEqual(notifier.calls, [])
        self.assertEqual(reminder.notification_status, NotificationStatus.FAILED)
        self.assertIn(
            "interrupted", [event.event_type.value for event in history]
        )

    async def test_missing_task_is_recorded_and_reminder_cancelled(self) -> None:
        task_id, reminder_id = await self._create_due_reminder()
        await self.tasks.delete_task(task_id)
        scheduler = self._scheduler(RecordingNotifier())

        await scheduler._run_once()

        reminder = await self.reminders.get_reminder(reminder_id)
        history = await self.reminders.get_history()
        self.assertEqual(reminder.status, ReminderStatus.CANCELLED)
        self.assertEqual(
            reminder.notification_status, NotificationStatus.CANCELLED
        )
        self.assertIn(
            "task_missing", [event.event_type.value for event in history]
        )

    async def test_overdue_task_is_identified_in_notification(self) -> None:
        task = await self.tasks.create_task(
            title="Overdue work",
            description="Past deadline",
            due_date=datetime.now(timezone.utc) - timedelta(hours=1),
            priority=TaskPriority.HIGH,
        )
        await self.reminders.create_reminder(
            task_id=task.id,
            reminder_time=datetime.now(timezone.utc) - timedelta(seconds=1),
            message="Please review this task.",
        )
        notifier = RecordingNotifier()
        scheduler = self._scheduler(notifier)

        await scheduler._run_once()

        self.assertEqual(len(notifier.calls), 1)
        self.assertIn("This task is overdue.", notifier.calls[0][2])

    async def test_notification_failure_is_persisted(self) -> None:
        _, reminder_id = await self._create_due_reminder()
        scheduler = self._scheduler(RecordingNotifier(failure=True))

        await scheduler._run_once()

        reminder = await self.reminders.get_reminder(reminder_id)
        history = await self.reminders.get_history()
        self.assertEqual(reminder.status, ReminderStatus.SCHEDULED)
        self.assertEqual(reminder.notification_status, NotificationStatus.FAILED)
        self.assertIn("failed", [event.event_type.value for event in history])


if __name__ == "__main__":
    unittest.main()
