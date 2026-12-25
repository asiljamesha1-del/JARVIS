"""Registry-driven agent selection and persistent execution lifecycle."""

import asyncio
from datetime import datetime, timezone
import logging
from uuid import UUID, uuid4

from app.agents.base import AgentContext
from app.agents.registry import AgentRegistry
from app.agents.run_repository import AgentRunRepository, AgentRunRepositoryError
from app.core.config import Settings
from app.memory.repository import ConversationRepository
from app.models.agent import (
    AgentExecutionStage,
    AgentPlanStep,
    AgentPlanStepStatus,
    AgentRun,
    AgentRunStatus,
    ApprovalStatus,
)
from app.models.conversation import ConversationMessage
from app.models.task_intent import TaskAction, TaskIntent
from app.services.database_service import DatabaseError
from app.services.planner import PlanGenerationError, is_multi_step_request
from app.services.task_intent_service import TaskIntentError, extract_task_intent
from app.tasks.repository import TaskRepositoryError
from app.reminders.repository import ReminderRepositoryError
from app.reminders.service import ReminderServiceError
from app.tools.task_tool import TaskTool


logger = logging.getLogger(__name__)
_MAX_RESULT_CHARS = 12_000


class AgentRunNotFoundError(Exception):
    """Raised when an execution run does not exist."""


class AgentRunConflictError(Exception):
    """Raised when a run cannot transition to the requested state."""


class AgentSessionNotFoundError(Exception):
    """Raised when an execution references an unknown conversation session."""


class AgentExecutionError(Exception):
    """Raised when agent execution or result validation fails."""


