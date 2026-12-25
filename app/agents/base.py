"""Shared execution context and protocol for registered agents."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.memory.repository import ConversationRepository
from app.models.conversation import ConversationMessage
from app.models.task_intent import TaskIntent
from app.tools.task_tool import TaskTool


@dataclass(frozen=True, slots=True)
class AgentContext:
    run_id: UUID
    session_id: UUID
    request: str
    messages: Sequence[ConversationMessage]
    task_intent: TaskIntent | None
    conversations: ConversationRepository
    task_tool: TaskTool


class AgentHandler(Protocol):
    async def execute(self, context: AgentContext) -> str | None: ...

    def required_permissions(self, context: AgentContext) -> tuple[str, ...]: ...

