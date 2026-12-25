"""Registry for agent discovery and capability-based dispatch."""

from app.agents.base import AgentHandler
from app.models.agent import AgentDescriptor


class AgentRegistryError(Exception):
    """Raised when an agent registry operation is invalid."""


class AgentRegistry:
    def __init__(self) -> None:
        self._descriptors: dict[str, AgentDescriptor] = {}
        self._handlers: dict[str, AgentHandler] = {}
        self._capabilities: dict[str, str] = {}

    def register(
        self, descriptor: AgentDescriptor, handler: AgentHandler
    ) -> None:
        if descriptor.agent_id in self._descriptors:
            raise AgentRegistryError(
                f"Agent ID is already registered: {descriptor.agent_id}"
            )
        duplicate_capabilities = [
            capability
            for capability in descriptor.capabilities
            if capability in self._capabilities
        ]
        if duplicate_capabilities:
            raise AgentRegistryError(
                "Agent capabilities are already registered: "
                + ", ".join(sorted(duplicate_capabilities))
            )
        self._descriptors[descriptor.agent_id] = descriptor
        self._handlers[descriptor.agent_id] = handler
        for capability in descriptor.capabilities:
            self._capabilities[capability] = descriptor.agent_id

    def list_agents(self) -> list[AgentDescriptor]:
        return list(self._descriptors.values())

    def get_descriptor(self, agent_id: str) -> AgentDescriptor | None:
        return self._descriptors.get(agent_id)

    def get_handler(self, agent_id: str) -> AgentHandler | None:
        return self._handlers.get(agent_id)

    def resolve_capability(self, capability: str) -> str | None:
        agent_id = self._capabilities.get(capability)
        if agent_id is None:
            return None
        descriptor = self._descriptors[agent_id]
        return agent_id if descriptor.available else None