class AgentOrchestrator:
    def __init__(
        self,
        *,
        runs: AgentRunRepository,
        conversations: ConversationRepository,
        registry: AgentRegistry,
        task_tool: TaskTool,
        settings: Settings,
    ) -> None:
        self.runs = runs
        self.conversations = conversations
        self.registry = registry
        self.task_tool = task_tool
        self.settings = settings
        self._active: dict[UUID, asyncio.Task[None]] = {}

    async def submit(
        self, request: str, session_id: UUID | None = None
    ) -> AgentRun:
        if session_id is None:
            session_id = UUID(await self.conversations.create_session())
        else:
            session = await self.conversations.get_session(str(session_id))
            if session is None:
                raise AgentSessionNotFoundError("Conversation session not found")

        await self.conversations.add_message(
            str(session_id), "user", request
        )
        now = self._now()
        run = AgentRun(
            run_id=uuid4(),
            session_id=session_id,
            request=request,
            status=AgentRunStatus.PENDING,
            stage=AgentExecutionStage.REQUEST_RECEIVED,
            approval_status=ApprovalStatus.NOT_REQUIRED,
            created_at=now,
            updated_at=now,
        )
        await self.runs.create_run(run)
        self._schedule(run.run_id, approved=False)
        return run

    async def get_run(self, run_id: UUID) -> AgentRun:
        run = await self.runs.get_run(run_id)
        if run is None:
            raise AgentRunNotFoundError("Agent run not found")
        return run

    async def list_runs(
        self, *, limit: int, status: AgentRunStatus | None
    ) -> list[AgentRun]:
        return await self.runs.list_runs(limit=limit, status=status)

    async def cancel(self, run_id: UUID) -> AgentRun:
        run = await self.get_run(run_id)
        if run.status not in {
            AgentRunStatus.PENDING,
            AgentRunStatus.RUNNING,
            AgentRunStatus.AWAITING_APPROVAL,
        }:
            raise AgentRunConflictError("Only active runs can be cancelled")
        if run.status is AgentRunStatus.RUNNING and run.stage in {
            AgentExecutionStage.EXECUTION,
            AgentExecutionStage.RESULT_VALIDATION,
        }:
            raise AgentRunConflictError(
                "A run cannot be safely cancelled after an agent action starts"
            )

        now = self._now()
        run = await self._save(
            run,
            status=AgentRunStatus.CANCELLED,
            stage=AgentExecutionStage.CANCELLED,
            approval_status=(
                ApprovalStatus.REJECTED
                if run.approval_status is ApprovalStatus.PENDING
                else run.approval_status
            ),
            completed_at=now,
        )
        active = self._active.get(run_id)
        if active is not None and not active.done():
            active.cancel()
            await active
        return await self.get_run(run_id)

    async def approve(self, run_id: UUID) -> AgentRun:
        run = await self.get_run(run_id)
        if (
            run.status is not AgentRunStatus.AWAITING_APPROVAL
            or run.approval_status is not ApprovalStatus.PENDING
        ):
            raise AgentRunConflictError("This run is not awaiting approval")
        run = await self._save(
            run,
            status=AgentRunStatus.RUNNING,
            stage=AgentExecutionStage.AGENT_SELECTION,
            approval_status=ApprovalStatus.APPROVED,
            started_at=run.started_at or self._now(),
        )
        self._schedule(run_id, approved=True)
        return run

    async def reject(self, run_id: UUID) -> AgentRun:
        run = await self.get_run(run_id)
        if (
            run.status is not AgentRunStatus.AWAITING_APPROVAL
            or run.approval_status is not ApprovalStatus.PENDING
        ):
            raise AgentRunConflictError("This run is not awaiting approval")
        return await self._save(
            run,
            status=AgentRunStatus.CANCELLED,
            stage=AgentExecutionStage.CANCELLED,
            approval_status=ApprovalStatus.REJECTED,
            completed_at=self._now(),
        )

    def _schedule(self, run_id: UUID, *, approved: bool) -> None:
        if run_id in self._active and not self._active[run_id].done():
            raise AgentRunConflictError("This run is already active")
        task = asyncio.create_task(
            self._run_background(run_id, approved=approved),
            name=f"jarvis-agent-run-{run_id}",
        )
        self._active[run_id] = task
        task.add_done_callback(
            lambda completed: self._forget_task(run_id, completed)
        )

    def _forget_task(
        self, run_id: UUID, task: asyncio.Task[None]
    ) -> None:
        if self._active.get(run_id) is task:
            del self._active[run_id]

    async def _run_background(self, run_id: UUID, *, approved: bool) -> None:
        try:
            await asyncio.wait_for(
                self._execute(run_id, approved=approved),
                timeout=self.settings.agent_execution_timeout_seconds,
            )
        except asyncio.CancelledError:
            run = await self.runs.get_run(run_id)
            if run is not None and run.status is not AgentRunStatus.CANCELLED:
                await self._save(
                    run,
                    status=AgentRunStatus.CANCELLED,
                    stage=AgentExecutionStage.CANCELLED,
                    completed_at=self._now(),
                )
        except TimeoutError:
            await self._fail(
                run_id,
                code="execution_timeout",
                error_type="TimeoutError",
            )
        except Exception as exc:
            logger.error(
                "Agent run %s failed (%s)",
                run_id,
                type(exc).__name__,
                exc_info=True,
            )
            await self._fail(
                run_id,
                code="agent_execution_failed",
                error_type=type(exc).__name__,
            )

    async def _execute(self, run_id: UUID, *, approved: bool) -> None:
        run = await self.runs.get_run(run_id)
        if run is None or run.status is AgentRunStatus.CANCELLED:
            return
        if not approved:
            run = await self._save(
                run,
                status=AgentRunStatus.RUNNING,
                stage=AgentExecutionStage.INTENT_ANALYSIS,
                started_at=run.started_at or self._now(),
            )
            await self._execute_new_request(run)
            return

        if run.route_data is None:
            raise AgentExecutionError("Approved run has no validated route")
        route_kind = run.route_data.get("kind")
        if route_kind == "plan":
            await self._execute_plan(run)
        elif route_kind == "direct":
            intent_data = run.route_data.get("intent")
            intent = TaskIntent.model_validate(intent_data)
            await self._execute_direct(run, intent)
        else:
            raise AgentExecutionError("Approved run route is invalid")

    async def _execute_new_request(self, run: AgentRun) -> None:
        confirmed_delete = await self.task_tool.handle_delete_confirmation(
            str(run.session_id), run.request
        )
        if confirmed_delete is not None:
            agent_id = self.registry.resolve_capability(
                f"intent:{TaskAction.DELETE.value}"
            )
            await self._complete(run, agent_id, confirmed_delete)
            return

        if is_multi_step_request(run.request):
            run = await self._save(
                run, stage=AgentExecutionStage.PLAN_GENERATION
            )
            planner = self.registry.get_handler("planning")
            create_plan = getattr(planner, "create_plan", None)
            if create_plan is None:
                raise AgentExecutionError("Planning agent is unavailable")
            plan = await create_plan(run.request)
            if not plan:
                raise PlanGenerationError("The plan did not contain any steps")
            for step in plan:
                descriptor = self.registry.get_descriptor(step.agent_id)
                if descriptor is None or not descriptor.available:
                    raise PlanGenerationError(
                        "The plan selected an unavailable agent"
                    )
            await self._save(
                run,
                selected_agent_id="planning",
                execution_plan=plan,
                route_data={"kind": "plan"},
                stage=AgentExecutionStage.AGENT_SELECTION,
            )
            run = await self.get_run(run.run_id)
            await self._save(
                run,
                status=AgentRunStatus.AWAITING_APPROVAL,
                stage=AgentExecutionStage.AWAITING_APPROVAL,
                approval_status=ApprovalStatus.PENDING,
            )
            return

        history = await self.conversations.get_messages(str(run.session_id))
        intent = await extract_task_intent(history)
        agent_id = self._agent_for_intent(intent)
        handler = self.registry.get_handler(agent_id)
        if handler is None:
            raise AgentExecutionError("Selected agent is unavailable")
        context = AgentContext(
            run_id=run.run_id,
            session_id=run.session_id,
            request=run.request,
            messages=history,
            task_intent=intent,
            conversations=self.conversations,
            task_tool=self.task_tool,
        )
        run = await self._save(
            run,
            selected_agent_id=agent_id,
            stage=AgentExecutionStage.AGENT_SELECTION,
        )
        run = await self._save(
            run,
            stage=AgentExecutionStage.PERMISSION_CHECK,
            route_data={
                "kind": "direct",
                "intent": intent.model_dump(mode="json"),
            },
        )
        if "explicit_approval" in handler.required_permissions(context):
            if not intent.explicit_intent:
                result = await handler.execute(context)
                if result is None:
                    fallback_id = self.registry.resolve_capability("intent:none")
                    fallback = (
                        self.registry.get_handler(fallback_id)
                        if fallback_id is not None
                        else None
                    )
                    if fallback is None:
                        raise AgentExecutionError("No conversation agent is available")
                    context = AgentContext(
                        run_id=context.run_id,
                        session_id=context.session_id,
                        request=context.request,
                        messages=context.messages,
                        task_intent=TaskIntent(
                            action=TaskAction.NONE,
                            confidence=1.0,
                        ),
                        conversations=context.conversations,
                        task_tool=context.task_tool,
                    )
                    agent_id = fallback_id
                    result = await fallback.execute(context)
                result = self._validate_result(result)
                await self._complete(run, agent_id, result)
                return
            approval_step = AgentPlanStep(
                step_id="step-1",
                agent_id=agent_id,
                request=run.request,
            )
            await self._save(
                run,
                execution_plan=[approval_step],
                status=AgentRunStatus.AWAITING_APPROVAL,
                stage=AgentExecutionStage.AWAITING_APPROVAL,
                approval_status=ApprovalStatus.PENDING,
            )
            return
        await self._execute_direct(run, intent)

    async def _execute_direct(self, run: AgentRun, intent: TaskIntent) -> None:
        agent_id = run.selected_agent_id or self._agent_for_intent(intent)
        handler = self.registry.get_handler(agent_id)
        if handler is None:
            raise AgentExecutionError("Selected agent is unavailable")
        history = await self.conversations.get_messages(str(run.session_id))
        context = AgentContext(
            run_id=run.run_id,
            session_id=run.session_id,
            request=run.request,
            messages=history,
            task_intent=intent,
            conversations=self.conversations,
            task_tool=self.task_tool,
        )
        run = await self._save(
            run,
            selected_agent_id=agent_id,
            stage=AgentExecutionStage.EXECUTION,
        )
        result = await handler.execute(context)
        await self._complete(run, agent_id, result)

    async def _execute_plan(self, run: AgentRun) -> None:
        prepared: list[tuple[AgentPlanStep, TaskIntent, str]] = []
        run = await self._save(run, stage=AgentExecutionStage.INTENT_ANALYSIS)
        for step in run.execution_plan:
            messages = await self._messages_with_step(run, step.request)
            intent = await extract_task_intent(messages)
            agent_id = self._agent_for_intent(intent)
            if agent_id != step.agent_id:
                raise AgentExecutionError(
                    "A planned step does not match its validated intent"
                )
            prepared.append((step, intent, agent_id))

        results: list[str] = []
        for index, (step, intent, agent_id) in enumerate(prepared):
            if any(
                next(
                    (item.status for item in run.execution_plan if item.step_id == dependency),
                    None,
                )
                is not AgentPlanStepStatus.COMPLETED
                for dependency in step.depends_on
            ):
                raise AgentExecutionError(
                    "A plan dependency was not completed"
                )
            steps = list(run.execution_plan)
            steps[index] = step.model_copy(
                update={"status": AgentPlanStepStatus.RUNNING}
            )
            run = await self._save(
                run,
                stage=AgentExecutionStage.AGENT_SELECTION,
                selected_agent_id=agent_id,
                execution_plan=steps,
            )
            handler = self.registry.get_handler(agent_id)
            if handler is None:
                raise AgentExecutionError("Planned agent is unavailable")
            messages = await self._messages_with_step(run, step.request)
            context = AgentContext(
                run_id=run.run_id,
                session_id=run.session_id,
                request=step.request,
                messages=messages,
                task_intent=intent,
                conversations=self.conversations,
                task_tool=self.task_tool,
            )
            run = await self._save(run, stage=AgentExecutionStage.EXECUTION)
            try:
                result = await handler.execute(context)
                if result is None:
                    fallback_id = self.registry.resolve_capability("intent:none")
                    fallback = (
                        self.registry.get_handler(fallback_id)
                        if fallback_id is not None
                        else None
                    )
                    if fallback is None:
                        raise AgentExecutionError(
                            "No conversation agent is available"
                        )
                    fallback_context = AgentContext(
                        run_id=context.run_id,
                        session_id=context.session_id,
                        request=context.request,
                        messages=context.messages,
                        task_intent=TaskIntent(
                            action=TaskAction.NONE,
                            confidence=1.0,
                        ),
                        conversations=context.conversations,
                        task_tool=context.task_tool,
                    )
                    result = await fallback.execute(fallback_context)
                result = self._validate_result(result)
            except Exception:
                steps = list(run.execution_plan)
                steps[index] = steps[index].model_copy(
                    update={"status": AgentPlanStepStatus.FAILED}
                )
                await self._save(run, execution_plan=steps)
                raise
            steps = list(run.execution_plan)
            steps[index] = steps[index].model_copy(
                update={
                    "status": AgentPlanStepStatus.COMPLETED,
                    "result": result[:4_000],
                }
            )
            run = await self._save(
                run,
                stage=AgentExecutionStage.RESULT_VALIDATION,
                execution_plan=steps,
            )
            results.append(result)

        await self._complete(
            run,
            "planning",
            "\n\n".join(results),
        )

    async def _messages_with_step(
        self, run: AgentRun, step_request: str
    ) -> list[ConversationMessage]:
        messages = await self.conversations.get_messages(str(run.session_id))
        if step_request == run.request:
            return messages
        messages.append(
            ConversationMessage(
                id=0,
                session_id=str(run.session_id),
                role="user",
                content=step_request,
                created_at=self._now().isoformat(),
            )
        )
        return messages

    def _agent_for_intent(self, intent: TaskIntent) -> str:
        agent_id = self.registry.resolve_capability(
            f"intent:{intent.action.value}"
        )
        if agent_id is None:
            agent_id = self.registry.resolve_capability("intent:none")
        if agent_id is None:
            raise AgentExecutionError("No registered agent can handle this request")
        return agent_id

    async def _complete(
        self, run: AgentRun, agent_id: str | None, result: str
    ) -> None:
        run = await self._save(
            run, stage=AgentExecutionStage.RESULT_VALIDATION
        )
        result = self._validate_result(result)
        await self.conversations.add_message(
            str(run.session_id), "assistant", result
        )
        await self._save(
            run,
            selected_agent_id=agent_id,
            status=AgentRunStatus.COMPLETED,
            stage=AgentExecutionStage.COMPLETED,
            approval_status=(
                run.approval_status
                if run.approval_status is not ApprovalStatus.PENDING
                else ApprovalStatus.APPROVED
            ),
            completed_at=self._now(),
            result=result,
            error_info=None,
        )

    async def _fail(
        self, run_id: UUID, *, code: str, error_type: str
    ) -> None:
        run = await self.runs.get_run(run_id)
        if run is None or run.status is AgentRunStatus.CANCELLED:
            return
        await self._save(
            run,
            status=AgentRunStatus.FAILED,
            stage=AgentExecutionStage.FAILED,
            completed_at=self._now(),
            error_info={
                "code": code,
                "type": error_type,
                "message": "The agent run could not be completed.",
            },
        )

    async def _save(self, run: AgentRun, **updates: object) -> AgentRun:
        updates["updated_at"] = self._now()
        updated = run.model_copy(update=updates)
        return await self.runs.save_run(updated)

    @staticmethod
    def _validate_result(result: object) -> str:
        if not isinstance(result, str) or not result.strip():
            raise AgentExecutionError("Agent returned an empty result")
        if len(result) > _MAX_RESULT_CHARS:
            raise AgentExecutionError("Agent result exceeds the size limit")
        return result

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)
