"""Storage interface for task management."""

from datetime import datetime
from typing import Mapping, Protocol

from app.models.task import (
    PendingTaskConfirmation,
    TaskPriority,
    TaskRecord,
    TaskStatus,
)


class TaskRepositoryError(Exception):
    """Raised when a task repository cannot complete an operation."""


class TaskRepository(Protocol):
    async def initialize(self) -> None: ...

    async def create_task(
        self,
        *,
        title: str,
        description: str,
        due_date: datetime | None,
        priority: TaskPriority | None,
    ) -> TaskRecord: ...

    async def get_task(self, task_id: str) -> TaskRecord | None: ...

    async def list_tasks(
        self, status: TaskStatus | None = None
    ) -> list[TaskRecord]: ...

    async def list_upcoming(self) -> list[TaskRecord]: ...

    async def list_overdue(self) -> list[TaskRecord]: ...

    async def update_task(
        self, task_id: str, updates: Mapping[str, object]
    ) -> TaskRecord | None: ...

    async def delete_task(self, task_id: str) -> bool: ...

    async def create_delete_confirmation(
        self,
        session_id: str,
        task_id: str,
        code: str,
        language: str,
        expires_at: datetime,
    ) -> None: ...

    async def get_delete_confirmation(
        self, session_id: str, now: datetime
    ) -> PendingTaskConfirmation | None: ...

    async def clear_delete_confirmation(self, session_id: str) -> None: ...
