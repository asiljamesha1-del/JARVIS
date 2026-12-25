"""Planning agent that can only create registry-bound, validated plans."""

from app.agents.base import AgentContext
from app.agents.registry import AgentRegistry
from app.core.config import Settings
from app.models.agent import AgentPlanStep
from app.services.planner import generate_agent_plan


class PlanningAgent:
    def __init__(self, registry: AgentRegistry, settings: Settings) -> None:
        self.registry = registry
        self.settings = settings

    async def create_plan(self, request: str) -> list[AgentPlanStep]:
        return await generate_agent_plan(
            request,
            agents=self.registry.list_agents(),
            settings=self.settings,
        )

    async def execute(self, context: AgentContext) -> str:
        raise RuntimeError(
            "Planning produces validated plans; it is not an execution agent"
        )

    def required_permissions(self, context: AgentContext) -> tuple[str, ...]:
        return ("explicit_approval",)

