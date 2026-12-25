"""Reminder management API endpoints."""

import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.models.reminder import ReminderEventRecord, ReminderRecord, ReminderStatus
from app.models.reminder_schemas import (
    ReminderCreate,
    ReminderEventResponse,
    ReminderResponse,
    SnoozeRequest,
)
from app.reminders.repository import ReminderRepositoryError
from app.reminders.service import (
    ReminderConflictError,
    ReminderNotFoundError,
    ReminderServiceError,
    ReminderTaskNotFoundError,
)
from app.tasks.repository import TaskRepositoryError


logger = logging.getLogger(__name__)
router = APIRouter()


async def _response(request: Request, reminder: ReminderRecord) -> ReminderResponse:
    try:
        task = await request.app.state.task_repository.get_task(reminder.task_id)
    except TaskRepositoryError as exc:
        raise _storage_error("Task") from exc
    return ReminderResponse(
        reminder_id=UUID(reminder.id),
        task_id=UUID(reminder.task_id),
        task_title=task.title if task is not None else None,
        reminder_time=reminder.reminder_time,
        message=reminder.message,
        status=reminder.status,
        notification_status=reminder.notification_status,
        created_at=reminder.created_at,
        snooze_count=reminder.snooze_count,
        last_notification_at=reminder.last_notification_at,
    )


def _event_response(event: ReminderEventRecord) -> ReminderEventResponse:
    return ReminderEventResponse(
        event_id=event.id,
        reminder_id=UUID(event.reminder_id),
        task_id=UUID(event.task_id),
        event_type=event.event_type,
        occurred_at=event.occurred_at,
        details=event.details,
    )


def _storage_error(resource: str = "Reminder") -> HTTPException:
    logger.exception("%s storage operation failed", resource)
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=f"{resource} storage is unavailable.",
    )


def _service_error(exc: ReminderServiceError) -> HTTPException:
    if isinstance(exc, (ReminderNotFoundError, ReminderTaskNotFoundError)):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ReminderConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    logger.exception("Reminder operation failed")
    return HTTPException(
        status_code=503,
        detail="Reminder storage is unavailable.",
    )


@router.post(
    "/api/reminders",
    response_model=ReminderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_reminder(
    payload: ReminderCreate, request: Request
) -> ReminderResponse:
    try:
        reminder = await request.app.state.reminder_service.create_reminder(
            task_id=str(payload.task_id),
            reminder_time=payload.reminder_time,
            minutes_before=payload.minutes_before,
            message=payload.message,
        )
        return await _response(request, reminder)
    except ReminderServiceError as exc:
        raise _service_error(exc) from exc
    except ReminderRepositoryError as exc:
        raise _storage_error() from exc


@router.get("/api/reminders", response_model=list[ReminderResponse])
async def list_reminders(
    request: Request,
    reminder_status: ReminderStatus | None = Query(
        default=ReminderStatus.SCHEDULED, alias="status"
    ),
) -> list[ReminderResponse]:
    try:
        reminders = await request.app.state.reminder_service.list_reminders(
            reminder_status
        )
        return [await _response(request, item) for item in reminders]
    except (ReminderServiceError, ReminderRepositoryError) as exc:
        raise _storage_error() from exc


@router.get("/api/reminders/history", response_model=list[ReminderEventResponse])
async def reminder_history(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[ReminderEventResponse]:
    try:
        events = await request.app.state.reminder_service.get_history(limit)
        return [_event_response(event) for event in events]
    except (ReminderServiceError, ReminderRepositoryError) as exc:
        raise _storage_error() from exc


@router.get(
    "/api/reminders/{reminder_id}", response_model=ReminderResponse
)
async def get_reminder(reminder_id: UUID, request: Request) -> ReminderResponse:
    try:
        reminder = await request.app.state.reminder_service.get_reminder(
            str(reminder_id)
        )
        return await _response(request, reminder)
    except ReminderServiceError as exc:
        raise _service_error(exc) from exc
    except ReminderRepositoryError as exc:
        raise _storage_error() from exc


@router.post(
    "/api/reminders/{reminder_id}/snooze",
    response_model=ReminderResponse,
)
async def snooze_reminder(
    reminder_id: UUID, payload: SnoozeRequest, request: Request
) -> ReminderResponse:
    try:
        reminder = await request.app.state.reminder_service.snooze_reminder(
            str(reminder_id), payload.minutes
        )
        return await _response(request, reminder)
    except ReminderServiceError as exc:
        raise _service_error(exc) from exc
    except ReminderRepositoryError as exc:
        raise _storage_error() from exc


@router.post(
    "/api/reminders/{reminder_id}/cancel",
    response_model=ReminderResponse,
)
async def cancel_reminder(
    reminder_id: UUID, request: Request
) -> ReminderResponse:
    try:
        reminder = await request.app.state.reminder_service.cancel_reminder(
            str(reminder_id)
        )
        return await _response(request, reminder)
    except ReminderServiceError as exc:
        raise _service_error(exc) from exc
    except ReminderRepositoryError as exc:
        raise _storage_error() from exc
