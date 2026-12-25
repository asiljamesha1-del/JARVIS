"""Persistence interface for conversation memory backends."""

from typing import Protocol

from app.models.conversation import (
    ConversationMessage,
    ConversationSession,
    MessageRole,
)


class ConversationRepository(Protocol):
    async def initialize(self) -> None: ...

    async def create_session(self) -> str: ...

    async def get_session(self, session_id: str) -> ConversationSession | None: ...

    async def list_sessions(self) -> list[ConversationSession]: ...

    async def add_message(
        self, session_id: str, role: MessageRole, content: str
    ) -> ConversationMessage: ...

    async def get_messages(
        self, session_id: str, limit: int | None = None
    ) -> list[ConversationMessage]: ...

    async def delete_session(self, session_id: str) -> bool: ...
