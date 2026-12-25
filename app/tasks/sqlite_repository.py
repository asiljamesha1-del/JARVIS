"""SQLite task repository, sharing the application's database file."""

from collections.abc import AsyncGenerator, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from uuid import uuid4

import aiosqlite

from app.models.task import (
    PendingTaskConfirmation,
    TaskPriority,
    TaskRecord,
    TaskStatus,
)
from app.tasks.repository import TaskRepositoryError


class SQLiteTaskRepository:
    def __init__(self, database_path: Path | str) -> None:
        self.database_path = Path(database_path)

    @asynccontextmanager
    async def _connection(self) -> AsyncGenerator[aiosqlite.Connection, None]:
        connection = await aiosqlite.connect(str(self.database_path))
        try:
            connection.row_factory = aiosqlite.Row
            await connection.execute("PRAGMA foreign_keys = ON")
            yield connection
        finally:
            await connection.close()

    async def initialize(self) -> None:
        try:
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
            async with self._connection() as connection:
                await connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS tasks (
                        id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        description TEXT NOT NULL,
                        status TEXT NOT NULL CHECK(
                            status IN (
                                'pending',
                                'in_progress',
                                'completed',
                                'cancelled'
                            )
                        ),
                        priority TEXT CHECK(
                            priority IS NULL OR
                            priority IN ('low', 'medium', 'high')
                        ),
                        due_date TEXT,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                await connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_tasks_status_due_date
                    ON tasks(status, due_date)
                    """
                )
                await connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_tasks_created_at_id
                    ON tasks(created_at, id)
                    """
                )
                await connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS pending_task_confirmations (
                        session_id TEXT PRIMARY KEY
                            REFERENCES sessions(id) ON DELETE CASCADE,
                        task_id TEXT NOT NULL
                            REFERENCES tasks(id) ON DELETE CASCADE,
                        code TEXT NOT NULL,
                        language TEXT NOT NULL DEFAULT 'english',
                        expires_at TEXT NOT NULL
                    )
                    """
                )
                cursor = await connection.execute(
                    "PRAGMA table_info(pending_task_confirmations)"
                )
                confirmation_columns = {
                    row["name"] for row in await cursor.fetchall()
                }
                if "language" not in confirmation_columns:
                    await connection.execute(
                        """
                        ALTER TABLE pending_task_confirmations
                        ADD COLUMN language TEXT NOT NULL DEFAULT 'english'
                        """
                    )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise TaskRepositoryError("Could not initialize task storage") from exc

    async def create_task(
        self,
        *,
        title: str,
        description: str,
        due_date: datetime | None,
        priority: TaskPriority | None,
    ) -> TaskRecord:
        task_id = str(uuid4())
        now = self._local_now_utc()
        due_date_value = (
            self._serialize_datetime(due_date) if due_date is not None else None
        )
        try:
            async with self._connection() as connection:
                await connection.execute(
                    """
                    INSERT INTO tasks (
                        id, title, description, status, priority, due_date,
                        created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        task_id,
                        title,
                        description,
                        TaskStatus.PENDING.value,
                        priority.value if priority is not None else None,
                        due_date_value,
                        self._serialize_datetime(now),
                        self._serialize_datetime(now),
                    ),
                )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise TaskRepositoryError("Could not create task") from exc
        return TaskRecord(
            id=task_id,
            title=title,
            description=description,
            status=TaskStatus.PENDING,
            priority=priority,
            due_date=(
                due_date.astimezone(timezone.utc)
                if due_date is not None
                else None
            ),
            created_at=now,
            updated_at=now,
        )

    async def get_task(self, task_id: str) -> TaskRecord | None:
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    "SELECT * FROM tasks WHERE id = ?", (task_id,)
                )
                row = await cursor.fetchone()
        except (aiosqlite.Error, OSError) as exc:
            raise TaskRepositoryError("Could not retrieve task") from exc
        return self._task_from_row(row) if row is not None else None

    async def list_tasks(
        self, status: TaskStatus | None = None
    ) -> list[TaskRecord]:
        if status is None:
            return await self._query_tasks("ORDER BY created_at DESC, id")
        return await self._query_tasks(
            "WHERE status = ? ORDER BY created_at DESC, id",
            (status.value,),
        )

    async def list_upcoming(self) -> list[TaskRecord]:
        now = self._serialize_datetime(self._local_now_utc())
        return await self._query_tasks(
            """
            WHERE status IN ('pending', 'in_progress')
              AND due_date IS NOT NULL
              AND due_date >= ?
            ORDER BY due_date, id
            """,
            (now,),
        )

    async def list_overdue(self) -> list[TaskRecord]:
        now = self._serialize_datetime(self._local_now_utc())
        return await self._query_tasks(
            """
            WHERE status IN ('pending', 'in_progress')
              AND due_date IS NOT NULL
              AND due_date < ?
            ORDER BY due_date, id
            """,
            (now,),
        )

    async def _query_tasks(
        self, query_suffix: str, parameters: Sequence[object] = ()
    ) -> list[TaskRecord]:
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    f"SELECT * FROM tasks {query_suffix}", parameters
                )
                rows = await cursor.fetchall()
        except (aiosqlite.Error, OSError) as exc:
            raise TaskRepositoryError("Could not list tasks") from exc
        return [self._task_from_row(row) for row in rows]

    async def update_task(
        self, task_id: str, updates: Mapping[str, object]
    ) -> TaskRecord | None:
        allowed_columns = {
            "title",
            "description",
            "due_date",
            "priority",
            "status",
        }
        if not updates or not set(updates).issubset(allowed_columns):
            raise ValueError("Task update contains no fields or an invalid field")

        assignments: list[str] = []
        values: list[object] = []
        for field, value in updates.items():
            if field == "due_date":
                if value is not None and not isinstance(value, datetime):
                    raise ValueError("due_date must be a datetime or None")
                value = (
                    self._serialize_datetime(value)
                    if value is not None
                    else None
                )
            elif field in {"priority", "status"} and value is not None:
                if isinstance(value, Enum):
                    value = value.value
                if not isinstance(value, str):
                    raise ValueError(f"{field} must be a string enum value")
            elif field in {"title", "description"} and not isinstance(value, str):
                raise ValueError(f"{field} must be text")
            assignments.append(f"{field} = ?")
            values.append(value)

        now = self._serialize_datetime(self._local_now_utc())
        assignments.append("updated_at = ?")
        values.extend((now, task_id))
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    f"UPDATE tasks SET {', '.join(assignments)} WHERE id = ?",
                    values,
                )
                await connection.commit()
                if cursor.rowcount == 0:
                    return None
                updated_cursor = await connection.execute(
                    "SELECT * FROM tasks WHERE id = ?", (task_id,)
                )
                row = await updated_cursor.fetchone()
        except (aiosqlite.Error, OSError) as exc:
            raise TaskRepositoryError("Could not update task") from exc
        return self._task_from_row(row) if row is not None else None

    async def delete_task(self, task_id: str) -> bool:
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    "DELETE FROM tasks WHERE id = ?", (task_id,)
                )
                await connection.commit()
                return cursor.rowcount > 0
        except (aiosqlite.Error, OSError) as exc:
            raise TaskRepositoryError("Could not delete task") from exc

    async def create_delete_confirmation(
        self,
        session_id: str,
        task_id: str,
        code: str,
        language: str,
        expires_at: datetime,
    ) -> None:
        expiry = self._serialize_datetime(expires_at)
        try:
            async with self._connection() as connection:
                await connection.execute(
                    """
                    INSERT INTO pending_task_confirmations (
                        session_id, task_id, code, language, expires_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        task_id = excluded.task_id,
                        code = excluded.code,
                        language = excluded.language,
                        expires_at = excluded.expires_at
                    """,
                    (session_id, task_id, code, language, expiry),
                )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise TaskRepositoryError(
                "Could not save task delete confirmation"
            ) from exc

    async def get_delete_confirmation(
        self, session_id: str, now: datetime
    ) -> PendingTaskConfirmation | None:
        current_time = self._serialize_datetime(now)
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    """
                    SELECT session_id, task_id, code, language, expires_at
                    FROM pending_task_confirmations
                    WHERE session_id = ?
                    """,
                    (session_id,),
                )
                row = await cursor.fetchone()
                if row is None:
                    return None
                expires_at = datetime.fromisoformat(row["expires_at"])
                if row["expires_at"] <= current_time:
                    await connection.execute(
                        """
                        DELETE FROM pending_task_confirmations
                        WHERE session_id = ?
                        """,
                        (session_id,),
                    )
                    await connection.commit()
                    return None
        except (aiosqlite.Error, OSError) as exc:
            raise TaskRepositoryError(
                "Could not retrieve task delete confirmation"
            ) from exc
        return PendingTaskConfirmation(
            session_id=row["session_id"],
            task_id=row["task_id"],
            code=row["code"],
            language=row["language"],
            expires_at=expires_at,
        )

    async def clear_delete_confirmation(self, session_id: str) -> None:
        try:
            async with self._connection() as connection:
                await connection.execute(
                    """
                    DELETE FROM pending_task_confirmations
                    WHERE session_id = ?
                    """,
                    (session_id,),
                )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise TaskRepositoryError(
                "Could not clear task delete confirmation"
            ) from exc

    @staticmethod
    def _local_now_utc() -> datetime:
        return datetime.now().astimezone().astimezone(timezone.utc)

    @staticmethod
    def _serialize_datetime(value: datetime) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Datetime values must include a timezone")
        return value.astimezone(timezone.utc).isoformat(timespec="microseconds")

    @classmethod
    def _task_from_row(cls, row: aiosqlite.Row) -> TaskRecord:
        return TaskRecord(
            id=row["id"],
            title=row["title"],
            description=row["description"],
            status=TaskStatus(row["status"]),
            priority=(
                TaskPriority(row["priority"])
                if row["priority"] is not None
                else None
            ),
            due_date=(
                datetime.fromisoformat(row["due_date"])
                if row["due_date"] is not None
                else None
            ),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )
