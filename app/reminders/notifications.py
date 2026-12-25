"""Platform-specific desktop notification providers."""

import os
import subprocess
from typing import Protocol

from app.models.reminder import ReminderRecord
from app.models.task import TaskRecord


class NotificationError(Exception):
    """Raised when a desktop notification cannot be displayed."""


class NotificationProvider(Protocol):
    def notify(self, reminder: ReminderRecord, task: TaskRecord) -> None: ...


class WindowsToastNotifier:
    def __init__(self, base_url: str = "http://127.0.0.1:8000") -> None:
        self.base_url = base_url.rstrip("/")

    def notify(self, reminder: ReminderRecord, task: TaskRecord) -> None:
        if os.name != "nt":
            raise NotificationError(
                "Windows desktop notifications are only available on Windows"
            )
        try:
            from winotify import Notification

            notification = Notification(
                app_id="JARVIS",
                title=task.title,
                msg=reminder.message,
                duration="long",
            )
            notification.add_actions(
                label="Open task",
                launch=f"{self.base_url}/api/tasks/{task.id}",
            )
            notification.show()
        except (
            ImportError,
            OSError,
            RuntimeError,
            ValueError,
            subprocess.SubprocessError,
        ) as exc:
            raise NotificationError(
                f"Windows toast notification failed: {exc}"
            ) from exc


class UnsupportedNotificationProvider:
    def notify(self, reminder: ReminderRecord, task: TaskRecord) -> None:
        raise NotificationError(
            "No desktop notification provider is configured for this platform"
        )


def default_notification_provider(
    base_url: str = "http://127.0.0.1:8000",
) -> NotificationProvider:
    if os.name == "nt":
        return WindowsToastNotifier(base_url)
    return UnsupportedNotificationProvider()
