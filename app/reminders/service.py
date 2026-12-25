"""Validated reminder operations and automatic reminder creation."""

from datetime import datetime, timedelta, timezone

from app.models.reminder import ReminderEventRecord, ReminderRecord, ReminderStatus
from app.models.task import TaskRecord, TaskStatus
from app.reminders.repository import (
    ReminderAlreadyExistsError,
    ReminderRepository,
    ReminderRepositoryError,
)
from app.tasks.repository import TaskRepository, TaskRepositoryError


class ReminderServiceError(Exception):
    """Raised when a reminder operation cannot be completed safely."""


class ReminderNotFoundError(ReminderServiceError):
    """Raised when the requested reminder does not exist."""


class ReminderTaskNotFoundError(ReminderServiceError):
    """Raised when a reminder references a missing task."""


class ReminderConflictError(ReminderServiceError):
    """Raised when a reminder state does not allow the requested operation."""


class ReminderService:
    def __init__(
        self,
        reminders: ReminderRepository,
        tasks: TaskRepository,
        *,
        default_reminder_minutes: int,
        auto_reminders_enabled: bool,
    ) -> None:
        self.reminders = reminders
        self.tasks = tasks
        self.default_reminder_minutes = default_reminder_minutes
        self.auto_reminders_enabled = auto_reminders_enabled

    async def create_reminder(
        self,
        *,
        task_id: str,
        reminder_time: datetime | None = None,
        minutes_before: int | None = None,
        message: str | None = None,
    ) -> ReminderRecord:
        task = await self._get_active_task(task_id)
        if reminder_time is not None and minutes_before is not None:
            raise ReminderConflictError(
                "Provide a reminder time or a lead time, not both"
            )
        if reminder_time is None:
            lead_minutes = (
                minutes_before
                if minutes_before is not None
                else self.default_reminder_minutes
            )
            if task.due_date is None:
                raise ReminderConflictError(
                    "A task due date is required when using minutes_before"
                )
            reminder_time = task.due_date - timedelta(minutes=lead_minutes)
        if reminder_time.tzinfo is None or reminder_time.utcoffset() is None:
            raise ReminderConflictError("Reminder time must include a timezone")
        try:
            existing = await self.reminders.find_reminder(
                task_id, reminder_time
            )
        except ReminderRepositoryError as exc:
            raise ReminderServiceError(
                "Could not check for duplicate reminder"
            ) from exc
        if existing is not None:
            raise ReminderConflictError(
                "A reminder already exists for this task and time"
            )
        try:
            return await self.reminders.create_reminder(
                task_id=task_id,
                reminder_time=reminder_time,
                message=message or "This task is due soon.",
            )
        except ReminderAlreadyExistsError as exc:
            raise ReminderConflictError(
                "An active reminder already exists for this task and time"
            ) from exc
        except ReminderRepositoryError as exc:
            raise ReminderServiceError("Could not save reminder") from exc

    async def create_default_for_task(
        self, task: TaskRecord, *, enabled: bool = True
    ) -> ReminderRecord | None:
        if (
            not enabled
            or not self.auto_reminders_enabled
            or task.due_date is None
        ):
            return None
        reminder_time = task.due_date - timedelta(
            minutes=self.default_reminder_minutes
        )
        try:
            existing = await self.reminders.find_reminder(task.id, reminder_time)
        except ReminderRepositoryError as exc:
            raise ReminderServiceError(
                "Could not check for a duplicate default reminder"
            ) from exc
        if existing is not None:
            return existing
        try:
            return await self.reminders.create_reminder(
                task_id=task.id,
                reminder_time=reminder_time,
                message="This task is due soon.",
            )
        except ReminderAlreadyExistsError:
            try:
                existing = await self.reminders.find_reminder(
                    task.id, reminder_time
                )
            except ReminderRepositoryError as exc:
                raise ReminderServiceError(
                    "Could not check for a duplicate default reminder"
                ) from exc
            if existing is not None:
                return existing
            raise
        except ReminderRepositoryError as exc:
            raise ReminderServiceError(
                "Could not save default reminder"
            ) from exc

    async def get_reminder(self, reminder_id: str) -> ReminderRecord:
        reminder = await self.reminders.get_reminder(reminder_id)
        if reminder is None:
            raise ReminderNotFoundError("Reminder not found")
        return reminder

    async def list_reminders(
        self, status: ReminderStatus | None = ReminderStatus.SCHEDULED
    ) -> list[ReminderRecord]:
        return await self.reminders.list_reminders(status)

    async def get_history(self, limit: int = 100) -> list[ReminderEventRecord]:
        return await self.reminders.get_history(limit)

    async def snooze_reminder(
        self, reminder_id: str, minutes: int
    ) -> ReminderRecord:
        reminder = await self.get_reminder(reminder_id)
        if reminder.status is ReminderStatus.CANCELLED:
            raise ReminderConflictError("A cancelled reminder cannot be snoozed")
        if reminder.notification_status.value == "dispatching":
            raise ReminderConflictError("The reminder is currently being delivered")
        try:
            task = await self.tasks.get_task(reminder.task_id)
        except TaskRepositoryError as exc:
            raise ReminderServiceError(
                "Could not retrieve the reminder's task"
            ) from exc
        if task is None:
            await self.reminders.cancel_reminder(reminder_id)
            raise ReminderTaskNotFoundError("The reminder's task was deleted")
        if task.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED}:
            await self.reminders.cancel_reminder(reminder_id)
            raise ReminderConflictError("The reminder's task is no longer active")
        reminder_time = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        try:
            updated = await self.reminders.snooze_reminder(
                reminder_id, reminder_time, minutes
            )
        except ReminderAlreadyExistsError as exc:
            raise ReminderConflictError(
                "Snoozing would duplicate an active reminder"
            ) from exc
        if updated is None:
            raise ReminderConflictError("The reminder can no longer be snoozed")
        return updated

    async def cancel_reminder(self, reminder_id: str) -> ReminderRecord:
        reminder = await self.get_reminder(reminder_id)
        if reminder.status is not ReminderStatus.SCHEDULED:
            raise ReminderConflictError("Only scheduled reminders can be cancelled")
        if reminder.notification_status.value == "dispatching":
            raise ReminderConflictError("The reminder is currently being delivered")
        cancelled = await self.reminders.cancel_reminder(reminder_id)
        if cancelled is None:
            raise ReminderConflictError("The reminder can no longer be cancelled")
        return cancelled

    async def _get_active_task(self, task_id: str) -> TaskRecord:
        try:
            task = await self.tasks.get_task(task_id)
        except TaskRepositoryError as exc:
            raise ReminderServiceError("Could not retrieve task") from exc
        if task is None:
            raise ReminderTaskNotFoundError("Task not found")
        if task.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED}:
            raise ReminderConflictError("Cannot remind for an inactive task")
        return task
