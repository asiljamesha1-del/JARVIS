"""General multilingual conversations using shared session memory."""

from app.agents.base import AgentContext
from app.services.ai_service import chat_with_jarvis


class ConversationAgent:
    async def execute(self, context: AgentContext) -> str:
        return await chat_with_jarvis(context.messages)

    def required_permissions(self, context: AgentContext) -> tuple[str, ...]:
        return ()

