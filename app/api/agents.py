"""Agent discovery, execution, approval, and run-history endpoints."""

import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.agents.registry import AgentRegistry
from app.agents.run_repository import AgentRunRepositoryError
from app.models.agent import (
    AgentApprovalRequest,
    AgentDescriptor,
    AgentExecuteRequest,
    AgentRun,
    AgentRunStatus,
)
from app.services.database_service import DatabaseError
from app.services.orchestrator import (
    AgentOrchestrator,
    AgentRunConflictError,
    AgentRunNotFoundError,
    AgentSessionNotFoundError,
)


logger = logging.getLogger(__name__)
router = APIRouter(tags=["agents"])


def _registry(request: Request) -> AgentRegistry:
    return request.app.state.agent_registry


def _orchestrator(request: Request) -> AgentOrchestrator:
    return request.app.state.agent_orchestrator


def _storage_error(exc: Exception) -> HTTPException:
    logger.error("Agent run storage operation failed: %s", type(exc).__name__)
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Agent execution storage is unavailable.",
    )


def _run_error(exc: AgentRunConflictError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=str(exc),
    )


@router.get("/api/agents", response_model=list[AgentDescriptor])
async def list_agents(request: Request) -> list[AgentDescriptor]:
    return _registry(request).list_agents()


@router.get("/api/agents/{agent_id}", response_model=AgentDescriptor)
async def get_agent(agent_id: str, request: Request) -> AgentDescriptor:
    descriptor = _registry(request).get_descriptor(agent_id)
    if descriptor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent not found.",
        )
    return descriptor


@router.post(
    "/api/agent/execute",
    response_model=AgentRun,
    status_code=status.HTTP_202_ACCEPTED,
)
async def execute_agent(
    payload: AgentExecuteRequest, request: Request
) -> AgentRun:
    try:
        return await _orchestrator(request).submit(
            payload.request,
            payload.session_id,
        )
    except AgentSessionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (DatabaseError, AgentRunRepositoryError) as exc:
        raise _storage_error(exc) from exc


@router.get("/api/agent/runs", response_model=list[AgentRun])
async def list_agent_runs(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    run_status: AgentRunStatus | None = Query(default=None, alias="status"),
) -> list[AgentRun]:
    try:
        return await _orchestrator(request).list_runs(
            limit=limit,
            status=run_status,
        )
    except AgentRunRepositoryError as exc:
        raise _storage_error(exc) from exc


@router.get("/api/agent/runs/{run_id}", response_model=AgentRun)
async def get_agent_run(run_id: UUID, request: Request) -> AgentRun:
    try:
        return await _orchestrator(request).get_run(run_id)
    except AgentRunNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except AgentRunRepositoryError as exc:
        raise _storage_error(exc) from exc


@router.post("/api/agent/runs/{run_id}/cancel", response_model=AgentRun)
async def cancel_agent_run(run_id: UUID, request: Request) -> AgentRun:
    try:
        return await _orchestrator(request).cancel(run_id)
    except AgentRunNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except AgentRunConflictError as exc:
        raise _run_error(exc) from exc
    except AgentRunRepositoryError as exc:
        raise _storage_error(exc) from exc


@router.post(
    "/api/agent/runs/{run_id}/approve",
    response_model=AgentRun,
    status_code=status.HTTP_202_ACCEPTED,
)
async def approve_agent_run(
    run_id: UUID,
    payload: AgentApprovalRequest,
    request: Request,
) -> AgentRun:
    if payload.approved is not True:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Explicit approval is required.",
        )
    try:
        return await _orchestrator(request).approve(run_id)
    except AgentRunNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except AgentRunConflictError as exc:
        raise _run_error(exc) from exc
    except AgentRunRepositoryError as exc:
        raise _storage_error(exc) from exc


@router.post("/api/agent/runs/{run_id}/reject", response_model=AgentRun)
async def reject_agent_run(
    run_id: UUID,
    request: Request,
) -> AgentRun:
    try:
        return await _orchestrator(request).reject(run_id)
    except AgentRunNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except AgentRunConflictError as exc:
        raise _run_error(exc) from exc
    except AgentRunRepositoryError as exc:
        raise _storage_error(exc) from exc

