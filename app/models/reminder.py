"""Reminder domain records."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class ReminderStatus(str, Enum):
    SCHEDULED = "scheduled"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class NotificationStatus(str, Enum):
    PENDING = "pending"
    DISPATCHING = "dispatching"
    DELIVERED = "delivered"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ReminderEventType(str, Enum):
    CREATED = "created"
    SNOOZED = "snoozed"
    CANCELLED = "cancelled"
    DISPATCHING = "dispatching"
    DELIVERED = "delivered"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    TASK_MISSING = "task_missing"
    TASK_INACTIVE = "task_inactive"


@dataclass(frozen=True, slots=True)
class ReminderRecord:
    id: str
    task_id: str
    reminder_time: datetime
    message: str
    status: ReminderStatus
    notification_status: NotificationStatus
    created_at: datetime
    snooze_count: int
    last_notification_at: datetime | None
    dispatch_started_at: datetime | None


@dataclass(frozen=True, slots=True)
class ReminderEventRecord:
    id: int
    reminder_id: str
    task_id: str
    event_type: ReminderEventType
    occurred_at: datetime
    details: str | None
