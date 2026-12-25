"""Task creation workflow with persistent default-reminder coordination."""

import logging
from datetime import datetime

from app.models.task import TaskPriority, TaskRecord
from app.reminders.service import ReminderService, ReminderServiceError
from app.tasks.repository import TaskRepository, TaskRepositoryError


logger = logging.getLogger(__name__)


class TaskCreationError(TaskRepositoryError):
    """Raised when task creation and required reminder persistence fail."""


class TaskService:
    def __init__(
        self, tasks: TaskRepository, reminders: ReminderService
    ) -> None:
        self.tasks = tasks
        self.reminders = reminders

    async def create_task(
        self,
        *,
        title: str,
        description: str,
        due_date: datetime | None,
        priority: TaskPriority | None,
        auto_reminder: bool = True,
    ) -> TaskRecord:
        task = await self.tasks.create_task(
            title=title,
            description=description,
            due_date=due_date,
            priority=priority,
        )
        try:
            await self.reminders.create_default_for_task(
                task, enabled=auto_reminder
            )
        except ReminderServiceError as exc:
            try:
                rolled_back = await self.tasks.delete_task(task.id)
            except TaskRepositoryError:
                logger.exception(
                    "Could not roll back task %s after reminder creation failed",
                    task.id,
                )
                raise TaskCreationError(
                    "Task was created but its default reminder could not be saved"
                ) from exc
            if not rolled_back:
                logger.error(
                    "Task %s could not be rolled back after reminder failure",
                    task.id,
                )
            raise TaskCreationError(
                "Task creation was rolled back because its default reminder "
                "could not be saved"
            ) from exc
        return task
