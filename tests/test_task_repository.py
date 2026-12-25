"""Tests for task repository persistence and schema migrations."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

import aiosqlite

from app.services.database_service import SQLiteConversationDatabase
from app.tasks.sqlite_repository import SQLiteTaskRepository


class TaskRepositoryMigrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "jarvis.sqlite3"
        self.conversations = SQLiteConversationDatabase(self.database_path)
        self.tasks = SQLiteTaskRepository(self.database_path)
        await self.conversations.initialize()
        await self.tasks.initialize()

    async def test_initialize_migrates_legacy_confirmation_language_column(self) -> None:
        session_id = await self.conversations.create_session()
        task = await self.tasks.create_task(
            title="Legacy task",
            description="Keep its pending confirmation",
            due_date=None,
            priority=None,
        )
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()

        async with aiosqlite.connect(str(self.database_path)) as connection:
            await connection.execute("PRAGMA foreign_keys = ON")
            await connection.execute("DROP TABLE pending_task_confirmations")
            await connection.execute(
                """
                CREATE TABLE pending_task_confirmations (
                    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
                    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    code TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
                """
            )
            await connection.execute(
                """
                INSERT INTO pending_task_confirmations
                    (session_id, task_id, code, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, task.id, "ABC123", expires_at),
            )
            await connection.commit()

        await self.tasks.initialize()
        confirmation = await self.tasks.get_delete_confirmation(
            session_id, datetime.now(timezone.utc)
        )

        self.assertIsNotNone(confirmation)
        assert confirmation is not None
        self.assertEqual(confirmation.code, "ABC123")
        self.assertEqual(confirmation.language, "english")
