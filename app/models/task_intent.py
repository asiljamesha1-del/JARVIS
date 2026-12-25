"""Validated task intent returned by the local language model."""

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.task import TaskPriority, TaskStatus


class TaskAction(str, Enum):
    NONE = "none"
    CREATE = "create_task"
    LIST = "list_tasks"
    LIST_PENDING = "list_pending"
    UPCOMING = "list_upcoming"
    OVERDUE = "list_overdue"
    GET = "get_task"
    UPDATE = "update_task"
    COMPLETE = "complete_task"
    CANCEL = "cancel_task"
    DELETE = "delete_task"
    CREATE_REMINDER = "create_reminder"
    LIST_REMINDERS = "list_reminders"
    SNOOZE_REMINDER = "snooze_reminder"
    CANCEL_REMINDER = "cancel_reminder"


class TaskLanguage(str, Enum):
    ENGLISH = "english"
    TAMIL = "tamil"
    HINDI = "hindi"
    URDU = "urdu"
    TANGLISH = "tanglish"


class TaskIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: TaskAction
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    explicit_intent: bool = False
    language: TaskLanguage = TaskLanguage.ENGLISH
    task_reference: str | None = Field(default=None, max_length=200)
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=4_000)
    new_title: str | None = Field(default=None, max_length=200)
    new_description: str | None = Field(default=None, max_length=4_000)
    due_date_expression: str | None = Field(default=None, max_length=200)
    priority: TaskPriority | None = None
    status: TaskStatus | None = None
    clear_due_date: bool = False
    clear_priority: bool = False
    disable_auto_reminder: bool = False
    reminder_reference: str | None = Field(default=None, max_length=200)
    minutes_before: int | None = Field(default=None, ge=1, le=525_600)
    snooze_minutes: int | None = None

    @field_validator(
        "task_reference",
        "title",
        "description",
        "new_title",
        "new_description",
        "due_date_expression",
        "reminder_reference",
    )
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("snooze_minutes")
    @classmethod
    def validate_snooze_minutes(cls, value: int | None) -> int | None:
        if value is not None and value not in {5, 15, 30, 60}:
            raise ValueError("snooze_minutes must be 5, 15, 30, or 60")
        return value
