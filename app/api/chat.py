"""Conversation and memory endpoints."""

import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status

from app.memory.repository import ConversationRepository
from app.models.chat import (
    ChatRequest,
    ChatResponse,
    DeleteSessionResponse,
    HistoryResponse,
    MessageResponse,
    SessionResponse,
)
from app.services.ai_service import (
    OllamaResponseError,
    OllamaUnavailableError,
    chat_with_jarvis,
)
from app.services.database_service import DatabaseError
from app.services.task_intent_service import TaskIntentError, extract_task_intent
from app.reminders.repository import ReminderRepositoryError
from app.reminders.service import ReminderServiceError
from app.tasks.repository import TaskRepositoryError


logger = logging.getLogger(__name__)
router = APIRouter()


def _database(request: Request) -> ConversationRepository:
    return request.app.state.database


@router.post("/api/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, request: Request) -> ChatResponse:
    database = _database(request)
    if payload.session_id is None:
        try:
            session_id = await database.create_session()
        except DatabaseError as exc:
            logger.exception("Could not create conversation session")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Conversation storage is unavailable.",
            ) from exc
    else:
        session_id = str(payload.session_id)
        try:
            session = await database.get_session(session_id)
        except DatabaseError as exc:
            logger.exception("Could not retrieve conversation session")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Conversation storage is unavailable.",
            ) from exc
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation session not found.",
            )

    try:
        await database.add_message(session_id, "user", payload.message)
        history = await database.get_messages(
            session_id, limit=request.app.state.settings.history_limit
        )
    except DatabaseError as exc:
        logger.exception("Could not load conversation context")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Conversation storage is unavailable.",
        ) from exc

    try:
        task_tool = request.app.state.task_tool
        reply = await task_tool.handle_delete_confirmation(
            session_id, payload.message
        )
        if reply is None:
            intent = await extract_task_intent(history)
            reply = await task_tool.execute(
                intent,
                session_id,
                payload.message,
            )
        if reply is None:
            reply = await chat_with_jarvis(history)
    except OllamaUnavailableError as exc:
        logger.warning("Ollama is unavailable for session %s", session_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": "The AI service is unavailable.",
                "session_id": session_id,
            },
        ) from exc
    except TaskIntentError as exc:
        logger.warning("Task intent could not be validated for session %s", session_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "message": "The request could not be safely interpreted.",
                "session_id": session_id,
            },
        ) from exc
    except TaskRepositoryError as exc:
        logger.exception("Task operation failed for session %s", session_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Task storage is unavailable.",
        ) from exc
    except (ReminderRepositoryError, ReminderServiceError) as exc:
        logger.exception("Reminder operation failed for session %s", session_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Reminder storage is unavailable.",
        ) from exc
    except OllamaResponseError as exc:
        logger.warning("Ollama returned an invalid response for session %s", session_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "message": "The AI service returned an invalid response.",
                "session_id": session_id,
            },
        ) from exc

    try:
        await database.add_message(session_id, "assistant", reply)
    except DatabaseError as exc:
        logger.exception("Could not save assistant response")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Conversation storage is unavailable.",
        ) from exc

    return ChatResponse(
        assistant="JARVIS",
        response=reply,
        session_id=UUID(session_id),
    )


@router.get("/api/history/{session_id}", response_model=HistoryResponse)
async def get_history(session_id: UUID, request: Request) -> HistoryResponse:
    database = _database(request)
    normalized_id = str(session_id)
    try:
        session = await database.get_session(normalized_id)
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation session not found.",
            )
        messages = await database.get_messages(normalized_id)
    except DatabaseError as exc:
        logger.exception("Could not retrieve conversation history")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Conversation storage is unavailable.",
        ) from exc

    return HistoryResponse(
        session_id=session_id,
        messages=[
            MessageResponse(
                id=message.id,
                role=message.role,
                content=message.content,
                created_at=message.created_at,
            )
            for message in messages
        ],
    )


@router.get("/api/sessions", response_model=list[SessionResponse])
async def get_sessions(request: Request) -> list[SessionResponse]:
    try:
        sessions = await _database(request).list_sessions()
    except DatabaseError as exc:
        logger.exception("Could not list conversation sessions")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Conversation storage is unavailable.",
        ) from exc

    return [
        SessionResponse(
            session_id=UUID(session.id),
            created_at=session.created_at,
            updated_at=session.updated_at,
        )
        for session in sessions
    ]


@router.delete(
    "/api/history/{session_id}", response_model=DeleteSessionResponse
)
async def delete_history(
    session_id: UUID, request: Request
) -> DeleteSessionResponse:
    normalized_id = str(session_id)
    try:
        deleted = await _database(request).delete_session(normalized_id)
    except DatabaseError as exc:
        logger.exception("Could not delete conversation history")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Conversation storage is unavailable.",
        ) from exc

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation session not found.",
        )
    return DeleteSessionResponse(session_id=session_id, deleted=True)
