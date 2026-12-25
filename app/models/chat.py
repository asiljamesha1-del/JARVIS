"""HTTP request and response models for conversations."""

from pydantic import BaseModel, Field, field_validator
from uuid import UUID

from app.models.conversation import MessageRole


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12_000)
    session_id: UUID | None = None

    @field_validator("message")
    @classmethod
    def reject_blank_message(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must contain non-whitespace characters")
        return value


class ChatResponse(BaseModel):
    assistant: str
    response: str
    session_id: UUID


class MessageResponse(BaseModel):
    id: int
    role: MessageRole
    content: str
    created_at: str


class HistoryResponse(BaseModel):
    session_id: UUID
    messages: list[MessageResponse]


class SessionResponse(BaseModel):
    session_id: UUID
    created_at: str
    updated_at: str


class DeleteSessionResponse(BaseModel):
    session_id: UUID
    deleted: bool
