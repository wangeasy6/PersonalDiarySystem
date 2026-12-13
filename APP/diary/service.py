from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import uuid
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any

from .database import Database

STATUSES = {
    "SCHEDULE",
    "EXECUTE",
    "BIOLOGICAL",
    "CONSUMER",
}
STATUS_LABELS = {
    "SCHEDULE": "调度",
    "EXECUTE": "执行",
    "BIOLOGICAL": "生理起居",
    "CONSUMER": "消费者",
}
REST_CATEGORIES = ("生理起居", "消费者")
PHYSIOLOGICAL_REST_ITEMS = ("吃喝", "拉撒", "睡", "运动健康", "家务")
DEFAULT_CONSUMER_REST_ITEMS = ("看书", "电视电影", "流媒体视频")
GOAL_PERIODS = ("周", "月", "季", "年", "长期")
GOAL_PERIOD_ORDER = {period: index for index, period in enumerate(GOAL_PERIODS)}
HEALTH_KINDS = ("reward", "penalty")
_HEALTH_UNIT_PATTERN = re.compile(r"^\s*(\d+(?:\.\d+)?)")
START_LOG_TYPES = {
    "SCHEDULE": "START_SCHEDULE",
    "EXECUTE": "START_EXECUTE",
    "BIOLOGICAL": "START_BIOLOGICAL",
    "CONSUMER": "START_CONSUMER",
}


def local_now() -> datetime:
    return datetime.now().astimezone()


def parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value)


def elapsed_seconds(started_at: str, ended_at: str) -> int:
    return max(0, int((parse_datetime(ended_at) - parse_datetime(started_at)).total_seconds()))


