"""SQLite persistence for agent run lifecycle and execution history."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import aiosqlite

from app.agents.run_repository import AgentRunRepositoryError
from app.models.agent import AgentRun, AgentRunStatus


class SQLiteAgentRunRepository:
    def __init__(self, database_path: Path | str) -> None:
        self.database_path = Path(database_path)

    @asynccontextmanager
    async def _connection(self) -> AsyncGenerator[aiosqlite.Connection, None]:
        connection = await aiosqlite.connect(str(self.database_path))
        try:
            connection.row_factory = aiosqlite.Row
            yield connection
        finally:
            await connection.close()

    async def initialize(self) -> None:
        try:
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
            async with self._connection() as connection:
                await connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS agent_runs (
                        run_id TEXT PRIMARY KEY,
                        session_id TEXT NOT NULL,
                        user_request TEXT NOT NULL,
                        selected_agent_id TEXT,
                        execution_plan TEXT NOT NULL,
                        route_data TEXT,
                        status TEXT NOT NULL CHECK(
                            status IN (
                                'pending', 'running', 'awaiting_approval',
                                'completed', 'failed', 'cancelled'
                            )
                        ),
                        stage TEXT NOT NULL,
                        approval_status TEXT NOT NULL CHECK(
                            approval_status IN (
                                'not_required', 'pending', 'approved', 'rejected'
                            )
                        ),
                        created_at TEXT NOT NULL,
                        started_at TEXT,
                        completed_at TEXT,
                        updated_at TEXT NOT NULL,
                        result TEXT,
                        error_info TEXT
                    )
                    """
                )
                await connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_agent_runs_created
                    ON agent_runs(created_at DESC, run_id)
                    """
                )
                await connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_agent_runs_status_created
                    ON agent_runs(status, created_at DESC)
                    """
                )
                now = datetime.now(timezone.utc).isoformat()
                await connection.execute(
                    """
                    UPDATE agent_runs
                    SET status = 'failed',
                        stage = 'failed',
                        completed_at = COALESCE(completed_at, ?),
                        updated_at = ?,
                        error_info = COALESCE(
                            error_info,
                            '{"code":"process_interrupted","message":"Run was interrupted by a process restart."}'
                        )
                    WHERE status IN ('pending', 'running')
                    """,
                    (now, now),
                )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise AgentRunRepositoryError(
                "Could not initialize agent run storage"
            ) from exc

    async def create_run(self, run: AgentRun) -> AgentRun:
        values = self._values(run)
        try:
            async with self._connection() as connection:
                await connection.execute(
                    """
                    INSERT INTO agent_runs (
                        run_id, session_id, user_request, selected_agent_id,
                        execution_plan, route_data, status, stage,
                        approval_status, created_at, started_at, completed_at,
                        updated_at, result, error_info
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    values,
                )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise AgentRunRepositoryError("Could not save agent run") from exc
        return run

    async def get_run(self, run_id: UUID) -> AgentRun | None:
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    "SELECT * FROM agent_runs WHERE run_id = ?",
                    (str(run_id),),
                )
                row = await cursor.fetchone()
        except (aiosqlite.Error, OSError) as exc:
            raise AgentRunRepositoryError("Could not retrieve agent run") from exc
        return self._run_from_row(row) if row is not None else None

    async def list_runs(
        self, *, limit: int = 50, status: AgentRunStatus | None = None
    ) -> list[AgentRun]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        query = "SELECT * FROM agent_runs"
        parameters: tuple[object, ...] = ()
        if status is not None:
            query += " WHERE status = ?"
            parameters = (status.value,)
        query += " ORDER BY created_at DESC, run_id LIMIT ?"
        parameters += (limit,)
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(query, parameters)
                rows = await cursor.fetchall()
        except (aiosqlite.Error, OSError) as exc:
            raise AgentRunRepositoryError("Could not list agent runs") from exc
        return [self._run_from_row(row) for row in rows]

    async def save_run(self, run: AgentRun) -> AgentRun:
        values = self._values(run)
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    """
                    UPDATE agent_runs SET
                        session_id = ?, user_request = ?, selected_agent_id = ?,
                        execution_plan = ?, route_data = ?, status = ?, stage = ?,
                        approval_status = ?, created_at = ?, started_at = ?,
                        completed_at = ?, updated_at = ?, result = ?, error_info = ?
                    WHERE run_id = ?
                    """,
                    values[1:] + (values[0],),
                )
                if cursor.rowcount == 0:
                    raise AgentRunRepositoryError("Agent run does not exist")
                await connection.commit()
        except AgentRunRepositoryError:
            raise
        except (aiosqlite.Error, OSError) as exc:
            raise AgentRunRepositoryError("Could not update agent run") from exc
        return run

    @staticmethod
    def _values(run: AgentRun) -> tuple[object, ...]:
        return (
            str(run.run_id),
            str(run.session_id),
            run.request,
            run.selected_agent_id,
            json.dumps(
                [step.model_dump(mode="json") for step in run.execution_plan],
                ensure_ascii=False,
                separators=(",", ":"),
            ),
            (
                json.dumps(
                    run.route_data,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                if run.route_data is not None
                else None
            ),
            run.status.value,
            run.stage.value,
            run.approval_status.value,
            run.created_at.isoformat(),
            run.started_at.isoformat() if run.started_at else None,
            run.completed_at.isoformat() if run.completed_at else None,
            run.updated_at.isoformat(),
            run.result,
            (
                json.dumps(run.error_info, ensure_ascii=False, separators=(",", ":"))
                if run.error_info is not None
                else None
            ),
        )

    @staticmethod
    def _run_from_row(row: aiosqlite.Row) -> AgentRun:
        return AgentRun(
            run_id=UUID(row["run_id"]),
            session_id=UUID(row["session_id"]),
            request=row["user_request"],
            selected_agent_id=row["selected_agent_id"],
            execution_plan=json.loads(row["execution_plan"]),
            route_data=(
                json.loads(row["route_data"])
                if row["route_data"] is not None
                else None
            ),
            status=AgentRunStatus(row["status"]),
            stage=row["stage"],
            approval_status=row["approval_status"],
            created_at=row["created_at"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
            updated_at=row["updated_at"],
            result=row["result"],
            error_info=(
                json.loads(row["error_info"])
                if row["error_info"] is not None
                else None
            ),
        )

