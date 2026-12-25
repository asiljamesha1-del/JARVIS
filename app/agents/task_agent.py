"""Task actions delegated to the existing validated TaskTool."""

from app.agents.base import AgentContext
from app.models.task_intent import TaskAction


TASK_CAPABILITIES = tuple(
    f"intent:{action.value}"
    for action in (
        TaskAction.CREATE,
        TaskAction.LIST,
        TaskAction.LIST_PENDING,
        TaskAction.UPCOMING,
        TaskAction.OVERDUE,
        TaskAction.GET,
        TaskAction.UPDATE,
        TaskAction.COMPLETE,
        TaskAction.CANCEL,
        TaskAction.DELETE,
    )
)


class TaskAgent:
    async def execute(self, context: AgentContext) -> str | None:
        if context.task_intent is None:
            raise ValueError("Task agent requires a validated task intent")
        result = await context.task_tool.execute(
            context.task_intent,
            str(context.session_id),
            context.request,
        )
        return result

    def required_permissions(self, context: AgentContext) -> tuple[str, ...]:
        if context.task_intent is None:
            return ()
        if context.task_intent.action is TaskAction.DELETE:
            return ("explicit_approval", "session_confirmation")
        if context.task_intent.action in {
            TaskAction.CREATE,
            TaskAction.UPDATE,
            TaskAction.COMPLETE,
            TaskAction.CANCEL,
        }:
            return ("explicit_user_intent",)
        return ()

