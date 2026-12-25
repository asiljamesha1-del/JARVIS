"""SQLite persistence tests for agent execution history."""

from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from app.agents.sqlite_run_repository import SQLiteAgentRunRepository
from app.models.agent import (
    AgentExecutionStage,
    AgentRun,
    AgentRunStatus,
    ApprovalStatus,
)
from app.services.database_service import SQLiteConversationDatabase


class AgentRunRepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "runs.sqlite3"
        conversations = SQLiteConversationDatabase(self.database_path)
        await conversations.initialize()
        self.repository = SQLiteAgentRunRepository(self.database_path)
        await self.repository.initialize()
        self.session_id = uuid4()

    async def asyncTearDown(self) -> None:
        self.temporary_directory.cleanup()

    def _run(
        self,
        *,
        status: AgentRunStatus = AgentRunStatus.COMPLETED,
        stage: AgentExecutionStage = AgentExecutionStage.COMPLETED,
    ) -> AgentRun:
        now = datetime.now(timezone.utc)
        return AgentRun(
            run_id=uuid4(),
            session_id=self.session_id,
            request="A test request",
            status=status,
            stage=stage,
            approval_status=ApprovalStatus.NOT_REQUIRED,
            created_at=now,
            updated_at=now,
        )

    async def test_create_update_list_and_persist_run(self) -> None:
        run = self._run()
        await self.repository.create_run(run)
        updated = run.model_copy(
            update={
                "result": "Stored response",
                "selected_agent_id": "conversation",
            }
        )
        await self.repository.save_run(updated)

        retrieved = await self.repository.get_run(run.run_id)
        listed = await self.repository.list_runs(limit=10)

        self.assertEqual(retrieved.result, "Stored response")
        self.assertEqual(retrieved.selected_agent_id, "conversation")
        self.assertEqual(listed[0].run_id, run.run_id)
        self.assertEqual(len(await self.repository.list_runs(
            limit=10, status=AgentRunStatus.FAILED
        )), 0)

    async def test_restart_marks_interrupted_runs_failed(self) -> None:
        run = self._run(
            status=AgentRunStatus.RUNNING,
            stage=AgentExecutionStage.EXECUTION,
        )
        await self.repository.create_run(run)

        restarted = SQLiteAgentRunRepository(self.database_path)
        await restarted.initialize()
        recovered = await restarted.get_run(run.run_id)

        self.assertEqual(recovered.status, AgentRunStatus.FAILED)
        self.assertEqual(recovered.stage, AgentExecutionStage.FAILED)
        self.assertEqual(recovered.error_info["code"], "process_interrupted")


if __name__ == "__main__":
    unittest.main()
