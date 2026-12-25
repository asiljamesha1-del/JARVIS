"""Conversation records shared by persistence and API layers."""

from dataclasses import dataclass
from typing import Literal


MessageRole = Literal["user", "assistant"]


@dataclass(frozen=True, slots=True)
class ConversationMessage:
    id: int
    session_id: str
    role: MessageRole
    content: str
    created_at: str


@dataclass(frozen=True, slots=True)
class ConversationSession:
    id: str
    created_at: str
    updated_at: str
