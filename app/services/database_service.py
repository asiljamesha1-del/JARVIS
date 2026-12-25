"""SQLite implementation of the conversation repository."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import aiosqlite

from app.models.conversation import (
    ConversationMessage,
    ConversationSession,
    MessageRole,
)


class DatabaseError(Exception):
    """Raised when conversation persistence cannot complete."""


class SQLiteConversationDatabase:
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
                await connection.execute("PRAGMA journal_mode = WAL")
                await connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS sessions (
                        id TEXT PRIMARY KEY,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                await connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id TEXT NOT NULL
                            REFERENCES sessions(id) ON DELETE CASCADE,
                        role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                        content TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                await connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS
                        idx_messages_session_id_id
                    ON messages(session_id, id)
                    """
                )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise DatabaseError("Could not initialize conversation storage") from exc

    async def create_session(self) -> str:
        session_id = str(uuid4())
        timestamp = self._now()
        try:
            async with self._connection() as connection:
                await connection.execute(
                    """
                    INSERT INTO sessions (id, created_at, updated_at)
                    VALUES (?, ?, ?)
                    """,
                    (session_id, timestamp, timestamp),
                )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise DatabaseError("Could not create conversation session") from exc
        return session_id

    async def get_session(self, session_id: str) -> ConversationSession | None:
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    """
                    SELECT id, created_at, updated_at
                    FROM sessions
                    WHERE id = ?
                    """,
                    (session_id,),
                )
                row = await cursor.fetchone()
        except (aiosqlite.Error, OSError) as exc:
            raise DatabaseError("Could not retrieve conversation session") from exc
        return self._session_from_row(row) if row is not None else None

    async def list_sessions(self) -> list[ConversationSession]:
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    """
                    SELECT id, created_at, updated_at
                    FROM sessions
                    ORDER BY updated_at DESC, id
                    """
                )
                rows = await cursor.fetchall()
        except (aiosqlite.Error, OSError) as exc:
            raise DatabaseError("Could not list conversation sessions") from exc
        return [self._session_from_row(row) for row in rows]

    async def add_message(
        self, session_id: str, role: MessageRole, content: str
    ) -> ConversationMessage:
        timestamp = self._now()
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    """
                    INSERT INTO messages (session_id, role, content, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (session_id, role, content, timestamp),
                )
                await connection.execute(
                    "UPDATE sessions SET updated_at = ? WHERE id = ?",
                    (timestamp, session_id),
                )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise DatabaseError("Could not save conversation message") from exc

        if cursor.lastrowid is None:
            raise DatabaseError("Could not identify saved conversation message")
        return ConversationMessage(
            id=cursor.lastrowid,
            session_id=session_id,
            role=role,
            content=content,
            created_at=timestamp,
        )

    async def get_messages(
        self, session_id: str, limit: int | None = None
    ) -> list[ConversationMessage]:
        try:
            async with self._connection() as connection:
                if limit is None:
                    cursor = await connection.execute(
                        """
                        SELECT id, session_id, role, content, created_at
                        FROM messages
                        WHERE session_id = ?
                        ORDER BY id
                        """,
                        (session_id,),
                    )
                    rows = await cursor.fetchall()
                else:
                    cursor = await connection.execute(
                        """
                        SELECT id, session_id, role, content, created_at
                        FROM (
                            SELECT id, session_id, role, content, created_at
                            FROM messages
                            WHERE session_id = ?
                            ORDER BY id DESC
                            LIMIT ?
                        )
                        ORDER BY id
                        """,
                        (session_id, limit),
                    )
                    rows = await cursor.fetchall()
        except (aiosqlite.Error, OSError) as exc:
            raise DatabaseError("Could not retrieve conversation messages") from exc
        return [self._message_from_row(row) for row in rows]

    async def delete_session(self, session_id: str) -> bool:
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    "DELETE FROM sessions WHERE id = ?", (session_id,)
                )
                await connection.commit()
                deleted = cursor.rowcount > 0
        except (aiosqlite.Error, OSError) as exc:
            raise DatabaseError("Could not delete conversation session") from exc
        return deleted

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _session_from_row(row: aiosqlite.Row) -> ConversationSession:
        return ConversationSession(
            id=row["id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _message_from_row(row: aiosqlite.Row) -> ConversationMessage:
        return ConversationMessage(
            id=row["id"],
            session_id=row["session_id"],
            role=row["role"],
            content=row["content"],
            created_at=row["created_at"],
        )
