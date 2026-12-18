from __future__ import annotations

import sqlite3
from contextlib import contextmanager
import os
from pathlib import Path
import tempfile
from typing import Iterator


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    plan TEXT NOT NULL,
    completion_notes TEXT NOT NULL DEFAULT '',
    is_completed INTEGER NOT NULL DEFAULT 0 CHECK (is_completed IN (0, 1)),
    estimated_minutes INTEGER,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    actual_seconds INTEGER,
    saved INTEGER NOT NULL DEFAULT 0 CHECK (saved IN (0, 1)),
    goal_id TEXT REFERENCES goals(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS goals (
    id TEXT PRIMARY KEY,
    period TEXT NOT NULL CHECK (period IN ('周', '月', '季', '年', '长期')),
    title TEXT NOT NULL,
    created_date TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    category TEXT NOT NULL,
    details TEXT NOT NULL,
    estimated_hours REAL NOT NULL CHECK (estimated_hours >= 0),
    reward_score INTEGER NOT NULL CHECK (reward_score >= 0),
    progress INTEGER NOT NULL CHECK (progress >= 0),
    is_completed INTEGER NOT NULL DEFAULT 0 CHECK (is_completed IN (0, 1)),
    accumulated_hours REAL NOT NULL DEFAULT 0 CHECK (accumulated_hours >= 0),
    parent_goal_id TEXT REFERENCES goals(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS goals_dates ON goals(start_date, end_date);

CREATE TABLE IF NOT EXISTS state_segments (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('SCHEDULE', 'EXECUTE', 'BIOLOGICAL', 'CONSUMER')),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    task_id TEXT REFERENCES tasks(id),
    rest_category TEXT,
    rest_item TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS one_active_state_segment
    ON state_segments((ended_at IS NULL))
    WHERE ended_at IS NULL;

CREATE TABLE IF NOT EXISTS logs (
    id TEXT PRIMARY KEY,
    occurred_at TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('SCHEDULE', 'EXECUTE', 'BIOLOGICAL', 'CONSUMER')),
    content TEXT NOT NULL,
    execution_duration_seconds INTEGER CHECK (
        execution_duration_seconds IS NULL OR execution_duration_seconds >= 0
    ),
    state_segment_id TEXT REFERENCES state_segments(id),
    UNIQUE (occurred_at, sequence)
);

CREATE INDEX IF NOT EXISTS logs_occurred_at ON logs(occurred_at DESC, sequence DESC);
CREATE INDEX IF NOT EXISTS state_segments_started_at ON state_segments(started_at);

CREATE TABLE IF NOT EXISTS health_items (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('reward', 'penalty')),
    unit TEXT NOT NULL,
    unit_factor REAL NOT NULL CHECK (unit_factor > 0),
    unit_points REAL NOT NULL CHECK (unit_points >= 0),
    note TEXT NOT NULL DEFAULT '',
    archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS health_records (
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL REFERENCES health_items(id),
    item_name TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    quantity REAL NOT NULL CHECK (quantity > 0),
    unit TEXT NOT NULL,
    unit_factor REAL NOT NULL CHECK (unit_factor > 0),
    kind TEXT NOT NULL CHECK (kind IN ('reward', 'penalty')),
    unit_points REAL NOT NULL CHECK (unit_points >= 0),
    points REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS health_records_occurred_at ON health_records(occurred_at);
CREATE INDEX IF NOT EXISTS health_records_item ON health_records(item_id);
"""

SCHEMA_VERSION = 11
STATUS_SCHEMA_VERSION = 5
LOCATION_MIGRATION_SETTING = "database_migrated_from"


def migrate_database_location(source: str | Path, destination: str | Path) -> bool:
    source_path = Path(source).resolve()
    destination_path = Path(destination).resolve()
    if source_path == destination_path or not source_path.exists():
        return False
    if destination_path.exists():
        connection = sqlite3.connect(
            destination_path.as_uri() + "?mode=ro", uri=True
        )
        try:
            has_settings = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'settings'"
            ).fetchone()
            marker = None
            if has_settings:
                row = connection.execute(
                    "SELECT value FROM settings WHERE key = ?",
                    (LOCATION_MIGRATION_SETTING,),
                ).fetchone()
                marker = row[0] if row else None
        finally:
            connection.close()
        if marker == str(source_path):
            return False
        raise FileExistsError(
            f"目标数据库已存在，未覆盖：{destination_path}。"
            "请先确认并处理两份数据库后再启动应用。"
        )

    destination_path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f"{destination_path.name}.",
        suffix=".tmp",
        dir=destination_path.parent,
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    source_connection = None
    destination_connection = None
    try:
        source_connection = sqlite3.connect(
            source_path.as_uri() + "?mode=ro", uri=True
        )
        destination_connection = sqlite3.connect(temporary_path)
        source_connection.backup(destination_connection)
        destination_connection.execute(
            "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        destination_connection.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (LOCATION_MIGRATION_SETTING, str(source_path)),
        )
        destination_connection.commit()
        integrity = destination_connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise sqlite3.DatabaseError(
                f"迁移副本完整性检查失败：{integrity}"
            )
        destination_connection.close()
        destination_connection = None
        os.rename(temporary_path, destination_path)
        return True
    finally:
        if source_connection is not None:
            source_connection.close()
        if destination_connection is not None:
            destination_connection.close()
        if temporary_path.exists():
            temporary_path.unlink()


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)
            task_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(tasks)")
            }
            if "completion_notes" not in task_columns:
                connection.execute(
                    "ALTER TABLE tasks ADD COLUMN completion_notes TEXT NOT NULL DEFAULT ''"
                )
            if "is_completed" not in task_columns:
                connection.execute(
                    "ALTER TABLE tasks ADD COLUMN is_completed INTEGER NOT NULL DEFAULT 0 "
                    "CHECK (is_completed IN (0, 1))"
                )
            if "goal_id" not in task_columns:
                connection.execute(
                    "ALTER TABLE tasks ADD COLUMN goal_id TEXT "
                    "REFERENCES goals(id) ON DELETE SET NULL"
                )
            goal_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(goals)")
            }
            if "accumulated_hours" not in goal_columns:
                connection.execute(
                    "ALTER TABLE goals ADD COLUMN accumulated_hours REAL NOT NULL DEFAULT 0 "
                    "CHECK (accumulated_hours >= 0)"
                )
            if "parent_goal_id" not in goal_columns:
                connection.execute(
                    "ALTER TABLE goals ADD COLUMN parent_goal_id TEXT "
                    "REFERENCES goals(id) ON DELETE SET NULL"
                )
            if "short_name" in goal_columns:
                connection.execute("ALTER TABLE goals DROP COLUMN short_name")
            if self._goals_has_progress_upper_bound(connection):
                self._migrate_goal_progress_limit(connection)
            segment_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(state_segments)")
            }
            if "rest_category" not in segment_columns:
                connection.execute(
                    "ALTER TABLE state_segments ADD COLUMN rest_category TEXT"
                )
            if "rest_item" not in segment_columns:
                connection.execute(
                    "ALTER TABLE state_segments ADD COLUMN rest_item TEXT"
                )
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version < STATUS_SCHEMA_VERSION or not self._has_current_status_schema(connection):
                self._migrate_status_codes(connection)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _goals_has_progress_upper_bound(connection: sqlite3.Connection) -> bool:
        schema = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'goals'"
        ).fetchone()
        if schema is None or schema["sql"] is None:
            return False
        normalized = " ".join(schema["sql"].split()).lower()
        return "progress between 0 and 100" in normalized

    @staticmethod
    def _migrate_goal_progress_limit(connection: sqlite3.Connection) -> None:
        connection.execute("PRAGMA foreign_keys = OFF")
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                CREATE TABLE goals_progress_migration (
                    id TEXT PRIMARY KEY,
                    period TEXT NOT NULL CHECK (period IN ('周', '月', '季', '年', '长期')),
                    title TEXT NOT NULL,
                    created_date TEXT NOT NULL,
                    start_date TEXT NOT NULL,
                    end_date TEXT NOT NULL,
                    category TEXT NOT NULL,
                    details TEXT NOT NULL,
                    estimated_hours REAL NOT NULL CHECK (estimated_hours >= 0),
                    reward_score INTEGER NOT NULL CHECK (reward_score >= 0),
                    progress INTEGER NOT NULL CHECK (progress >= 0),
                    is_completed INTEGER NOT NULL DEFAULT 0 CHECK (is_completed IN (0, 1)),
                    accumulated_hours REAL NOT NULL DEFAULT 0 CHECK (accumulated_hours >= 0),
                    parent_goal_id TEXT REFERENCES goals(id) ON DELETE SET NULL
                )
                """
            )
            connection.execute(
                """
                INSERT INTO goals_progress_migration(
                    id, period, title, created_date, start_date, end_date,
                    category, details, estimated_hours, reward_score,
                    progress, is_completed, accumulated_hours, parent_goal_id
                )
                SELECT id, period, title, created_date, start_date, end_date,
                       category, details, estimated_hours, reward_score,
                       progress, is_completed, accumulated_hours, parent_goal_id
                FROM goals
                """
            )
            connection.execute("DROP TABLE goals")
            connection.execute(
                "ALTER TABLE goals_progress_migration RENAME TO goals"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS goals_dates ON goals(start_date, end_date)"
            )
            violations = connection.execute("PRAGMA foreign_key_check").fetchall()
            if violations:
                raise sqlite3.IntegrityError(
                    f"数据库迁移后存在 {len(violations)} 条外键错误"
                )
            connection.execute("COMMIT")
        except Exception:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            connection.execute("PRAGMA foreign_keys = ON")

    @staticmethod
    def _has_current_status_schema(connection: sqlite3.Connection) -> bool:
        schema = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'state_segments'"
        ).fetchone()
        if schema is None or schema["sql"] is None:
            return False
        schema_sql = schema["sql"]
        return all(
            status in schema_sql
            for status in ("'SCHEDULE'", "'EXECUTE'", "'BIOLOGICAL'", "'CONSUMER'")
        ) and not any(
            status in schema_sql
            for status in ("'REST'", "'REST_BIOLOGICAL'", "'REST_CONSUMER'")
        )

    @staticmethod
    def _migrate_status_codes(connection: sqlite3.Connection) -> None:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("ALTER TABLE logs RENAME TO logs_status_migration")
        connection.execute(
            "ALTER TABLE state_segments RENAME TO state_segments_status_migration"
        )
        connection.execute(
            """
            CREATE TABLE state_segments (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL CHECK (
                    status IN ('SCHEDULE', 'EXECUTE', 'BIOLOGICAL', 'CONSUMER')
                ),
                started_at TEXT NOT NULL,
                ended_at TEXT,
                task_id TEXT REFERENCES tasks(id),
                rest_category TEXT,
                rest_item TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE logs (
                id TEXT PRIMARY KEY,
                occurred_at TEXT NOT NULL,
                sequence INTEGER NOT NULL,
                type TEXT NOT NULL,
                status TEXT NOT NULL CHECK (
                    status IN ('SCHEDULE', 'EXECUTE', 'BIOLOGICAL', 'CONSUMER')
                ),
                content TEXT NOT NULL,
                execution_duration_seconds INTEGER CHECK (
                    execution_duration_seconds IS NULL OR execution_duration_seconds >= 0
                ),
                state_segment_id TEXT REFERENCES state_segments(id),
                UNIQUE (occurred_at, sequence)
            )
            """
        )
        connection.execute(
            """
            INSERT INTO state_segments(
                id, status, started_at, ended_at, task_id, rest_category, rest_item
            )
            SELECT id, CASE status
                       WHEN 'REST' THEN 'BIOLOGICAL'
                       WHEN 'REST_BIOLOGICAL' THEN 'BIOLOGICAL'
                       WHEN 'REST_CONSUMER' THEN 'CONSUMER'
                       ELSE status END,
                   started_at, ended_at, task_id,
                   CASE WHEN status IN ('SCHEDULE', 'EXECUTE') THEN NULL
                        WHEN status = 'REST_CONSUMER' THEN '消费者'
                        ELSE '生理起居' END,
                   CASE
                       WHEN status IN ('SCHEDULE', 'EXECUTE') THEN NULL
                       WHEN rest_item IS NOT NULL AND trim(rest_item) != '' THEN rest_item
                       WHEN status = 'REST_CONSUMER' THEN '看书'
                       ELSE '吃喝'
                   END
            FROM state_segments_status_migration
            """
        )
        connection.execute(
            """
            INSERT INTO logs(
                id, occurred_at, sequence, type, status, content,
                execution_duration_seconds, state_segment_id
            )
            SELECT id, occurred_at, sequence,
                   CASE type
                       WHEN 'START_REST' THEN 'START_BIOLOGICAL'
                       WHEN 'START_REST_BIOLOGICAL' THEN 'START_BIOLOGICAL'
                       WHEN 'START_REST_CONSUMER' THEN 'START_CONSUMER'
                       ELSE type END,
                   CASE status
                       WHEN 'REST' THEN 'BIOLOGICAL'
                       WHEN 'REST_BIOLOGICAL' THEN 'BIOLOGICAL'
                       WHEN 'REST_CONSUMER' THEN 'CONSUMER'
                       ELSE status END,
                   content,
                   execution_duration_seconds, state_segment_id
            FROM logs_status_migration
            """
        )
        connection.execute("DROP TABLE logs_status_migration")
        connection.execute("DROP TABLE state_segments_status_migration")
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS one_active_state_segment "
            "ON state_segments((ended_at IS NULL)) WHERE ended_at IS NULL"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS state_segments_started_at ON state_segments(started_at)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS logs_occurred_at ON logs(occurred_at DESC, sequence DESC)"
        )
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise sqlite3.IntegrityError(
                f"数据库迁移后存在 {len(violations)} 条外键错误"
            )

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
