"""Persistence interface for agent execution history."""

from typing import Protocol
from uuid import UUID

from app.models.agent import AgentRun, AgentRunStatus


class AgentRunRepositoryError(Exception):
    """Raised when agent run persistence cannot complete an operation."""


class AgentRunRepository(Protocol):
    async def initialize(self) -> None: ...

    async def create_run(self, run: AgentRun) -> AgentRun: ...

    async def get_run(self, run_id: UUID) -> AgentRun | None: ...

    async def list_runs(
        self, *, limit: int = 50, status: AgentRunStatus | None = None
    ) -> list[AgentRun]: ...

    async def save_run(self, run: AgentRun) -> AgentRun: ...

