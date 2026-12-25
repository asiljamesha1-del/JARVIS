"""Reminder actions delegated to the existing TaskTool and ReminderService."""

from app.agents.base import AgentContext
from app.models.task_intent import TaskAction


REMINDER_CAPABILITIES = tuple(
    f"intent:{action.value}"
    for action in (
        TaskAction.CREATE_REMINDER,
        TaskAction.LIST_REMINDERS,
        TaskAction.SNOOZE_REMINDER,
        TaskAction.CANCEL_REMINDER,
    )
)


class ReminderAgent:
    async def execute(self, context: AgentContext) -> str | None:
        if context.task_intent is None:
            raise ValueError("Reminder agent requires a validated reminder intent")
        result = await context.task_tool.execute(
            context.task_intent,
            str(context.session_id),
            context.request,
        )
        return result

    def required_permissions(self, context: AgentContext) -> tuple[str, ...]:
        if context.task_intent is None:
            return ()
        if context.task_intent.action in {
            TaskAction.CREATE_REMINDER,
            TaskAction.SNOOZE_REMINDER,
            TaskAction.CANCEL_REMINDER,
        }:
            return ("explicit_user_intent",)
        return ()

