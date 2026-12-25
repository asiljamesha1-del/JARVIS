"""Request and response models for reminders."""

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.reminder import NotificationStatus, ReminderEventType, ReminderStatus


class ReminderCreate(BaseModel):
    task_id: UUID
    reminder_time: datetime | None = None
    minutes_before: int | None = Field(default=None, ge=1, le=525_600)
    message: str | None = Field(default=None, max_length=500)

    @field_validator("reminder_time")
    @classmethod
    def require_aware_reminder_time(
        cls, value: datetime | None
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reminder_time must include a timezone offset")
        return value.astimezone(timezone.utc)

    @field_validator("message")
    @classmethod
    def normalize_message(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("message must contain non-whitespace characters")
        return normalized

    @model_validator(mode="after")
    def validate_time_options(self) -> "ReminderCreate":
        if self.reminder_time is not None and self.minutes_before is not None:
            raise ValueError("provide reminder_time or minutes_before, not both")
        return self


class SnoozeRequest(BaseModel):
    minutes: Literal[5, 15, 30, 60] = 5


class ReminderResponse(BaseModel):
    reminder_id: UUID
    task_id: UUID
    task_title: str | None
    reminder_time: datetime
    message: str
    status: ReminderStatus
    notification_status: NotificationStatus
    created_at: datetime
    snooze_count: int
    last_notification_at: datetime | None


class ReminderEventResponse(BaseModel):
    event_id: int
    reminder_id: UUID
    task_id: UUID
    event_type: ReminderEventType
    occurred_at: datetime
    details: str | None
