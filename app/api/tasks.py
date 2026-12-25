"""Task management API endpoints."""

import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.models.task import TaskRecord
from app.models.task_schemas import TaskCreate, TaskPatch, TaskResponse
from app.reminders.repository import ReminderRepositoryError
from app.services.task_service import TaskCreationError
from app.tasks.repository import TaskRepository, TaskRepositoryError


logger = logging.getLogger(__name__)
router = APIRouter()


def _repository(request: Request) -> TaskRepository:
    return request.app.state.task_repository


def _response(task: TaskRecord) -> TaskResponse:
    return TaskResponse(
        task_id=UUID(task.id),
        title=task.title,
        description=task.description,
        status=task.status,
        priority=task.priority,
        due_date=task.due_date,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _storage_error() -> HTTPException:
    logger.exception("Task storage operation failed")
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Task storage is unavailable.",
    )


@router.post(
    "/api/tasks",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_task(payload: TaskCreate, request: Request) -> TaskResponse:
    try:
        task = await request.app.state.task_service.create_task(
            title=payload.title,
            description=payload.description,
            due_date=payload.due_date,
            priority=payload.priority,
            auto_reminder=payload.auto_reminder,
        )
    except (TaskRepositoryError, ReminderRepositoryError) as exc:
        raise _storage_error() from exc
    return _response(task)


@router.get("/api/tasks", response_model=list[TaskResponse])
async def list_tasks(request: Request) -> list[TaskResponse]:
    try:
        tasks = await _repository(request).list_tasks()
    except TaskRepositoryError as exc:
        raise _storage_error() from exc
    return [_response(task) for task in tasks]


@router.get("/api/tasks/upcoming", response_model=list[TaskResponse])
async def list_upcoming_tasks(request: Request) -> list[TaskResponse]:
    try:
        tasks = await _repository(request).list_upcoming()
    except TaskRepositoryError as exc:
        raise _storage_error() from exc
    return [_response(task) for task in tasks]


@router.get("/api/tasks/overdue", response_model=list[TaskResponse])
async def list_overdue_tasks(request: Request) -> list[TaskResponse]:
    try:
        tasks = await _repository(request).list_overdue()
    except TaskRepositoryError as exc:
        raise _storage_error() from exc
    return [_response(task) for task in tasks]


@router.get("/api/tasks/{task_id}", response_model=TaskResponse)
async def get_task(task_id: UUID, request: Request) -> TaskResponse:
    try:
        task = await _repository(request).get_task(str(task_id))
    except TaskRepositoryError as exc:
        raise _storage_error() from exc
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found.",
        )
    return _response(task)


@router.patch("/api/tasks/{task_id}", response_model=TaskResponse)
async def update_task(
    task_id: UUID, payload: TaskPatch, request: Request
) -> TaskResponse:
    try:
        task = await _repository(request).update_task(
            str(task_id), payload.model_dump(exclude_unset=True)
        )
    except TaskRepositoryError as exc:
        raise _storage_error() from exc
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found.",
        )
    return _response(task)


@router.delete("/api/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(task_id: UUID, request: Request) -> Response:
    try:
        deleted = await _repository(request).delete_task(str(task_id))
    except TaskRepositoryError as exc:
        raise _storage_error() from exc
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
