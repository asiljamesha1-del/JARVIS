"""API and lifecycle tests for the registry-based agent system."""

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.models.agent import (
    AgentPlanStep,
    AgentPlanStepStatus,
    AgentRunStatus,
)
from app.models.task import TaskPriority
from app.models.task_intent import TaskAction, TaskIntent, TaskLanguage
from app.services.database_service import SQLiteConversationDatabase


class AgentApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "agents.sqlite3"
        self.settings = Settings(
            database_path=self.database_path,
            ollama_url="http://127.0.0.1:11434/api/chat",
            ollama_model="qwen3:1.7b",
            ollama_timeout_seconds=10,
            history_limit=20,
            history_char_limit=16_000,
            timezone_name="Asia/Kolkata",
            auto_reminders_enabled=False,
            reminder_poll_interval_seconds=3_600,
            agent_execution_timeout_seconds=5,
        )
        self.client = TestClient(
            create_app(
                database=SQLiteConversationDatabase(self.database_path),
                settings=self.settings,
                notification_provider=Mock(),
            )
        )
        self.client.__enter__()
        self.addCleanup(self.temporary_directory.cleanup)
        self.addCleanup(self.client.__exit__, None, None, None)
        self.intent_patch = patch(
            "app.services.orchestrator.extract_task_intent",
            new_callable=AsyncMock,
            return_value=TaskIntent(
                action=TaskAction.NONE,
                confidence=1.0,
            ),
        )
        self.intent_mock = self.intent_patch.start()
        self.addCleanup(self.intent_patch.stop)
        self.chat_patch = patch(
            "app.agents.conversation_agent.chat_with_jarvis",
            new_callable=AsyncMock,
            return_value="Mocked local JARVIS response.",
        )
        self.chat_mock = self.chat_patch.start()
        self.addCleanup(self.chat_patch.stop)

    def _wait_for_status(
        self, run_id: str, expected: AgentRunStatus
    ) -> dict[str, object]:
        for _ in range(200):
            response = self.client.get(f"/api/agent/runs/{run_id}")
            self.assertEqual(response.status_code, 200, response.text)
            run = response.json()
            if run["status"] == expected.value:
                return run
            if run["status"] in {
                AgentRunStatus.FAILED.value,
                AgentRunStatus.CANCELLED.value,
                AgentRunStatus.COMPLETED.value,
            }:
                self.fail(
                    f"Run entered unexpected terminal state: {run['status']} "
                    f"{run.get('error_info')}"
                )
            time.sleep(0.01)
        self.fail(f"Run did not reach {expected.value}")

    def test_agent_discovery_uses_registered_descriptors(self) -> None:
        response = self.client.get("/api/agents")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {agent["agent_id"] for agent in response.json()},
            {"conversation", "task", "reminder", "planning"},
        )
        task = self.client.get("/api/agents/task")
        self.assertEqual(task.status_code, 200)
        self.assertIn("intent:create_task", task.json()["capabilities"])
        self.assertEqual(self.client.get("/api/agents/missing").status_code, 404)

    def test_conversation_run_uses_existing_session_memory(self) -> None:
        accepted = self.client.post(
            "/api/agent/execute",
            json={"request": "வணக்கம், how are you?"},
        )

        self.assertEqual(accepted.status_code, 202, accepted.text)
        run = self._wait_for_status(
            accepted.json()["run_id"], AgentRunStatus.COMPLETED
        )
        self.assertEqual(run["selected_agent_id"], "conversation")
        self.assertEqual(run["result"], "Mocked local JARVIS response.")
        history = self.client.get(
            f"/api/history/{run['session_id']}"
        ).json()["messages"]
        self.assertEqual(
            [(message["role"], message["content"]) for message in history],
            [
                ("user", "வணக்கம், how are you?"),
                ("assistant", "Mocked local JARVIS response."),
            ],
        )
        self.chat_mock.assert_awaited_once()

    def test_task_agent_reuses_existing_task_service(self) -> None:
        self.intent_mock.return_value = TaskIntent(
            action=TaskAction.CREATE,
            confidence=0.99,
            explicit_intent=True,
            language=TaskLanguage.ENGLISH,
            title="Agent-created task",
            description="Agent-created task",
        )

        accepted = self.client.post(
            "/api/agent/execute",
            json={"request": "Create a task called Agent-created task."},
        )
        self.assertEqual(accepted.status_code, 202, accepted.text)
        run = self._wait_for_status(
            accepted.json()["run_id"], AgentRunStatus.COMPLETED
        )
        tasks = self.client.get("/api/tasks").json()
        self.assertEqual(run["selected_agent_id"], "task")
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["title"], "Agent-created task")

    def test_reminder_agent_reuses_existing_reminder_engine(self) -> None:
        due_date = datetime.now(timezone.utc) + timedelta(hours=2)
        task = self.client.post(
            "/api/tasks",
            json={
                "title": "Agent reminder task",
                "description": "Existing task",
                "due_date": due_date.isoformat(),
                "auto_reminder": False,
            },
        ).json()
        self.intent_mock.return_value = TaskIntent(
            action=TaskAction.CREATE_REMINDER,
            confidence=0.99,
            explicit_intent=True,
            language=TaskLanguage.ENGLISH,
            task_reference="Agent reminder task",
            minutes_before=15,
        )

        accepted = self.client.post(
            "/api/agent/execute",
            json={
                "request": "Remind me 15 minutes before Agent reminder task."
            },
        )
        self.assertEqual(accepted.status_code, 202, accepted.text)
        run = self._wait_for_status(
            accepted.json()["run_id"], AgentRunStatus.COMPLETED
        )
        reminders = self.client.get("/api/reminders").json()
        self.assertEqual(run["selected_agent_id"], "reminder")
        self.assertEqual(len(reminders), 1)
        self.assertEqual(reminders[0]["task_id"], task["task_id"])

    def test_delete_waits_for_run_approval_and_existing_chat_confirmation(self) -> None:
        task = self.client.post(
            "/api/tasks",
            json={
                "title": "Approval-protected task",
                "description": "Keep until both confirmations",
            },
        ).json()
        self.intent_mock.return_value = TaskIntent(
            action=TaskAction.DELETE,
            confidence=0.99,
            explicit_intent=True,
            language=TaskLanguage.ENGLISH,
            task_reference="Approval-protected task",
        )

        accepted = self.client.post(
            "/api/agent/execute",
            json={"request": "Delete Approval-protected task."},
        )
        run = self._wait_for_status(
            accepted.json()["run_id"], AgentRunStatus.AWAITING_APPROVAL
        )
        self.assertEqual(run["approval_status"], "pending")
        self.assertEqual(
            self.client.get(f"/api/tasks/{task['task_id']}").status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/agent/runs/{run['run_id']}/approve",
                json={"approved": False},
            ).status_code,
            422,
        )

        approved = self.client.post(
            f"/api/agent/runs/{run['run_id']}/approve",
            json={"approved": True},
        )
        self.assertEqual(approved.status_code, 202, approved.text)
        completed = self._wait_for_status(
            run["run_id"], AgentRunStatus.COMPLETED
        )
        self.assertIn("DELETE ", completed["result"])
        self.assertEqual(
            self.client.get(f"/api/tasks/{task['task_id']}").status_code,
            200,
        )

        code = completed["result"].split("DELETE ", maxsplit=1)[1][:6]
        confirmed = self.client.post(
            "/api/agent/execute",
            json={
                "request": f"DELETE {code}",
                "session_id": completed["session_id"],
            },
        )
        deleted = self._wait_for_status(
            confirmed.json()["run_id"], AgentRunStatus.COMPLETED
        )
        self.assertIn("Deleted task", deleted["result"])
        self.assertEqual(
            self.client.get(f"/api/tasks/{task['task_id']}").status_code,
            404,
        )

    def test_rejecting_a_plan_prevents_all_step_execution(self) -> None:
        planner = self.client.app.state.agent_registry.get_handler("planning")
        with patch.object(planner, "create_plan", new_callable=AsyncMock) as plan_mock:
            plan_mock.return_value = [
                AgentPlanStep(
                    step_id="step-1",
                    agent_id="task",
                    request="Create a task called Planned item.",
                ),
                AgentPlanStep(
                    step_id="step-2",
                    agent_id="reminder",
                    request="Remind me before Planned item.",
                    depends_on=["step-1"],
                ),
            ]
            accepted = self.client.post(
                "/api/agent/execute",
                json={"request": "First create a task, then add a reminder."},
            )
            self.assertEqual(accepted.status_code, 202, accepted.text)
            run = self._wait_for_status(
                accepted.json()["run_id"], AgentRunStatus.AWAITING_APPROVAL
            )
            self.assertEqual(len(run["execution_plan"]), 2)
            rejected = self.client.post(
                f"/api/agent/runs/{run['run_id']}/reject"
            )

        self.assertEqual(rejected.status_code, 200, rejected.text)
        self.assertEqual(rejected.json()["status"], "cancelled")
        self.assertEqual(rejected.json()["approval_status"], "rejected")
        self.assertEqual(self.client.get("/api/tasks").json(), [])
        self.assertEqual(self.client.get("/api/reminders").json(), [])

    def test_approved_plan_executes_only_registered_task_and_reminder_steps(self) -> None:
        planner = self.client.app.state.agent_registry.get_handler("planning")
        with patch.object(planner, "create_plan", new_callable=AsyncMock) as plan_mock:
            plan_mock.return_value = [
                AgentPlanStep(
                    step_id="step-1",
                    agent_id="task",
                    request="Create a task called Planned item for tomorrow.",
                ),
                AgentPlanStep(
                    step_id="step-2",
                    agent_id="reminder",
                    request="Remind me 15 minutes before Planned item.",
                    depends_on=["step-1"],
                ),
            ]
            self.intent_mock.side_effect = [
                TaskIntent(
                    action=TaskAction.CREATE,
                    confidence=1.0,
                    explicit_intent=True,
                    language=TaskLanguage.ENGLISH,
                    title="Planned item",
                    description="Planned item",
                    due_date_expression="tomorrow",
                ),
                TaskIntent(
                    action=TaskAction.CREATE_REMINDER,
                    confidence=1.0,
                    explicit_intent=True,
                    language=TaskLanguage.ENGLISH,
                    task_reference="Planned item",
                    minutes_before=15,
                ),
            ]
            accepted = self.client.post(
                "/api/agent/execute",
                json={"request": "First create a task, then add a reminder."},
            )
            self.assertEqual(accepted.status_code, 202, accepted.text)
            awaiting = self._wait_for_status(
                accepted.json()["run_id"], AgentRunStatus.AWAITING_APPROVAL
            )
        self.assertEqual(self.client.get("/api/tasks").json(), [])

        approved = self.client.post(
            f"/api/agent/runs/{awaiting['run_id']}/approve",
            json={"approved": True},
        )
        self.assertEqual(approved.status_code, 202, approved.text)
        completed = self._wait_for_status(
            awaiting["run_id"], AgentRunStatus.COMPLETED
        )

        self.assertEqual(completed["approval_status"], "approved")
        self.assertEqual(
            [step["status"] for step in completed["execution_plan"]],
            ["completed", "completed"],
        )
        self.assertEqual(
            [task["title"] for task in self.client.get("/api/tasks").json()],
            ["Planned item"],
        )
        self.assertEqual(len(self.client.get("/api/reminders").json()), 1)

    def test_cancel_during_intent_analysis(self) -> None:
        async def stalled_intent(_messages):
            await asyncio.sleep(10)
            return TaskIntent(action=TaskAction.NONE, confidence=1.0)

        self.intent_mock.side_effect = stalled_intent
        accepted = self.client.post(
            "/api/agent/execute",
            json={"request": "Please answer after a long analysis."},
        )
        run_id = accepted.json()["run_id"]
        for _ in range(100):
            current = self.client.get(f"/api/agent/runs/{run_id}").json()
            if current["stage"] == "intent_analysis":
                break
            time.sleep(0.01)
        else:
            self.fail("Run did not enter intent analysis")

        cancelled = self.client.post(
            f"/api/agent/runs/{run_id}/cancel"
        )

        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(cancelled.json()["status"], "cancelled")

    def test_invalid_requests_and_run_ids_are_rejected(self) -> None:
        blank = self.client.post(
            "/api/agent/execute",
            json={"request": "   "},
        )
        unknown_session = self.client.post(
            "/api/agent/execute",
            json={"request": "Hello", "session_id": str(uuid4())},
        )
        invalid_run = self.client.get("/api/agent/runs/not-a-uuid")
        missing_run = self.client.get(f"/api/agent/runs/{uuid4()}")
        approval_missing = self.client.post(
            f"/api/agent/runs/{uuid4()}/approve",
            json={"approved": True},
        )

        self.assertEqual(blank.status_code, 422)
        self.assertEqual(unknown_session.status_code, 404)
        self.assertEqual(invalid_run.status_code, 422)
        self.assertEqual(missing_run.status_code, 404)
        self.assertEqual(approval_missing.status_code, 404)

    def test_failed_agent_runs_have_sanitized_errors(self) -> None:
        self.intent_mock.side_effect = RuntimeError("private provider detail")
        accepted = self.client.post(
            "/api/agent/execute",
            json={"request": "Run that will fail."},
        )

        run = self._wait_for_status(
            accepted.json()["run_id"], AgentRunStatus.FAILED
        )

        self.assertEqual(
            run["error_info"]["message"],
            "The agent run could not be completed.",
        )
        self.assertNotIn("private provider detail", str(run["error_info"]))
        listed = self.client.get(
            "/api/agent/runs?status=failed&limit=10"
        )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()[0]["run_id"], run["run_id"])


if __name__ == "__main__":
    unittest.main()