class DiaryService:
    def __init__(self, database: Database):
        self.database = database
        self.initialize()

    def initialize(self) -> None:
        now = local_now().isoformat(timespec="seconds")
        with self.database.connect() as connection:
            active = connection.execute(
                "SELECT id FROM state_segments WHERE ended_at IS NULL"
            ).fetchone()
            if active is None:
                segment_id = uuid.uuid4().hex
                connection.execute(
                    "INSERT INTO state_segments(id, status, started_at) VALUES (?, 'SCHEDULE', ?)",
                    (segment_id, now),
                )
                self._insert_log(
                    connection,
                    now,
                    "SYSTEM_START",
                    "SCHEDULE",
                    "开始调度",
                    segment_id,
                )

    def _insert_log(
        self,
        connection: sqlite3.Connection,
        occurred_at: str,
        log_type: str,
        status: str,
        content: str,
        segment_id: str | None = None,
    ) -> None:
        sequence = connection.execute(
            "SELECT COALESCE(MAX(sequence), 0) + 1 FROM logs WHERE occurred_at = ?",
            (occurred_at,),
        ).fetchone()[0]
        connection.execute(
            """
            INSERT INTO logs(
                id, occurred_at, sequence, type, status, content,
                execution_duration_seconds, state_segment_id
            ) VALUES (?, ?, ?, ?, ?, ?, NULL, ?)
            """,
            (uuid.uuid4().hex, occurred_at, sequence, log_type, status, content, segment_id),
        )

    def current_state(self) -> dict[str, Any]:
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT s.*, t.name AS task_name, t.estimated_minutes,
                       t.started_at AS task_started_at, t.description, t.plan,
                       t.completion_notes, t.is_completed, t.goal_id
                FROM state_segments s
                LEFT JOIN tasks t ON t.id = s.task_id
                WHERE s.ended_at IS NULL
                """
            ).fetchone()
            if row is None:
                raise RuntimeError("数据库中没有活动状态区间")
            return dict(row)

    def logs(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int | None = 300,
    ) -> list[dict[str, Any]]:
        if (start_date is None) != (end_date is None):
            raise ValueError("开始日期和结束日期必须同时提供")
        if start_date is not None and end_date is not None and end_date < start_date:
            raise ValueError("结束日期不能早于开始日期")
        where_clause = ""
        parameters: list[Any] = []
        if start_date is not None and end_date is not None:
            where_clause = "WHERE substr(occurred_at, 1, 10) BETWEEN ? AND ?"
            parameters.extend((start_date.isoformat(), end_date.isoformat()))
        limit_clause = ""
        if limit is not None:
            limit_clause = "LIMIT ?"
            parameters.append(limit)
        with self.database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT occurred_at, type, status, content, execution_duration_seconds
                FROM logs
                {where_clause}
                ORDER BY occurred_at DESC, sequence DESC
                {limit_clause}
                """,
                parameters,
            ).fetchall()
            return [dict(row) for row in rows]

    @staticmethod
    def validate_goal(
        period: str,
        title: str,
        created_date: date,
        start_date: date,
        end_date: date,
        category: str,
        details: str,
        estimated_hours: float,
        reward_score: int,
        progress: int,
        is_completed: bool,
        parent_goal_id: str | None = None,
    ) -> tuple[str, str, str, str, str, str, str, float, int, int, bool, str | None]:
        if not isinstance(period, str) or not isinstance(title, str):
            raise ValueError("目标周期和题目格式无效")
        if not isinstance(category, str):
            raise ValueError("目标类别格式无效")
        if not isinstance(details, str):
            raise ValueError("目标详细内容格式无效")
        title = title.strip()
        category = category.strip()
        details = details.strip()
        if period not in GOAL_PERIODS:
            raise ValueError("目标周期必须为周、月、季、年或长期")
        if not 1 <= len(title) <= 100:
            raise ValueError("目标题目必填，且不能超过 100 个字符")
        if any(type(value) is not date for value in (created_date, start_date, end_date)):
            raise ValueError("制定日期和目标起止日期必须有效")
        if end_date < start_date:
            raise ValueError("目标结束日期不能早于开始日期")
        if not 1 <= len(category) <= 50:
            raise ValueError("目标类别必填，且不能超过 50 个字符")
        if len(details) > 2000:
            raise ValueError("目标详细内容不能超过 2000 个字符")
        if (
            isinstance(estimated_hours, bool)
            or not isinstance(estimated_hours, (int, float))
            or not 0 <= estimated_hours <= 100000
        ):
            raise ValueError("预计工时须为 0 到 100000 小时")
        if (
            isinstance(reward_score, bool)
            or not isinstance(reward_score, int)
            or not 0 <= reward_score <= 10000000
        ):
            raise ValueError("奖励分数须为 0 到 10000000")
        if (
            isinstance(progress, bool)
            or not isinstance(progress, int)
            or not 0 <= progress <= 100
        ):
            raise ValueError("当前进度须为 0 到 100")
        if not isinstance(is_completed, bool):
            raise ValueError("完成情况格式无效")
        if parent_goal_id is not None and (
            not isinstance(parent_goal_id, str) or not parent_goal_id
        ):
            raise ValueError("关联的长期目标无效")
        return (
            period,
            title,
            created_date.isoformat(),
            start_date.isoformat(),
            end_date.isoformat(),
            category,
            details,
            float(estimated_hours),
            int(reward_score),
            int(progress),
            bool(is_completed),
            parent_goal_id,
        )

    def goals(self, include_archived: bool = False) -> list[dict[str, Any]]:
        today = date.today().isoformat()
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT g.*, parent.period AS parent_period,
                       parent.title AS parent_title,
                       g.accumulated_hours
                         + CASE WHEN g.is_completed = 1
                                THEN g.reward_score ELSE -1 END AS earned_score
                FROM goals AS g
                LEFT JOIN goals AS parent ON parent.id = g.parent_goal_id
                ORDER BY g.is_completed, g.start_date, g.end_date,
                         g.title COLLATE NOCASE
                """
            ).fetchall()
        goals: list[dict[str, Any]] = []
        for row in rows:
            goal = dict(row)
            goal["archived"] = goal["end_date"] < today
            if include_archived or not goal["archived"]:
                goals.append(goal)
        return goals

    @staticmethod
    def _validate_goal_parent(
        connection: sqlite3.Connection,
        period: str,
        parent_goal_id: str | None,
        goal_id: str | None = None,
    ) -> None:
        if parent_goal_id is None:
            return
        if parent_goal_id == goal_id:
            raise ValueError("目标不能关联自身")
        parent = connection.execute(
            "SELECT period FROM goals WHERE id = ?", (parent_goal_id,)
        ).fetchone()
        if parent is None:
            raise ValueError("关联的长期目标不存在，请重新选择")
        if parent["period"] not in GOAL_PERIOD_ORDER:
            raise RuntimeError("关联目标的周期无效，无法建立目标层级")
        if GOAL_PERIOD_ORDER[parent["period"]] <= GOAL_PERIOD_ORDER[period]:
            raise ValueError("只能关联周期更长的目标")

    def create_goal(
        self,
        period: str,
        title: str,
        created_date: date,
        start_date: date,
        end_date: date,
        category: str,
        details: str,
        estimated_hours: float,
        reward_score: int,
        progress: int,
        is_completed: bool,
        parent_goal_id: str | None = None,
    ) -> str:
        values = self.validate_goal(
            period, title, created_date, start_date, end_date, category,
            details, estimated_hours, reward_score, progress,
            is_completed, parent_goal_id,
        )
        goal_id = uuid.uuid4().hex
        with self.database.connect() as connection:
            self._validate_goal_parent(connection, period, parent_goal_id)
            connection.execute(
                """
                INSERT INTO goals(
                    id, period, title, created_date, start_date, end_date,
                    category, details, estimated_hours, reward_score,
                    progress, is_completed, parent_goal_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (goal_id, *values[:-2], int(values[-2]), values[-1]),
            )
        return goal_id

    def update_goal(
        self,
        goal_id: str,
        period: str,
        title: str,
        created_date: date,
        start_date: date,
        end_date: date,
        category: str,
        details: str,
        estimated_hours: float,
        reward_score: int,
        progress: int,
        is_completed: bool,
        parent_goal_id: str | None = None,
    ) -> None:
        values = self.validate_goal(
            period, title, created_date, start_date, end_date, category,
            details, estimated_hours, reward_score, progress,
            is_completed, parent_goal_id,
        )
        with self.database.connect() as connection:
            self._validate_goal_parent(connection, period, parent_goal_id, goal_id)
            existing = connection.execute(
                "SELECT id FROM goals WHERE id = ?", (goal_id,)
            ).fetchone()
            if existing is None:
                raise RuntimeError("目标不存在或已被删除")
            children = connection.execute(
                "SELECT period FROM goals WHERE parent_goal_id = ?", (goal_id,)
            ).fetchall()
            if any(child["period"] not in GOAL_PERIOD_ORDER for child in children):
                raise RuntimeError("已关联短期目标的周期无效，无法更新目标周期")
            if any(
                GOAL_PERIOD_ORDER[child["period"]] >= GOAL_PERIOD_ORDER[period]
                for child in children
            ):
                raise ValueError("目标周期不能短于或等于已关联的短期目标")
            cursor = connection.execute(
                """
                UPDATE goals
                SET period = ?, title = ?, created_date = ?, start_date = ?,
                    end_date = ?, category = ?, details = ?,
                    estimated_hours = ?, reward_score = ?, progress = ?,
                    is_completed = ?, parent_goal_id = ?
                WHERE id = ?
                """,
                (*values, goal_id),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("目标不存在或已被删除")

    def delete_goal(self, goal_id: str) -> None:
        with self.database.connect() as connection:
            cursor = connection.execute("DELETE FROM goals WHERE id = ?", (goal_id,))
            if cursor.rowcount != 1:
                raise RuntimeError("目标不存在或已被删除")

    def incomplete_task_names_for_today(self) -> list[str]:
        today = local_now().date()
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT name, started_at
                FROM tasks
                WHERE is_completed = 0 AND ended_at IS NOT NULL
                ORDER BY started_at DESC
                """
            ).fetchall()
        names: list[str] = []
        seen: set[str] = set()
        for row in rows:
            if parse_datetime(row["started_at"]).astimezone().date() != today:
                continue
            if row["name"] not in seen:
                names.append(row["name"])
                seen.add(row["name"])
                if len(names) == 50:
                    break
        return names

    def rest_items(self, category: str) -> list[str]:
        if category == "生理起居":
            return list(PHYSIOLOGICAL_REST_ITEMS)
        if category != "消费者":
            raise ValueError("无效的休息类型")
        items = list(DEFAULT_CONSUMER_REST_ITEMS)
        raw = self.get_setting("consumer_rest_items", "[]")
        try:
            custom_items = json.loads(raw)
        except json.JSONDecodeError:
            custom_items = []
        if not isinstance(custom_items, list):
            custom_items = []
        for item in custom_items:
            if isinstance(item, str) and item.strip() and item not in items:
                items.append(item.strip())
        return items

    def register_rest_item(self, category: str, item: str) -> None:
        item = item.strip()
        if category == "生理起居":
            if item not in PHYSIOLOGICAL_REST_ITEMS:
                raise ValueError("无效的生理起居子项")
            return
        if category != "消费者":
            raise ValueError("无效的休息类型")
        if not item or len(item) > 50:
            raise ValueError("消费者休息子项必填，且不能超过 50 个字符")
        items = self.rest_items("消费者")
        if item not in items:
            raw_items = [
                value
                for value in items
                if value not in DEFAULT_CONSUMER_REST_ITEMS
            ]
            raw_items.append(item)
            self.set_setting("consumer_rest_items", json.dumps(raw_items, ensure_ascii=False))

    @staticmethod
    def validate_task(
        name: str,
        description: str,
        plan: str,
        estimated_minutes: int | None,
    ) -> tuple[str, str, str, int | None]:
        name = name.strip()
        description = description.strip()
        plan = plan.strip()
        if not 1 <= len(name) <= 50:
            raise ValueError("任务名必填，且长度不能超过 50 个字符")
        if len(description) > 500:
            raise ValueError("具体描述不能超过 500 个字符")
        if len(plan) > 500:
            raise ValueError("相关计划不能超过 500 个字符")
        if estimated_minutes is not None and not 1 <= estimated_minutes <= 1440:
            raise ValueError("预计时间须为 1 到 1440 分钟")
        return name, description, plan, estimated_minutes

    def start_task(
        self,
        name: str,
        description: str = "",
        plan: str = "",
        estimated_minutes: int | None = None,
        goal_id: str | None = None,
    ) -> None:
        name, description, plan, estimated_minutes = self.validate_task(
            name, description, plan, estimated_minutes
        )
        if goal_id is not None and (not isinstance(goal_id, str) or not goal_id):
            raise ValueError("目标计划无效")
        now = local_now().isoformat(timespec="seconds")
        task_id = uuid.uuid4().hex
        segment_id = uuid.uuid4().hex
        with self.database.connect() as connection:
            state = connection.execute(
                "SELECT status, id FROM state_segments WHERE ended_at IS NULL"
            ).fetchone()
            if state is None or state["status"] not in {
                "SCHEDULE",
                "BIOLOGICAL",
                "CONSUMER",
            }:
                raise RuntimeError("当前状态不能开始执行任务")
            if goal_id is not None:
                goal = connection.execute(
                    "SELECT period, title FROM goals WHERE id = ?",
                    (goal_id,),
                ).fetchone()
                if goal is None:
                    raise ValueError("所选目标计划不存在，请重新选择")
                plan = f"[{goal['period']}] {goal['title']}"
            self._close_active_segment(connection, now)
            connection.execute(
                """
                INSERT INTO tasks(
                    id, name, description, plan, estimated_minutes, started_at,
                    goal_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (task_id, name, description, plan, estimated_minutes, now, goal_id),
            )
            connection.execute(
                """
                INSERT INTO state_segments(id, status, started_at, task_id)
                VALUES (?, 'EXECUTE', ?, ?)
                """,
                (segment_id, now, task_id),
            )
            self._insert_log(
                connection, now, "START_EXECUTE", "EXECUTE", f"开始执行任务：{name}", segment_id
            )

    def transition(
        self,
        target: str,
        completion_notes: str | None = None,
        rest_category: str | None = None,
        rest_item: str | None = None,
    ) -> None:
        target = {
            "REST": "BIOLOGICAL",
            "REST_BIOLOGICAL": "BIOLOGICAL",
            "REST_CONSUMER": "CONSUMER",
        }.get(target, target)
        if target not in STATUSES:
            raise ValueError("无效的目标状态")
        if target in {"BIOLOGICAL", "CONSUMER"}:
            if target == "BIOLOGICAL":
                rest_category = "生理起居"
            elif target == "CONSUMER":
                rest_category = "消费者"
            if rest_category not in REST_CATEGORIES:
                raise ValueError("无效的休息类型")
            if rest_item is None or not rest_item.strip():
                rest_item = (
                    PHYSIOLOGICAL_REST_ITEMS[0]
                    if rest_category == "生理起居"
                    else DEFAULT_CONSUMER_REST_ITEMS[0]
                )
            rest_item = rest_item.strip()
            if rest_category == "生理起居":
                if rest_item not in PHYSIOLOGICAL_REST_ITEMS:
                    raise ValueError("无效的生理起居子项")
            elif len(rest_item) > 50:
                raise ValueError("消费者休息子项不能超过 50 个字符")
            self.register_rest_item(rest_category, rest_item)
        now = local_now().isoformat(timespec="seconds")
        new_segment_id = uuid.uuid4().hex
        with self.database.connect() as connection:
            current = connection.execute(
                """
                SELECT s.*, t.id AS active_task_id, t.name AS task_name,
                       t.completion_notes, t.is_completed, t.goal_id
                FROM state_segments s
                LEFT JOIN tasks t ON t.id = s.task_id
                WHERE s.ended_at IS NULL
                """
            ).fetchone()
            if current is None:
                raise RuntimeError("数据库中没有活动状态区间")
            old_status = current["status"]
            if old_status == "REST":
                old_status = "BIOLOGICAL"
            if old_status == target:
                can_change_rest_item = (
                    target in {"BIOLOGICAL", "CONSUMER"}
                    and current["rest_category"] == rest_category
                    and current["rest_item"] != rest_item
                )
                if not can_change_rest_item:
                    raise ValueError(
                        "当前已经处于该休息子状态"
                        if target in {"BIOLOGICAL", "CONSUMER"}
                        else "当前已经处于该状态"
                    )
            if old_status == "EXECUTE":
                if target not in {"SCHEDULE", "BIOLOGICAL", "CONSUMER"}:
                    raise ValueError("执行状态只能切换到调度、生理起居或消费者")
            elif old_status == "SCHEDULE" and target not in {
                "EXECUTE",
                "BIOLOGICAL",
                "CONSUMER",
            }:
                raise ValueError("调度状态只能切换到执行、生理起居或消费者")
            elif old_status in {"BIOLOGICAL", "CONSUMER"} and target not in {
                "SCHEDULE",
                "BIOLOGICAL",
                "CONSUMER",
            }:
                raise ValueError("休息状态不能切换到执行，只能切换到调度或其他休息子状态")
            if old_status in {"BIOLOGICAL", "CONSUMER"} and target in {
                "BIOLOGICAL",
                "CONSUMER",
            }:
                current_category = current["rest_category"]
                if target == "BIOLOGICAL":
                    normalized_category = "生理起居"
                elif target == "CONSUMER":
                    normalized_category = "消费者"
                else:
                    normalized_category = rest_category
                if current_category == normalized_category and current["rest_item"] == rest_item:
                    raise ValueError("当前已经处于该休息子状态")

            duration = self._close_active_segment(connection, now)
            if old_status == "EXECUTE":
                notes = (
                    current["completion_notes"]
                    if completion_notes is None
                    else completion_notes
                )
                if len(notes) > 1000:
                    raise ValueError("完成情况不能超过 1000 个字符")
                connection.execute(
                    """
                    UPDATE tasks
                    SET ended_at = ?, actual_seconds = ?, saved = ?, completion_notes = ?
                    WHERE id = ?
                    """,
                    (
                        now,
                        duration,
                        1,
                        notes,
                        current["active_task_id"],
                    ),
                )
                if current["goal_id"] is not None:
                    self._apply_goal_hours_delta(
                        connection, current["goal_id"], duration / 3600
                    )
                completion = notes.strip() or "未填写"
                total_minutes = duration // 60
                hours, minutes = divmod(total_minutes, 60)
                self._insert_log(
                    connection,
                    now,
                    "END_EXECUTE",
                    "EXECUTE",
                    f"结束任务：{current['task_name']} (执行时间：{hours:02d}:{minutes:02d})\n"
                    f"完成情况：{completion}\n"
                    f"任务已完成：{'是' if current['is_completed'] else '否'}",
                )

            if target in {"BIOLOGICAL", "CONSUMER"}:
                segment_category = rest_category
                segment_item = rest_item
                segment_status = target
                log_type = START_LOG_TYPES[target]
            else:
                segment_category = None
                segment_item = None
                segment_status = target
                log_type = START_LOG_TYPES[target]

            connection.execute(
                """
                INSERT INTO state_segments(
                    id, status, started_at, rest_category, rest_item
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (new_segment_id, segment_status, now, segment_category, segment_item),
            )
            self._insert_log(
                connection,
                now,
                log_type,
                segment_status,
                (
                    f"开始{segment_category}：{segment_item}"
                    if segment_category is not None
                    else f"开始{STATUS_LABELS[target]}"
                ),
                new_segment_id,
            )

    def update_completion_notes(self, task_id: str, completion_notes: str) -> None:
        if len(completion_notes) > 1000:
            raise ValueError("完成情况不能超过 1000 个字符")
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tasks SET completion_notes = ?
                WHERE id = ? AND ended_at IS NULL
                  AND EXISTS (
                    SELECT 1 FROM state_segments
                    WHERE state_segments.task_id = tasks.id
                      AND state_segments.status = 'EXECUTE'
                      AND state_segments.ended_at IS NULL
                  )
                """,
                (completion_notes, task_id),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("当前任务已结束，无法更新完成情况")

    def update_task_completed(self, task_id: str, is_completed: bool) -> None:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tasks SET is_completed = ?
                WHERE id = ? AND ended_at IS NULL
                  AND EXISTS (
                    SELECT 1 FROM state_segments
                    WHERE state_segments.task_id = tasks.id
                      AND state_segments.status = 'EXECUTE'
                      AND state_segments.ended_at IS NULL
                  )
                """,
                (int(is_completed), task_id),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("当前任务已结束，无法更新完成状态")

    def _close_active_segment(self, connection: sqlite3.Connection, ended_at: str) -> int:
        segment = connection.execute(
            "SELECT id, started_at FROM state_segments WHERE ended_at IS NULL"
        ).fetchone()
        if segment is None:
            raise RuntimeError("数据库中没有活动状态区间")
        duration = elapsed_seconds(segment["started_at"], ended_at)
        connection.execute(
            "UPDATE state_segments SET ended_at = ? WHERE id = ?",
            (ended_at, segment["id"]),
        )
        connection.execute(
            """
            UPDATE logs SET execution_duration_seconds = ?
            WHERE state_segment_id = ?
            """,
            (duration, segment["id"]),
        )
        return duration

    def set_setting(self, key: str, value: str) -> None:
        self.set_settings({key: value})

    def set_settings(self, settings: dict[str, str]) -> None:
        with self.database.connect() as connection:
            connection.executemany(
                "INSERT INTO settings(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                settings.items(),
            )

    def get_setting(self, key: str, default: str = "") -> str:
        with self.database.connect() as connection:
            row = connection.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    @staticmethod
    def _local_midnight_timestamp(
        day: date, zone: tzinfo | None = None
    ) -> float:
        if zone is None:
            return time.mktime((day.year, day.month, day.day, 0, 0, 0, 0, 0, -1))
        return datetime(day.year, day.month, day.day, tzinfo=zone).timestamp()

    def statistics(
        self,
        start_date: date,
        end_date: date,
        tz_offset_minutes: int | None = None,
    ) -> dict[str, Any]:
        if end_date < start_date:
            raise ValueError("结束日期不能早于开始日期")
        if tz_offset_minutes is not None and (
            isinstance(tz_offset_minutes, bool)
            or not isinstance(tz_offset_minutes, int)
            or not -1440 <= tz_offset_minutes <= 1440
        ):
            raise ValueError("时区偏移无效")
        zone = (
            timezone(timedelta(minutes=tz_offset_minutes))
            if tz_offset_minutes is not None
            else None
        )
        start_boundary = self._local_midnight_timestamp(start_date, zone)
        end_boundary = self._local_midnight_timestamp(end_date + timedelta(days=1), zone)
        now = time.time()
        totals = {status: 0 for status in STATUSES}
        daily: dict[str, dict[str, int]] = {}
        day = start_date
        while day <= end_date:
            daily[day.isoformat()] = {status: 0 for status in STATUSES}
            day += timedelta(days=1)
        with self.database.connect() as connection:
            segments = connection.execute(
                "SELECT id, status, started_at, ended_at FROM state_segments"
            ).fetchall()
            for segment in segments:
                segment_start = parse_datetime(segment["started_at"]).timestamp()
                segment_end = (
                    parse_datetime(segment["ended_at"]).timestamp()
                    if segment["ended_at"]
                    else now
                )
                clipped_start = max(segment_start, start_boundary)
                clipped_end = min(segment_end, end_boundary)
                if clipped_end <= clipped_start:
                    continue
                totals[segment["status"]] += int(clipped_end - clipped_start)
                day = datetime.fromtimestamp(clipped_start, tz=zone).date()
                while day <= end_date:
                    day_start = self._local_midnight_timestamp(day, zone)
                    day_end = self._local_midnight_timestamp(
                        day + timedelta(days=1), zone
                    )
                    overlap = max(
                        0,
                        int(min(clipped_end, day_end) - max(clipped_start, day_start)),
                    )
                    if overlap:
                        daily.setdefault(
                            day.isoformat(), {status: 0 for status in STATUSES}
                        )[segment["status"]] += overlap
                    if day_end >= clipped_end:
                        break
                    day += timedelta(days=1)

            task_rows = connection.execute(
                """
                SELECT name, started_at, ended_at, actual_seconds
                FROM tasks
                WHERE saved = 1 AND ended_at IS NOT NULL
                ORDER BY ended_at DESC
                """
            ).fetchall()
            task_summary: dict[str, int] = {}
            task_count = 0
            saved_task_seconds = 0
            for row in task_rows:
                task_start = parse_datetime(row["started_at"]).timestamp()
                task_end = parse_datetime(row["ended_at"]).timestamp()
                if task_end < start_boundary or task_start >= end_boundary:
                    continue
                clipped_task_start = max(task_start, start_boundary)
                clipped_task_end = min(task_end, end_boundary)
                clipped_duration = max(0, int(clipped_task_end - clipped_task_start))
                task_count += 1
                saved_task_seconds += clipped_duration
                task_summary[row["name"]] = task_summary.get(row["name"], 0) + clipped_duration

            active = connection.execute(
                """
                SELECT started_at FROM state_segments WHERE ended_at IS NULL
                """
            ).fetchone()
            has_live_data = False
            if active:
                active_start = parse_datetime(active["started_at"]).timestamp()
                has_live_data = min(now, end_boundary) > max(active_start, start_boundary)
        return {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "totals_seconds": totals,
            "daily": [{"date": key, **value} for key, value in sorted(daily.items())],
            "saved_task_count": task_count,
            "saved_task_seconds": saved_task_seconds,
            "tasks": [
                {"name": name, "actual_seconds": seconds}
                for name, seconds in sorted(task_summary.items())
            ],
            "has_live_estimate": has_live_data,
        }

    @staticmethod
    def _parse_iso_week(value: str) -> tuple[int, int]:
        if not isinstance(value, str):
            raise ValueError("周次格式应为 2026-W50")
        match = re.fullmatch(r"(\d{4})-W(\d{1,2})", value.strip())
        if match is None:
            raise ValueError("周次格式应为 2026-W50")
        year = int(match.group(1))
        week = int(match.group(2))
        try:
            date.fromisocalendar(year, week, 1)
        except ValueError as error:
            raise ValueError("周次无效") from error
        return year, week

    def weekly_statistics(
        self,
        start_week: str,
        end_week: str,
    ) -> dict[str, Any]:
        start_year, start_number = self._parse_iso_week(start_week)
        end_year, end_number = self._parse_iso_week(end_week)
        start_monday = date.fromisocalendar(start_year, start_number, 1)
        end_monday = date.fromisocalendar(end_year, end_number, 1)
        if end_monday < start_monday:
            raise ValueError("结束周不能早于开始周")
        week_count = (end_monday - start_monday).days // 7 + 1
        if week_count > 104:
            raise ValueError("周查询范围不能超过 104 周")
        weekly_goals = [
            goal
            for goal in self.goals(include_archived=True)
            if goal["period"] == "周"
        ]
        weeks: list[dict[str, Any]] = []
        for offset in range(week_count):
            monday = start_monday + timedelta(weeks=offset)
            sunday = monday + timedelta(days=6)
            iso = monday.isocalendar()
            week_goals = [
                goal
                for goal in weekly_goals
                if goal["start_date"] <= sunday.isoformat()
                and goal["end_date"] >= monday.isoformat()
            ]
            week_goals.sort(
                key=lambda goal: (
                    goal["is_completed"],
                    goal["start_date"],
                    goal["title"],
                )
            )
            weeks.append(
                {
                    "label": f"{iso[0]}-W{iso[1]:02d}",
                    "year": iso[0],
                    "week": iso[1],
                    "start_date": monday.isoformat(),
                    "end_date": sunday.isoformat(),
                    "score": sum(float(goal["earned_score"]) for goal in week_goals),
                    "goal_count": len(week_goals),
                    "completed_count": sum(
                        1 for goal in week_goals if goal["is_completed"]
                    ),
                    "goals": [
                        {
                            "id": goal["id"],
                            "title": goal["title"],
                            "category": goal["category"],
                            "progress": goal["progress"],
                            "is_completed": bool(goal["is_completed"]),
                            "accumulated_hours": float(goal["accumulated_hours"]),
                            "reward_score": goal["reward_score"],
                            "earned_score": float(goal["earned_score"]),
                            "start_date": goal["start_date"],
                            "end_date": goal["end_date"],
                        }
                        for goal in week_goals
                    ],
                }
            )

        def summary(week: dict[str, Any]) -> dict[str, Any]:
            return {
                key: week[key]
                for key in (
                    "label",
                    "year",
                    "week",
                    "start_date",
                    "end_date",
                    "score",
                    "goal_count",
                    "completed_count",
                )
            }

        return {
            "start_week": summary(weeks[0]),
            "end_week": summary(weeks[-1]),
            "weeks": weeks,
        }

    def weekly_export_rows(
        self,
        start_week: str,
        end_week: str,
    ) -> list[list[Any]]:
        statistics = self.weekly_statistics(start_week, end_week)
        rows: list[list[Any]] = [
            [
                "周次",
                "开始日期",
                "结束日期",
                "目标题目",
                "类别",
                "进度（%）",
                "完成情况",
                "累计工时（小时）",
                "获得分数（分）",
            ]
        ]
        for week in statistics["weeks"]:
            if not week["goals"]:
                rows.append(
                    [
                        week["label"],
                        week["start_date"],
                        week["end_date"],
                        "（无周目标）",
                        "",
                        "",
                        "",
                        "",
                        "",
                    ]
                )
                continue
            for goal in week["goals"]:
                rows.append(
                    [
                        week["label"],
                        week["start_date"],
                        week["end_date"],
                        goal["title"],
                        goal["category"],
                        goal["progress"],
                        "已完成" if goal["is_completed"] else "未完成",
                        round(goal["accumulated_hours"], 2),
                        round(goal["earned_score"], 2),
                    ]
                )
        return rows

    # -- 健康管理 ---------------------------------------------------------
    @staticmethod
    def _parse_health_unit(unit: str) -> tuple[str, float]:
        text = (unit or "").strip()
        if not text:
            raise ValueError("单位不能为空")
        if len(text) > 50:
            raise ValueError("单位不能超过 50 个字符")
        match = _HEALTH_UNIT_PATTERN.match(text)
        factor = float(match.group(1)) if match else 1.0
        if factor <= 0:
            raise ValueError("单位里的数字必须大于 0")
        return text, factor

    @staticmethod
    def _health_unit_label(unit: str) -> str:
        text = (unit or "").strip()
        match = _HEALTH_UNIT_PATTERN.match(text)
        if match is None:
            return text
        label = text[match.end():].strip()
        return label or text

    @staticmethod
    def _health_item_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "kind": row["kind"],
            "unit": row["unit"],
            "unit_label": DiaryService._health_unit_label(row["unit"]),
            "unit_factor": row["unit_factor"],
            "unit_points": row["unit_points"],
            "note": row["note"],
            "archived": bool(row["archived"]),
            "sort_order": row["sort_order"],
            "created_at": row["created_at"],
        }

    @staticmethod
    def _health_record_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "item_id": row["item_id"],
            "item_name": row["item_name"],
            "occurred_at": row["occurred_at"],
            "quantity": row["quantity"],
            "unit": row["unit"],
            "unit_label": DiaryService._health_unit_label(row["unit"]),
            "unit_factor": row["unit_factor"],
            "kind": row["kind"],
            "unit_points": row["unit_points"],
            "points": row["points"],
            "note": row["note"],
            "created_at": row["created_at"],
        }

    @staticmethod
    def _validate_health_item_name(name: str) -> str:
        if not isinstance(name, str):
            raise ValueError("项目名称格式无效")
        name = name.strip()
        if not 1 <= len(name) <= 50:
            raise ValueError("项目名称必填，且不能超过 50 个字符")
        return name

    @staticmethod
    def _validate_health_note(note: str) -> str:
        if not isinstance(note, str):
            raise ValueError("备注格式无效")
        note = note.strip()
        if len(note) > 200:
            raise ValueError("备注不能超过 200 个字符")
        return note

    @staticmethod
    def _validate_health_unit_label(unit: str) -> str:
        text = (unit or "").strip()
        if not text:
            raise ValueError("单位不能为空")
        label = DiaryService._health_unit_label(text)
        if not label:
            raise ValueError("单位不能为空")
        if len(label) > 50:
            raise ValueError("单位不能超过 50 个字符")
        return label

    @staticmethod
    def _validate_health_unit_amount(value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("单位量格式无效")
        value = float(value)
        if not 0 < value <= 1_000_000:
            raise ValueError("单位量须大于 0 且不超过 1000000")
        return value

    @staticmethod
    def _validate_health_unit_points(value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("每单位分值格式无效")
        value = float(value)
        if not 0 <= value <= 1_000_000:
            raise ValueError("每单位分值须为 0 到 1000000")
        return value

    @staticmethod
    def _validate_health_quantity(value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("数量格式无效")
        value = float(value)
        if not 0 < value <= 1_000_000:
            raise ValueError("数量须大于 0 且不超过 1000000")
        return value

    @staticmethod
    def _validate_health_occurred_at(value: Any) -> str:
        if value is None:
            moment = local_now()
        elif isinstance(value, datetime):
            moment = value
        elif isinstance(value, str):
            try:
                moment = parse_datetime(value)
            except ValueError as error:
                raise ValueError("记录时间格式无效") from error
        else:
            raise ValueError("记录时间格式无效")
        if moment.tzinfo is None:
            moment = moment.astimezone()
        if moment.timestamp() > time.time() + 5:
            raise ValueError("记录时间不能晚于当前时间")
        return moment.isoformat(timespec="seconds")

    @staticmethod
    def _aggregate_health_items(
        records: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        summary: dict[str, dict[str, Any]] = {}
        for record in records:
            entry = summary.setdefault(
                record["item_id"],
                {
                    "item_id": record["item_id"],
                    "name": record["item_name"],
                    "kind": record["kind"],
                    "unit": record["unit"],
                    "unit_label": record["unit_label"],
                    "unit_factor": record["unit_factor"],
                    "quantity": 0.0,
                    "points": 0.0,
                    "count": 0,
                },
            )
            entry["quantity"] += float(record["quantity"])
            entry["points"] += float(record["points"])
            entry["count"] += 1
        result = []
        for entry in summary.values():
            entry["quantity"] = round(entry["quantity"], 2)
            entry["points"] = round(entry["points"], 2)
            result.append(entry)
        result.sort(key=lambda item: (-item["points"], item["name"]))
        return result

    def health_items(self, include_archived: bool = False) -> list[dict[str, Any]]:
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM health_items
                ORDER BY archived, sort_order, name COLLATE NOCASE
                """
            ).fetchall()
        return [
            self._health_item_dict(row)
            for row in rows
            if include_archived or not row["archived"]
        ]

    def create_health_item(
        self,
        name: str,
        kind: str,
        unit: str,
        unit_amount: float,
        unit_points: float,
        note: str = "",
        sort_order: int = 0,
    ) -> str:
        name = self._validate_health_item_name(name)
        if kind not in HEALTH_KINDS:
            raise ValueError("项目类型必须为加分或减分")
        unit_label = self._validate_health_unit_label(unit)
        unit_factor = self._validate_health_unit_amount(unit_amount)
        unit_points = self._validate_health_unit_points(unit_points)
        note = self._validate_health_note(note)
        if isinstance(sort_order, bool) or not isinstance(sort_order, int) or sort_order < 0:
            raise ValueError("排序格式无效")
        item_id = uuid.uuid4().hex
        try:
            with self.database.connect() as connection:
                connection.execute(
                    """
                    INSERT INTO health_items(
                        id, name, kind, unit, unit_factor, unit_points,
                        note, archived, sort_order, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        item_id,
                        name,
                        kind,
                        unit_label,
                        unit_factor,
                        unit_points,
                        note,
                        sort_order,
                        local_now().isoformat(timespec="seconds"),
                    ),
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("项目名称已存在") from error
        return item_id

    def update_health_item(
        self,
        item_id: str,
        name: str | None = None,
        kind: str | None = None,
        unit: str | None = None,
        unit_amount: float | None = None,
        unit_points: float | None = None,
        note: str | None = None,
        sort_order: int | None = None,
        archived: bool | None = None,
    ) -> None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM health_items WHERE id = ?", (item_id,)
            ).fetchone()
            if row is None:
                raise ValueError("项目不存在")
            record_count = connection.execute(
                "SELECT COUNT(*) AS count FROM health_records WHERE item_id = ?",
                (item_id,),
            ).fetchone()["count"]
            final_kind = row["kind"] if kind is None else kind
            if final_kind not in HEALTH_KINDS:
                raise ValueError("项目类型必须为加分或减分")
            old_label = self._health_unit_label(row["unit"])
            final_unit = (
                old_label
                if unit is None
                else self._validate_health_unit_label(unit)
            )
            final_factor = (
                row["unit_factor"]
                if unit_amount is None
                else self._validate_health_unit_amount(unit_amount)
            )
            if record_count and (
                final_kind != row["kind"]
                or final_unit != old_label
                or final_factor != row["unit_factor"]
            ):
                raise ValueError("该项目已有记录，不能修改单位、单位量或加减类型")
            final_name = (
                row["name"]
                if name is None
                else self._validate_health_item_name(name)
            )
            final_points = (
                row["unit_points"]
                if unit_points is None
                else self._validate_health_unit_points(unit_points)
            )
            final_note = (
                row["note"] if note is None else self._validate_health_note(note)
            )
            final_sort = row["sort_order"]
            if sort_order is not None:
                if (
                    isinstance(sort_order, bool)
                    or not isinstance(sort_order, int)
                    or sort_order < 0
                ):
                    raise ValueError("排序格式无效")
                final_sort = sort_order
            final_archived = (
                row["archived"] if archived is None else int(bool(archived))
            )
            try:
                connection.execute(
                    """
                    UPDATE health_items
                    SET name = ?, kind = ?, unit = ?, unit_factor = ?,
                        unit_points = ?, note = ?, sort_order = ?, archived = ?
                    WHERE id = ?
                    """,
                    (
                        final_name,
                        final_kind,
                        final_unit,
                        final_factor,
                        final_points,
                        final_note,
                        final_sort,
                        final_archived,
                        item_id,
                    ),
                )
            except sqlite3.IntegrityError as error:
                raise ValueError("项目名称已存在") from error

    def archive_health_item(self, item_id: str, archived: bool = True) -> None:
        self.update_health_item(item_id, archived=archived)

    def delete_health_item(self, item_id: str) -> None:
        with self.database.connect() as connection:
            count = connection.execute(
                "SELECT COUNT(*) AS count FROM health_records WHERE item_id = ?",
                (item_id,),
            ).fetchone()["count"]
            if count:
                raise ValueError("项目已有记录，只能归档")
            cursor = connection.execute(
                "DELETE FROM health_items WHERE id = ?", (item_id,)
            )
            if cursor.rowcount != 1:
                raise ValueError("项目不存在")

    def health_records(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        tz_offset_minutes: int | None = None,
        item_id: str | None = None,
    ) -> list[dict[str, Any]]:
        if (start_date is None) != (end_date is None):
            raise ValueError("查询日期不完整")
        if start_date is not None and end_date is not None:
            if not isinstance(start_date, date) or not isinstance(end_date, date):
                raise ValueError("查询日期无效")
            if isinstance(start_date, datetime) or isinstance(end_date, datetime):
                raise ValueError("查询日期无效")
            if end_date < start_date:
                raise ValueError("结束日期不能早于开始日期")
        zone = self._timeline_zone(tz_offset_minutes)
        start_ts: float | None = None
        end_ts: float | None = None
        if start_date is not None and end_date is not None:
            start_ts = self._local_midnight_timestamp(start_date, zone)
            end_ts = self._local_midnight_timestamp(
                end_date + timedelta(days=1), zone
            )
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM health_records ORDER BY occurred_at, id"
            ).fetchall()
        records: list[dict[str, Any]] = []
        for row in rows:
            if item_id is not None and row["item_id"] != item_id:
                continue
            occurred_ts = parse_datetime(row["occurred_at"]).timestamp()
            if start_ts is not None and end_ts is not None:
                if not start_ts <= occurred_ts < end_ts:
                    continue
            record = self._health_record_dict(row)
            moment = (
                datetime.fromtimestamp(occurred_ts, tz=zone)
                if zone is not None
                else datetime.fromtimestamp(occurred_ts).astimezone()
            )
            record["day"] = moment.date().isoformat()
            records.append(record)
        return records

    def add_health_record(
        self,
        item_id: str,
        quantity: float,
        occurred_at: Any = None,
        note: str = "",
    ) -> str:
        quantity = self._validate_health_quantity(quantity)
        note = self._validate_health_note(note)
        with self.database.connect() as connection:
            item = connection.execute(
                "SELECT * FROM health_items WHERE id = ?", (item_id,)
            ).fetchone()
            if item is None:
                raise ValueError("项目不存在")
            if item["archived"]:
                raise ValueError("项目已归档，不能新增记录")
            stored_at = self._validate_health_occurred_at(occurred_at)
            sign = 1 if item["kind"] == "reward" else -1
            points = round(
                quantity / item["unit_factor"] * item["unit_points"] * sign,
                2,
            )
            record_id = uuid.uuid4().hex
            connection.execute(
                """
                INSERT INTO health_records(
                    id, item_id, item_name, occurred_at, quantity, unit,
                    unit_factor, kind, unit_points, points, note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    item_id,
                    item["name"],
                    stored_at,
                    quantity,
                    item["unit"],
                    item["unit_factor"],
                    item["kind"],
                    item["unit_points"],
                    points,
                    note,
                    local_now().isoformat(timespec="seconds"),
                ),
            )
        return record_id

    def update_health_record(
        self,
        record_id: str,
        quantity: float | None = None,
        occurred_at: Any = None,
        note: str | None = None,
    ) -> None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM health_records WHERE id = ?", (record_id,)
            ).fetchone()
            if row is None:
                raise ValueError("记录不存在")
            final_quantity = (
                row["quantity"]
                if quantity is None
                else self._validate_health_quantity(quantity)
            )
            final_occurred = (
                row["occurred_at"]
                if occurred_at is None
                else self._validate_health_occurred_at(occurred_at)
            )
            final_note = (
                row["note"] if note is None else self._validate_health_note(note)
            )
            sign = 1 if row["kind"] == "reward" else -1
            points = round(
                final_quantity / row["unit_factor"] * row["unit_points"] * sign,
                2,
            )
            connection.execute(
                """
                UPDATE health_records
                SET occurred_at = ?, quantity = ?, points = ?, note = ?
                WHERE id = ?
                """,
                (final_occurred, final_quantity, points, final_note, record_id),
            )

    def delete_health_record(self, record_id: str) -> None:
        with self.database.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM health_records WHERE id = ?", (record_id,)
            )
            if cursor.rowcount != 1:
                raise ValueError("记录不存在")

    def health_daily(
        self,
        day: date,
        tz_offset_minutes: int | None = None,
    ) -> dict[str, Any]:
        if not isinstance(day, date) or isinstance(day, datetime):
            raise ValueError("统计日期无效")
        records = self.health_records(day, day, tz_offset_minutes)
        reward = sum(
            float(record["points"])
            for record in records
            if record["kind"] == "reward"
        )
        penalty = sum(
            float(record["points"])
            for record in records
            if record["kind"] == "penalty"
        )
        return {
            "date": day.isoformat(),
            "score": round(reward + penalty, 2),
            "reward_points": round(reward, 2),
            "penalty_points": round(penalty, 2),
            "record_count": len(records),
            "records": records,
            "items": self._aggregate_health_items(records),
        }

    def health_weekly(
        self,
        start_week: str,
        end_week: str,
        tz_offset_minutes: int | None = None,
    ) -> dict[str, Any]:
        start_year, start_number = self._parse_iso_week(start_week)
        end_year, end_number = self._parse_iso_week(end_week)
        start_monday = date.fromisocalendar(start_year, start_number, 1)
        end_monday = date.fromisocalendar(end_year, end_number, 1)
        if end_monday < start_monday:
            raise ValueError("结束周不能早于开始周")
        week_count = (end_monday - start_monday).days // 7 + 1
        if week_count > 104:
            raise ValueError("周查询范围不能超过 104 周")
        records = self.health_records(
            start_monday, end_monday + timedelta(days=6), tz_offset_minutes
        )
        weeks: list[dict[str, Any]] = []
        for offset in range(week_count):
            monday = start_monday + timedelta(weeks=offset)
            sunday = monday + timedelta(days=6)
            week_records = [
                record
                for record in records
                if monday.isoformat() <= record["day"] <= sunday.isoformat()
            ]
            days = []
            for day_offset in range(7):
                day = monday + timedelta(days=day_offset)
                day_records = [
                    record for record in week_records if record["day"] == day.isoformat()
                ]
                day_reward = sum(
                    float(record["points"])
                    for record in day_records
                    if record["kind"] == "reward"
                )
                day_penalty = sum(
                    float(record["points"])
                    for record in day_records
                    if record["kind"] == "penalty"
                )
                days.append(
                    {
                        "date": day.isoformat(),
                        "score": round(day_reward + day_penalty, 2),
                        "reward_points": round(day_reward, 2),
                        "penalty_points": round(day_penalty, 2),
                        "record_count": len(day_records),
                    }
                )
            reward = sum(
                float(record["points"])
                for record in week_records
                if record["kind"] == "reward"
            )
            penalty = sum(
                float(record["points"])
                for record in week_records
                if record["kind"] == "penalty"
            )
            iso = monday.isocalendar()
            weeks.append(
                {
                    "label": f"{iso[0]}-W{iso[1]:02d}",
                    "year": iso[0],
                    "week": iso[1],
                    "start_date": monday.isoformat(),
                    "end_date": sunday.isoformat(),
                    "score": round(reward + penalty, 2),
                    "reward_points": round(reward, 2),
                    "penalty_points": round(penalty, 2),
                    "record_count": len(week_records),
                    "days": days,
                    "items": self._aggregate_health_items(week_records),
                }
            )

        def summary(week: dict[str, Any]) -> dict[str, Any]:
            return {
                key: week[key]
                for key in (
                    "label",
                    "year",
                    "week",
                    "start_date",
                    "end_date",
                    "score",
                    "reward_points",
                    "penalty_points",
                    "record_count",
                )
            }

        return {
            "start_week": summary(weeks[0]),
            "end_week": summary(weeks[-1]),
            "weeks": weeks,
        }

    def health_report_sheets(
        self,
        start_date: date,
        end_date: date,
        tz_offset_minutes: int | None = None,
    ) -> list[tuple[str, list[list[Any]]]]:
        if not isinstance(start_date, date) or not isinstance(end_date, date):
            raise ValueError("报告日期无效")
        if end_date < start_date:
            raise ValueError("结束日期不能早于开始日期")
        if (end_date - start_date).days > 366:
            raise ValueError("健康报告范围不能超过 366 天")
        records = self.health_records(start_date, end_date, tz_offset_minutes)
        items = self.health_items(include_archived=True)
        day_rows: dict[str, dict[str, Any]] = {}
        current = start_date
        while current <= end_date:
            day_rows[current.isoformat()] = {
                "reward": 0.0,
                "penalty": 0.0,
                "count": 0,
            }
            current += timedelta(days=1)
        for record in records:
            entry = day_rows.get(record["day"])
            if entry is None:
                continue
            key = "reward" if record["kind"] == "reward" else "penalty"
            entry[key] += float(record["points"])
            entry["count"] += 1
        daily_sheet: list[list[Any]] = [
            ["日期", "加分", "减分", "净分", "记录数"]
        ]
        for day_text in sorted(day_rows):
            entry = day_rows[day_text]
            reward = round(entry["reward"], 2)
            penalty = round(entry["penalty"], 2)
            daily_sheet.append(
                [
                    day_text,
                    reward,
                    penalty,
                    round(reward + penalty, 2),
                    entry["count"],
                ]
            )

        week_rows: dict[date, dict[str, Any]] = {}
        cursor = start_date - timedelta(days=start_date.weekday())
        last_monday = end_date - timedelta(days=end_date.weekday())
        while cursor <= last_monday:
            week_rows[cursor] = {"reward": 0.0, "penalty": 0.0, "count": 0}
            cursor += timedelta(days=7)
        for record in records:
            record_day = date.fromisoformat(record["day"])
            monday = record_day - timedelta(days=record_day.weekday())
            entry = week_rows.get(monday)
            if entry is None:
                continue
            entry[
                "reward" if record["kind"] == "reward" else "penalty"
            ] += float(record["points"])
            entry["count"] += 1
        weekly_sheet: list[list[Any]] = [
            ["周次", "开始日期", "结束日期", "加分", "减分", "净分", "记录数"]
        ]
        for monday in sorted(week_rows):
            sunday = monday + timedelta(days=6)
            iso = monday.isocalendar()
            entry = week_rows[monday]
            reward = round(entry["reward"], 2)
            penalty = round(entry["penalty"], 2)
            weekly_sheet.append(
                [
                    f"{iso[0]}-W{iso[1]:02d}",
                    monday.isoformat(),
                    sunday.isoformat(),
                    reward,
                    penalty,
                    round(reward + penalty, 2),
                    entry["count"],
                ]
            )

        item_sheet: list[list[Any]] = [
            ["名称", "类型", "单位", "单位量", "每单位分值", "状态", "备注"]
        ]
        for item in items:
            item_sheet.append(
                [
                    item["name"],
                    "加分" if item["kind"] == "reward" else "减分",
                    item["unit_label"],
                    item["unit_factor"],
                    item["unit_points"],
                    "已归档" if item["archived"] else "启用",
                    item["note"],
                ]
            )

        record_sheet: list[list[Any]] = [
            [
                "时间",
                "项目",
                "类型",
                "数量",
                "单位",
                "单位量",
                "每单位分值",
                "得分",
                "备注",
            ]
        ]
        for record in records:
            record_sheet.append(
                [
                    record["occurred_at"],
                    record["item_name"],
                    "加分" if record["kind"] == "reward" else "减分",
                    record["quantity"],
                    record["unit_label"],
                    record["unit_factor"],
                    record["unit_points"],
                    record["points"],
                    record["note"],
                ]
            )

        reward_total = round(
            sum(
                float(record["points"])
                for record in records
                if record["kind"] == "reward"
            ),
            2,
        )
        penalty_total = round(
            sum(
                float(record["points"])
                for record in records
                if record["kind"] == "penalty"
            ),
            2,
        )
        overview: list[list[Any]] = [
            ["健康报告", ""],
            ["报告开始", start_date.isoformat()],
            ["报告结束", end_date.isoformat()],
            ["记录数", len(records)],
            ["加分合计", reward_total],
            ["减分合计", penalty_total],
            ["净分", round(reward_total + penalty_total, 2)],
            ["项目数", len(items)],
        ]
        return [
            ("概览", overview),
            ("每日分数", daily_sheet),
            ("每周分数", weekly_sheet),
            ("项目", item_sheet),
            ("记录明细", record_sheet),
        ]

    @staticmethod
    def _timeline_zone(tz_offset_minutes: int | None) -> tzinfo | None:
        if tz_offset_minutes is None:
            return None
        if (
            isinstance(tz_offset_minutes, bool)
            or not isinstance(tz_offset_minutes, int)
            or not -1440 <= tz_offset_minutes <= 1440
        ):
            raise ValueError("时区偏移无效")
        return timezone(timedelta(minutes=tz_offset_minutes))

    @staticmethod
    def _format_timestamp(timestamp: float, zone: tzinfo | None = None) -> str:
        if zone is None:
            moment = datetime.fromtimestamp(timestamp).astimezone()
        else:
            moment = datetime.fromtimestamp(timestamp, tz=zone)
        return moment.isoformat(timespec="seconds")

    @staticmethod
    def _timeline_labels(row: sqlite3.Row) -> tuple[str, str]:
        status = row["status"]
        if status == "EXECUTE":
            name = (row["task_name"] or "").strip()
            return (name or "执行", "执行")
        if status == "BIOLOGICAL":
            category = (row["rest_category"] or "生理起居").strip() or "生理起居"
            item = (row["rest_item"] or "").strip()
            return (item or category, category)
        if status == "CONSUMER":
            item = (row["rest_item"] or "").strip()
            return (item or "消费者", "消费者")
        return ("调度", "调度")

    def timeline(
        self,
        day: date,
        tz_offset_minutes: int | None = None,
    ) -> dict[str, Any]:
        if not isinstance(day, date) or isinstance(day, datetime):
            raise ValueError("流水账日期无效")
        zone = self._timeline_zone(tz_offset_minutes)
        day_start = self._local_midnight_timestamp(day, zone)
        day_end = self._local_midnight_timestamp(day + timedelta(days=1), zone)
        now = time.time()
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT s.id, s.status, s.started_at, s.ended_at, s.task_id,
                       s.rest_category, s.rest_item,
                       t.name AS task_name
                FROM state_segments AS s
                LEFT JOIN tasks AS t ON t.id = s.task_id
                ORDER BY s.started_at, s.id
                """
            ).fetchall()
        visible_rows: list[sqlite3.Row] = []
        segments: list[dict[str, Any]] = []
        totals = {status: 0 for status in STATUSES}
        for row in rows:
            start_ts = parse_datetime(row["started_at"]).timestamp()
            end_ts = (
                parse_datetime(row["ended_at"]).timestamp()
                if row["ended_at"] is not None
                else now
            )
            if end_ts <= start_ts or start_ts >= day_end or end_ts <= day_start:
                continue
            clipped_start = max(start_ts, day_start)
            clipped_end = min(end_ts, day_end)
            if clipped_end <= clipped_start:
                continue
            visible_rows.append(row)
            seconds = int(clipped_end - clipped_start)
            totals[row["status"]] += seconds
            title, detail = self._timeline_labels(row)
            segments.append(
                {
                    "id": row["id"],
                    "status": row["status"],
                    "title": title,
                    "detail": detail,
                    "task_id": row["task_id"],
                    "start": self._format_timestamp(start_ts, zone),
                    "end": (
                        self._format_timestamp(end_ts, zone)
                        if row["ended_at"] is not None
                        else None
                    ),
                    "display_start": self._format_timestamp(clipped_start, zone),
                    "display_end": self._format_timestamp(clipped_end, zone),
                    "seconds": seconds,
                    "start_clipped": clipped_start > start_ts,
                    "end_clipped": clipped_end < end_ts,
                    "active": row["ended_at"] is None,
                }
            )
        boundaries = self._timeline_boundaries(
            visible_rows, day_start, day_end, now, zone
        )
        return {
            "date": day.isoformat(),
            "tz_offset": tz_offset_minutes,
            "day_start": self._format_timestamp(day_start, zone),
            "day_end": self._format_timestamp(day_end, zone),
            "now": self._format_timestamp(now, zone),
            "segments": segments,
            "boundaries": boundaries,
            "totals_seconds": totals,
        }

    def _timeline_boundaries(
        self,
        rows: list[sqlite3.Row],
        day_start: float,
        day_end: float,
        now: float,
        zone: tzinfo | None,
    ) -> list[dict[str, Any]]:
        boundaries: list[dict[str, Any]] = []
        limit = min(day_end, now)
        for index in range(len(rows) - 1):
            before = rows[index]
            after = rows[index + 1]
            if before["ended_at"] is None:
                continue
            before_end = parse_datetime(before["ended_at"]).timestamp()
            after_start = parse_datetime(after["started_at"]).timestamp()
            if int(before_end) != int(after_start):
                continue
            before_start = parse_datetime(before["started_at"]).timestamp()
            after_end = (
                parse_datetime(after["ended_at"]).timestamp()
                if after["ended_at"] is not None
                else now
            )
            lower = max(day_start + 1, before_start + 1)
            upper = min(day_end, after_end) - 1
            editable = (
                day_start < before_end < limit
                and lower <= before_end <= upper
            )
            boundaries.append(
                {
                    "before_id": before["id"],
                    "after_id": after["id"],
                    "at": self._format_timestamp(before_end, zone),
                    "editable": editable,
                    "min_at": self._format_timestamp(lower, zone),
                    "max_at": self._format_timestamp(upper, zone),
                }
            )
        return boundaries

    def adjust_segment_boundary(
        self,
        before_id: str,
        after_id: str,
        at: str,
        tz_offset_minutes: int | None = None,
    ) -> dict[str, Any]:
        zone = self._timeline_zone(tz_offset_minutes)
        if not isinstance(before_id, str) or not before_id:
            raise ValueError("缺少前一个状态区间")
        if not isinstance(after_id, str) or not after_id:
            raise ValueError("缺少后一个状态区间")
        if not isinstance(at, str) or not at:
            raise ValueError("缺少调整后的时间")
        try:
            moment = parse_datetime(at)
        except ValueError as error:
            raise ValueError("调整后的时间格式无效") from error
        target_ts = moment.timestamp()
        now = time.time()
        if target_ts > now:
            raise ValueError("不能把状态时间调整到未来")
        target_ts = float(int(round(target_ts)))
        day = (
            datetime.fromtimestamp(target_ts, tz=zone).date()
            if zone is not None
            else datetime.fromtimestamp(target_ts).astimezone().date()
        )
        try:
            with self.database.connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                before = self._load_boundary_segment(connection, before_id)
                after = self._load_boundary_segment(connection, after_id)
                if before is None or after is None:
                    raise ValueError("状态区间不存在，请刷新后重试")
                if before["ended_at"] is None:
                    raise RuntimeError("进行中的状态区间不能作为调整的前一段")
                before_start = parse_datetime(before["started_at"]).timestamp()
                before_end = parse_datetime(before["ended_at"]).timestamp()
                after_start = parse_datetime(after["started_at"]).timestamp()
                after_end = (
                    parse_datetime(after["ended_at"]).timestamp()
                    if after["ended_at"] is not None
                    else now
                )
                if int(before_end) != int(after_start):
                    raise RuntimeError("状态区间已变化，请刷新后重试")
                if target_ts - before_start < 1 or after_end - target_ts < 1:
                    raise ValueError("每个状态时长至少为 1 秒")
                stored_at = self._format_timestamp(target_ts)
                connection.execute(
                    "UPDATE state_segments SET ended_at = ? WHERE id = ?",
                    (stored_at, before_id),
                )
                connection.execute(
                    "UPDATE state_segments SET started_at = ? WHERE id = ?",
                    (stored_at, after_id),
                )
                self._sync_segment_end(connection, before, target_ts, stored_at)
                self._sync_segment_start(connection, after, target_ts, stored_at)
        except sqlite3.IntegrityError as error:
            raise RuntimeError(
                "调整后的时间与现有记录冲突，请刷新后重试"
            ) from error
        return self.timeline(day, tz_offset_minutes)

    @staticmethod
    def _load_boundary_segment(
        connection: sqlite3.Connection, segment_id: str
    ) -> sqlite3.Row | None:
        return connection.execute(
            """
            SELECT s.id, s.status, s.started_at, s.ended_at, s.task_id,
                   s.rest_category, s.rest_item,
                   t.name AS task_name,
                   t.completion_notes AS task_completion_notes,
                   t.is_completed AS task_is_completed,
                   t.started_at AS task_started_at,
                   t.ended_at AS task_ended_at,
                   t.actual_seconds AS task_actual_seconds,
                   t.goal_id AS task_goal_id
            FROM state_segments AS s
            LEFT JOIN tasks AS t ON t.id = s.task_id
            WHERE s.id = ?
            """,
            (segment_id,),
        ).fetchone()

    def _sync_segment_end(
        self,
        connection: sqlite3.Connection,
        segment: sqlite3.Row,
        target_ts: float,
        stored_at: str,
    ) -> None:
        segment_start = parse_datetime(segment["started_at"]).timestamp()
        duration = int(max(0, target_ts - segment_start))
        connection.execute(
            "UPDATE logs SET execution_duration_seconds = ? "
            "WHERE state_segment_id = ?",
            (duration, segment["id"]),
        )
        if segment["status"] != "EXECUTE" or segment["task_id"] is None:
            return
        if segment["task_started_at"] is None:
            return
        new_actual = elapsed_seconds(segment["task_started_at"], stored_at)
        old_actual = segment["task_actual_seconds"]
        connection.execute(
            "UPDATE tasks SET ended_at = ?, actual_seconds = ? WHERE id = ?",
            (stored_at, new_actual, segment["task_id"]),
        )
        if old_actual is not None and segment["task_goal_id"] is not None:
            self._apply_goal_hours_delta(
                connection,
                segment["task_goal_id"],
                (new_actual - int(old_actual)) / 3600,
            )
        content = self._format_end_execute_content(segment, new_actual)
        connection.execute(
            "UPDATE logs SET occurred_at = ?, content = ? "
            "WHERE state_segment_id = ? AND type = 'END_EXECUTE'",
            (stored_at, content, segment["id"]),
        )

    def _sync_segment_start(
        self,
        connection: sqlite3.Connection,
        segment: sqlite3.Row,
        target_ts: float,
        stored_at: str,
    ) -> None:
        connection.execute(
            "UPDATE logs SET occurred_at = ? "
            "WHERE state_segment_id = ? AND type LIKE 'START_%'",
            (stored_at, segment["id"]),
        )
        if segment["status"] == "EXECUTE" and segment["task_id"] is not None:
            if segment["task_started_at"] is None:
                return
            if segment["task_ended_at"] is None:
                connection.execute(
                    "UPDATE tasks SET started_at = ? WHERE id = ?",
                    (stored_at, segment["task_id"]),
                )
                return
            new_actual = elapsed_seconds(stored_at, segment["task_ended_at"])
            old_actual = segment["task_actual_seconds"]
            connection.execute(
                "UPDATE tasks SET started_at = ?, actual_seconds = ? WHERE id = ?",
                (stored_at, new_actual, segment["task_id"]),
            )
            if old_actual is not None and segment["task_goal_id"] is not None:
                self._apply_goal_hours_delta(
                    connection,
                    segment["task_goal_id"],
                    (new_actual - int(old_actual)) / 3600,
                )
            connection.execute(
                "UPDATE logs SET execution_duration_seconds = ? "
                "WHERE state_segment_id = ?",
                (new_actual, segment["id"]),
            )
            content = self._format_end_execute_content(segment, new_actual)
            connection.execute(
                "UPDATE logs SET content = ? "
                "WHERE state_segment_id = ? AND type = 'END_EXECUTE'",
                (content, segment["id"]),
            )
            return
        if segment["ended_at"] is not None:
            segment_end = parse_datetime(segment["ended_at"]).timestamp()
            duration = int(max(0, segment_end - target_ts))
            connection.execute(
                "UPDATE logs SET execution_duration_seconds = ? "
                "WHERE state_segment_id = ?",
                (duration, segment["id"]),
            )

    @staticmethod
    def _format_end_execute_content(segment: sqlite3.Row, duration: int) -> str:
        completion = (segment["task_completion_notes"] or "").strip() or "未填写"
        total_minutes = duration // 60
        hours, minutes = divmod(total_minutes, 60)
        return (
            f"结束任务：{segment['task_name']} (执行时间：{hours:02d}:{minutes:02d})\n"
            f"完成情况：{completion}\n"
            f"任务已完成：{'是' if segment['task_is_completed'] else '否'}"
        )

    @staticmethod
    def _apply_goal_hours_delta(
        connection: sqlite3.Connection,
        goal_id: str,
        delta_hours: float,
    ) -> None:
        visited: set[str] = set()
        current: str | None = goal_id
        while current is not None:
            if current in visited:
                raise RuntimeError("目标关联存在循环，无法累计执行工时")
            visited.add(current)
            cursor = connection.execute(
                "UPDATE goals SET accumulated_hours = accumulated_hours + ? "
                "WHERE id = ?",
                (delta_hours, current),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("关联目标不存在，无法累计执行工时")
            parent = connection.execute(
                "SELECT parent_goal_id FROM goals WHERE id = ?", (current,)
            ).fetchone()
            current = parent["parent_goal_id"] if parent else None


def default_database_path() -> Path:
    return Path(__file__).resolve().parent.parent / "diary.sqlite3"


def legacy_database_path() -> Path:
    local_app_data = Path(
        os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    )
    return local_app_data / "PersonalDiarySystem" / "diary.sqlite3"
