"""SQLite-backed reminder storage and scheduler coordination."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import aiosqlite

from app.models.reminder import (
    NotificationStatus,
    ReminderEventRecord,
    ReminderEventType,
    ReminderRecord,
    ReminderStatus,
)
from app.reminders.repository import (
    ReminderAlreadyExistsError,
    ReminderRepositoryError,
)


class SQLiteReminderRepository:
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
                    CREATE TABLE IF NOT EXISTS reminders (
                        id TEXT PRIMARY KEY,
                        -- Preserve reminder history so deleted tasks can be reconciled.
                        task_id TEXT NOT NULL,
                        reminder_time TEXT NOT NULL,
                        message TEXT NOT NULL,
                        status TEXT NOT NULL CHECK(
                            status IN ('scheduled', 'delivered', 'cancelled')
                        ),
                        notification_status TEXT NOT NULL CHECK(
                            notification_status IN (
                                'pending', 'dispatching', 'delivered',
                                'failed', 'cancelled'
                            )
                        ),
                        created_at TEXT NOT NULL,
                        snooze_count INTEGER NOT NULL DEFAULT 0
                            CHECK(snooze_count >= 0),
                        last_notification_at TEXT,
                        dispatch_started_at TEXT
                    )
                    """
                )
                await connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_reminders_due
                    ON reminders(status, notification_status, reminder_time)
                    """
                )
                await connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_reminders_task
                    ON reminders(task_id, created_at)
                    """
                )
                await connection.execute(
                    """
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_reminders_task_time_unique
                    ON reminders(task_id, reminder_time)
                    """
                )
                await connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS reminder_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        reminder_id TEXT NOT NULL
                            REFERENCES reminders(id) ON DELETE CASCADE,
                        task_id TEXT NOT NULL,
                        event_type TEXT NOT NULL CHECK(
                            event_type IN (
                                'created', 'snoozed', 'cancelled',
                                'dispatching', 'delivered', 'failed',
                                'interrupted', 'task_missing', 'task_inactive'
                            )
                        ),
                        occurred_at TEXT NOT NULL,
                        details TEXT
                    )
                    """
                )
                await connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_reminder_events_history
                    ON reminder_events(occurred_at DESC, id DESC)
                    """
                )
                await connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS reminder_scheduler_lease (
                        name TEXT PRIMARY KEY,
                        owner_id TEXT NOT NULL,
                        expires_at TEXT NOT NULL
                    )
                    """
                )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise ReminderRepositoryError(
                "Could not initialize reminder storage"
            ) from exc

    async def find_reminder(
        self, task_id: str, reminder_time: datetime
    ) -> ReminderRecord | None:
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    """
                    SELECT * FROM reminders
                    WHERE task_id = ? AND reminder_time = ?
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (task_id, self._serialize_datetime(reminder_time)),
                )
                row = await cursor.fetchone()
        except (aiosqlite.Error, OSError, ValueError) as exc:
            raise ReminderRepositoryError(
                "Could not find an equivalent reminder"
            ) from exc
        return self._reminder_from_row(row) if row is not None else None

    async def create_reminder(
        self, *, task_id: str, reminder_time: datetime, message: str
    ) -> ReminderRecord:
        reminder_id = str(uuid4())
        now = self._now_utc()
        reminder_time_value = self._serialize_datetime(reminder_time)
        now_value = self._serialize_datetime(now)
        try:
            async with self._connection() as connection:
                await connection.execute("BEGIN IMMEDIATE")
                await connection.execute(
                    """
                    INSERT INTO reminders (
                        id, task_id, reminder_time, message, status,
                        notification_status, created_at, snooze_count
                    )
                    VALUES (?, ?, ?, ?, 'scheduled', 'pending', ?, 0)
                    """,
                    (
                        reminder_id,
                        task_id,
                        reminder_time_value,
                        message,
                        now_value,
                    ),
                )
                await self._insert_event(
                    connection,
                    reminder_id,
                    task_id,
                    ReminderEventType.CREATED,
                    now_value,
                    None,
                )
                await connection.commit()
        except aiosqlite.IntegrityError as exc:
            raise ReminderAlreadyExistsError(
                "An active reminder already exists for this task and time"
            ) from exc
        except (aiosqlite.Error, OSError, ValueError) as exc:
            raise ReminderRepositoryError("Could not create reminder") from exc
        reminder = await self.get_reminder(reminder_id)
        if reminder is None:
            raise ReminderRepositoryError("Created reminder could not be retrieved")
        return reminder

    async def get_reminder(self, reminder_id: str) -> ReminderRecord | None:
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
                )
                row = await cursor.fetchone()
        except aiosqlite.Error as exc:
            raise ReminderRepositoryError("Could not retrieve reminder") from exc
        return self._reminder_from_row(row) if row is not None else None

    async def list_reminders(
        self, status: ReminderStatus | None = None
    ) -> list[ReminderRecord]:
        query = "SELECT * FROM reminders"
        parameters: tuple[str, ...] = ()
        if status is not None:
            query += " WHERE status = ?"
            parameters = (status.value,)
        query += " ORDER BY reminder_time, id"
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(query, parameters)
                rows = await cursor.fetchall()
        except aiosqlite.Error as exc:
            raise ReminderRepositoryError("Could not list reminders") from exc
        return [self._reminder_from_row(row) for row in rows]

    async def get_history(self, limit: int = 100) -> list[ReminderEventRecord]:
        try:
            async with self._connection() as connection:
                cursor = await connection.execute(
                    """
                    SELECT * FROM reminder_events
                    ORDER BY occurred_at DESC, id DESC LIMIT ?
                    """,
                    (limit,),
                )
                rows = await cursor.fetchall()
        except aiosqlite.Error as exc:
            raise ReminderRepositoryError(
                "Could not retrieve reminder history"
            ) from exc
        return [self._event_from_row(row) for row in rows]

    async def snooze_reminder(
        self, reminder_id: str, reminder_time: datetime, minutes: int
    ) -> ReminderRecord | None:
        now = self._serialize_datetime(self._now_utc())
        reminder_time_value = self._serialize_datetime(reminder_time)
        try:
            async with self._connection() as connection:
                await connection.execute("BEGIN IMMEDIATE")
                cursor = await connection.execute(
                    """
                    UPDATE reminders
                    SET reminder_time = ?, notification_status = 'pending',
                        status = 'scheduled', snooze_count = snooze_count + 1,
                        dispatch_started_at = NULL
                    WHERE id = ? AND status != 'cancelled'
                      AND notification_status != 'dispatching'
                    """,
                    (reminder_time_value, reminder_id),
                )
                if cursor.rowcount == 0:
                    await connection.rollback()
                    return None
                task_cursor = await connection.execute(
                    "SELECT task_id FROM reminders WHERE id = ?", (reminder_id,)
                )
                task_row = await task_cursor.fetchone()
                await self._insert_event(
                    connection,
                    reminder_id,
                    task_row["task_id"],
                    ReminderEventType.SNOOZED,
                    now,
                    f"Snoozed for {minutes} minutes",
                )
                await connection.commit()
        except aiosqlite.IntegrityError as exc:
            raise ReminderAlreadyExistsError(
                "Snoozing would duplicate an active reminder"
            ) from exc
        except (aiosqlite.Error, OSError, ValueError) as exc:
            raise ReminderRepositoryError("Could not snooze reminder") from exc
        return await self.get_reminder(reminder_id)

    async def cancel_reminder(self, reminder_id: str) -> ReminderRecord | None:
        now = self._serialize_datetime(self._now_utc())
        try:
            async with self._connection() as connection:
                await connection.execute("BEGIN IMMEDIATE")
                cursor = await connection.execute(
                    """
                    UPDATE reminders
                    SET status = 'cancelled', notification_status = 'cancelled',
                        dispatch_started_at = NULL
                    WHERE id = ? AND status = 'scheduled'
                      AND notification_status != 'dispatching'
                    """,
                    (reminder_id,),
                )
                if cursor.rowcount == 0:
                    await connection.rollback()
                    return None
                task_cursor = await connection.execute(
                    "SELECT task_id FROM reminders WHERE id = ?", (reminder_id,)
                )
                task_row = await task_cursor.fetchone()
                await self._insert_event(
                    connection,
                    reminder_id,
                    task_row["task_id"],
                    ReminderEventType.CANCELLED,
                    now,
                    None,
                )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise ReminderRepositoryError("Could not cancel reminder") from exc
        return await self.get_reminder(reminder_id)

    async def claim_due_reminders(
        self, now: datetime, limit: int = 50
    ) -> list[ReminderRecord]:
        now_value = self._serialize_datetime(now)
        try:
            async with self._connection() as connection:
                await connection.execute("BEGIN IMMEDIATE")
                cursor = await connection.execute(
                    """
                    SELECT id, task_id FROM reminders
                    WHERE status = 'scheduled'
                      AND notification_status = 'pending'
                      AND reminder_time <= ?
                    ORDER BY reminder_time, id LIMIT ?
                    """,
                    (now_value, limit),
                )
                rows = await cursor.fetchall()
                for row in rows:
                    await connection.execute(
                        """
                        UPDATE reminders
                        SET notification_status = 'dispatching',
                            dispatch_started_at = ?
                        WHERE id = ? AND notification_status = 'pending'
                        """,
                        (now_value, row["id"]),
                    )
                    await self._insert_event(
                        connection,
                        row["id"],
                        row["task_id"],
                        ReminderEventType.DISPATCHING,
                        now_value,
                        None,
                    )
                await connection.commit()
        except (aiosqlite.Error, OSError, ValueError) as exc:
            raise ReminderRepositoryError(
                "Could not claim due reminders"
            ) from exc
        claimed: list[ReminderRecord] = []
        for row in rows:
            reminder = await self.get_reminder(row["id"])
            if reminder is not None:
                claimed.append(reminder)
        return claimed

    async def mark_delivered(
        self, reminder_id: str, delivered_at: datetime
    ) -> bool:
        at = self._serialize_datetime(delivered_at)
        try:
            async with self._connection() as connection:
                await connection.execute("BEGIN IMMEDIATE")
                cursor = await connection.execute(
                    """
                    UPDATE reminders
                    SET status = 'delivered', notification_status = 'delivered',
                        last_notification_at = ?, dispatch_started_at = NULL
                    WHERE id = ? AND status = 'scheduled'
                      AND notification_status = 'dispatching'
                    """,
                    (at, reminder_id),
                )
                if cursor.rowcount:
                    row_cursor = await connection.execute(
                        "SELECT task_id FROM reminders WHERE id = ?",
                        (reminder_id,),
                    )
                    row = await row_cursor.fetchone()
                    await self._insert_event(
                        connection,
                        reminder_id,
                        row["task_id"],
                        ReminderEventType.DELIVERED,
                        at,
                        None,
                    )
                await connection.commit()
                return cursor.rowcount > 0
        except (aiosqlite.Error, OSError, ValueError) as exc:
            raise ReminderRepositoryError(
                "Could not mark reminder delivered"
            ) from exc

    async def mark_failed(
        self, reminder_id: str, failed_at: datetime, details: str
    ) -> bool:
        at = self._serialize_datetime(failed_at)
        try:
            async with self._connection() as connection:
                await connection.execute("BEGIN IMMEDIATE")
                cursor = await connection.execute(
                    """
                    UPDATE reminders
                    SET notification_status = 'failed',
                        dispatch_started_at = NULL
                    WHERE id = ? AND status = 'scheduled'
                      AND notification_status = 'dispatching'
                    """,
                    (reminder_id,),
                )
                if cursor.rowcount:
                    row_cursor = await connection.execute(
                        "SELECT task_id FROM reminders WHERE id = ?",
                        (reminder_id,),
                    )
                    row = await row_cursor.fetchone()
                    await self._insert_event(
                        connection,
                        reminder_id,
                        row["task_id"],
                        ReminderEventType.FAILED,
                        at,
                        details[:500],
                    )
                await connection.commit()
                return cursor.rowcount > 0
        except (aiosqlite.Error, OSError, ValueError) as exc:
            raise ReminderRepositoryError("Could not record delivery failure") from exc

    async def mark_task_unavailable(
        self, reminder_id: str, occurred_at: datetime, task_exists: bool
    ) -> bool:
        at = self._serialize_datetime(occurred_at)
        event_type = (
            ReminderEventType.TASK_INACTIVE
            if task_exists
            else ReminderEventType.TASK_MISSING
        )
        details = "Task is no longer active" if task_exists else "Task was deleted"
        try:
            async with self._connection() as connection:
                await connection.execute("BEGIN IMMEDIATE")
                cursor = await connection.execute(
                    """
                    UPDATE reminders
                    SET status = 'cancelled', notification_status = 'cancelled'
                    WHERE id = ? AND status = 'scheduled'
                      AND notification_status = 'dispatching'
                    """,
                    (reminder_id,),
                )
                if cursor.rowcount:
                    row_cursor = await connection.execute(
                        "SELECT task_id FROM reminders WHERE id = ?",
                        (reminder_id,),
                    )
                    row = await row_cursor.fetchone()
                    await self._insert_event(
                        connection,
                        reminder_id,
                        row["task_id"],
                        event_type,
                        at,
                        details,
                    )
                await connection.commit()
                return cursor.rowcount > 0
        except (aiosqlite.Error, OSError, ValueError) as exc:
            raise ReminderRepositoryError(
                "Could not cancel reminder for unavailable task"
            ) from exc

    async def recover_interrupted(self, occurred_at: datetime) -> int:
        at = self._serialize_datetime(occurred_at)
        try:
            async with self._connection() as connection:
                await connection.execute("BEGIN IMMEDIATE")
                cursor = await connection.execute(
                    """
                    SELECT id, task_id FROM reminders
                    WHERE status = 'scheduled'
                      AND notification_status = 'dispatching'
                    """
                )
                rows = await cursor.fetchall()
                await connection.execute(
                    """
                    UPDATE reminders
                    SET notification_status = 'failed',
                        dispatch_started_at = NULL
                    WHERE status = 'scheduled'
                      AND notification_status = 'dispatching'
                    """
                )
                for row in rows:
                    await self._insert_event(
                        connection,
                        row["id"],
                        row["task_id"],
                        ReminderEventType.INTERRUPTED,
                        at,
                        "Delivery outcome uncertain; not resent to avoid duplicates",
                    )
                await connection.commit()
                return len(rows)
        except (aiosqlite.Error, OSError, ValueError) as exc:
            raise ReminderRepositoryError(
                "Could not recover interrupted reminder delivery"
            ) from exc

    async def acquire_scheduler_lease(
        self, owner_id: str, now: datetime, expires_at: datetime
    ) -> bool:
        now_value = self._serialize_datetime(now)
        expiry_value = self._serialize_datetime(expires_at)
        try:
            async with self._connection() as connection:
                await connection.execute("BEGIN IMMEDIATE")
                cursor = await connection.execute(
                    """
                    SELECT owner_id, expires_at
                    FROM reminder_scheduler_lease
                    WHERE name = 'reminder-dispatcher'
                    """
                )
                row = await cursor.fetchone()
                if row is None:
                    await connection.execute(
                        """
                        INSERT INTO reminder_scheduler_lease
                            (name, owner_id, expires_at)
                        VALUES ('reminder-dispatcher', ?, ?)
                        """,
                        (owner_id, expiry_value),
                    )
                    acquired = True
                elif row["owner_id"] == owner_id or row["expires_at"] <= now_value:
                    await connection.execute(
                        """
                        UPDATE reminder_scheduler_lease
                        SET owner_id = ?, expires_at = ?
                        WHERE name = 'reminder-dispatcher'
                        """,
                        (owner_id, expiry_value),
                    )
                    acquired = True
                else:
                    acquired = False
                await connection.commit()
                return acquired
        except (aiosqlite.Error, OSError, ValueError) as exc:
            raise ReminderRepositoryError(
                "Could not acquire reminder scheduler lease"
            ) from exc

    async def release_scheduler_lease(self, owner_id: str) -> None:
        try:
            async with self._connection() as connection:
                await connection.execute(
                    """
                    DELETE FROM reminder_scheduler_lease
                    WHERE name = 'reminder-dispatcher' AND owner_id = ?
                    """,
                    (owner_id,),
                )
                await connection.commit()
        except (aiosqlite.Error, OSError) as exc:
            raise ReminderRepositoryError(
                "Could not release reminder scheduler lease"
            ) from exc

    @staticmethod
    async def _insert_event(
        connection: aiosqlite.Connection,
        reminder_id: str,
        task_id: str,
        event_type: ReminderEventType,
        occurred_at: str,
        details: str | None,
    ) -> None:
        await connection.execute(
            """
            INSERT INTO reminder_events (
                reminder_id, task_id, event_type, occurred_at, details
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                reminder_id,
                task_id,
                event_type.value,
                occurred_at,
                details,
            ),
        )

    @staticmethod
    def _now_utc() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _serialize_datetime(value: datetime) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Datetime values must include a timezone")
        return value.astimezone(timezone.utc).isoformat(timespec="microseconds")

    @staticmethod
    def _reminder_from_row(row: aiosqlite.Row) -> ReminderRecord:
        return ReminderRecord(
            id=row["id"],
            task_id=row["task_id"],
            reminder_time=datetime.fromisoformat(row["reminder_time"]),
            message=row["message"],
            status=ReminderStatus(row["status"]),
            notification_status=NotificationStatus(row["notification_status"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            snooze_count=row["snooze_count"],
            last_notification_at=(
                datetime.fromisoformat(row["last_notification_at"])
                if row["last_notification_at"] is not None
                else None
            ),
            dispatch_started_at=(
                datetime.fromisoformat(row["dispatch_started_at"])
                if row["dispatch_started_at"] is not None
                else None
            ),
        )

    @staticmethod
    def _event_from_row(row: aiosqlite.Row) -> ReminderEventRecord:
        return ReminderEventRecord(
            id=row["id"],
            reminder_id=row["reminder_id"],
            task_id=row["task_id"],
            event_type=ReminderEventType(row["event_type"]),
            occurred_at=datetime.fromisoformat(row["occurred_at"]),
            details=row["details"],
        )
