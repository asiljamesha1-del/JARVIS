"""Persistence interface for reminder scheduling and history."""

from datetime import datetime
from typing import Protocol

from app.models.reminder import ReminderEventRecord, ReminderRecord, ReminderStatus


class ReminderRepositoryError(Exception):
    """Raised when reminder persistence cannot complete an operation."""


class ReminderAlreadyExistsError(ReminderRepositoryError):
    """Raised when an equivalent active reminder already exists."""


class ReminderRepository(Protocol):
    async def initialize(self) -> None: ...

    async def find_reminder(
        self, task_id: str, reminder_time: datetime
    ) -> ReminderRecord | None: ...

    async def create_reminder(
        self, *, task_id: str, reminder_time: datetime, message: str
    ) -> ReminderRecord: ...

    async def get_reminder(self, reminder_id: str) -> ReminderRecord | None: ...

    async def list_reminders(
        self, status: ReminderStatus | None = None
    ) -> list[ReminderRecord]: ...

    async def get_history(self, limit: int = 100) -> list[ReminderEventRecord]: ...

    async def snooze_reminder(
        self, reminder_id: str, reminder_time: datetime, minutes: int
    ) -> ReminderRecord | None: ...

    async def cancel_reminder(self, reminder_id: str) -> ReminderRecord | None: ...

    async def claim_due_reminders(
        self, now: datetime, limit: int = 50
    ) -> list[ReminderRecord]: ...

    async def mark_delivered(
        self, reminder_id: str, delivered_at: datetime
    ) -> bool: ...

    async def mark_failed(
        self, reminder_id: str, failed_at: datetime, details: str
    ) -> bool: ...

    async def mark_task_unavailable(
        self, reminder_id: str, occurred_at: datetime, task_exists: bool
    ) -> bool: ...

    async def recover_interrupted(self, occurred_at: datetime) -> int: ...

    async def acquire_scheduler_lease(
        self, owner_id: str, now: datetime, expires_at: datetime
    ) -> bool: ...

    async def release_scheduler_lease(self, owner_id: str) -> None: ...
