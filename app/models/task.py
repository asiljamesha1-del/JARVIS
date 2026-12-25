"""Task domain models."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class TaskStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class TaskPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True, slots=True)
class TaskRecord:
    id: str
    title: str
    description: str
    status: TaskStatus
    priority: TaskPriority | None
    due_date: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class PendingTaskConfirmation:
    session_id: str
    task_id: str
    code: str
    language: str
    expires_at: datetime
