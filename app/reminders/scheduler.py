"""Persistent asynchronous reminder dispatcher."""

import asyncio
import logging
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.models.reminder import ReminderRecord
from app.models.task import TaskStatus
from app.reminders.notifications import NotificationError, NotificationProvider
from app.reminders.repository import ReminderRepository, ReminderRepositoryError
from app.tasks.repository import TaskRepository, TaskRepositoryError


logger = logging.getLogger(__name__)


class ReminderScheduler:
    def __init__(
        self,
        reminders: ReminderRepository,
        tasks: TaskRepository,
        notifier: NotificationProvider,
        *,
        poll_interval_seconds: float,
        lease_seconds: int,
    ) -> None:
        self.reminders = reminders
        self.tasks = tasks
        self.notifier = notifier
        self.poll_interval_seconds = poll_interval_seconds
        self.lease_seconds = lease_seconds
        self.owner_id = str(uuid4())
        self._stop_event = asyncio.Event()
        self._is_leader = False

    async def run(self) -> None:
        logger.info("Reminder scheduler started")
        try:
            while not self._stop_event.is_set():
                try:
                    await self._run_once()
                except Exception:
                    logger.exception("Unexpected reminder scheduler error")
                    self._is_leader = False
                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(),
                        timeout=self.poll_interval_seconds,
                    )
                except TimeoutError:
                    pass
        except asyncio.CancelledError:
            raise
        finally:
            try:
                await self.reminders.release_scheduler_lease(self.owner_id)
            except ReminderRepositoryError:
                logger.exception("Could not release reminder scheduler lease")
            logger.info("Reminder scheduler stopped")

    def stop(self) -> None:
        self._stop_event.set()

    async def _run_once(self) -> None:
        now = datetime.now(timezone.utc)
        try:
            acquired = await self.reminders.acquire_scheduler_lease(
                self.owner_id,
                now,
                now + timedelta(seconds=self.lease_seconds),
            )
            if not acquired:
                self._is_leader = False
                return
            became_leader = not self._is_leader
            self._is_leader = True
            if became_leader:
                interrupted = await self.reminders.recover_interrupted(now)
                if interrupted:
                    logger.error(
                        "Recovered %s interrupted reminder deliveries; "
                        "they were not resent to avoid duplicate notifications",
                        interrupted,
                    )
            overdue_tasks = await self.tasks.list_overdue()
            if overdue_tasks:
                logger.debug("Detected %d overdue tasks", len(overdue_tasks))
            due_reminders = await self.reminders.claim_due_reminders(now)
            for reminder in due_reminders:
                await self._dispatch(reminder, now)
        except (ReminderRepositoryError, TaskRepositoryError):
            logger.exception("Reminder scheduler storage operation failed")
            self._is_leader = False

    async def _dispatch(
        self, reminder: ReminderRecord, now: datetime
    ) -> None:
        try:
            task = await self.tasks.get_task(reminder.task_id)
            if task is None:
                await self.reminders.mark_task_unavailable(
                    reminder.id, now, task_exists=False
                )
                logger.warning(
                    "Cancelled reminder %s because task %s no longer exists",
                    reminder.id,
                    reminder.task_id,
                )
                return
            if task.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED}:
                await self.reminders.mark_task_unavailable(
                    reminder.id, now, task_exists=True
                )
                return

            message = reminder.message
            if task.due_date is not None and task.due_date <= now:
                message = f"This task is overdue. {message}"
            await asyncio.to_thread(
                self.notifier.notify, replace(reminder, message=message), task
            )
            delivered = await self.reminders.mark_delivered(
                reminder.id, datetime.now(timezone.utc)
            )
            if not delivered:
                logger.error(
                    "Notification was shown but reminder %s could not be marked "
                    "delivered",
                    reminder.id,
                )
        except NotificationError as exc:
            logger.error(
                "Could not deliver reminder %s: %s", reminder.id, exc
            )
            try:
                await self.reminders.mark_failed(
                    reminder.id,
                    datetime.now(timezone.utc),
                    f"{type(exc).__name__}: {exc}",
                )
            except ReminderRepositoryError:
                logger.exception(
                    "Could not persist failed delivery for reminder %s",
                    reminder.id,
                )
