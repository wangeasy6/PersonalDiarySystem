from __future__ import annotations

import tempfile
import sqlite3
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch

from diary.database import Database, SCHEMA, migrate_database_location
from diary.service import DiaryService, default_database_path


class DiaryServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Database(Path(self.temp_dir.name) / "test.sqlite3")
        self.service = DiaryService(self.database)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_initial_state_and_start_log(self) -> None:
        self.assertEqual(self.service.current_state()["status"], "SCHEDULE")
        logs = self.service.logs()
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["type"], "SYSTEM_START")
        self.assertEqual(logs[0]["content"], "开始调度")
        self.assertIsNone(logs[0]["execution_duration_seconds"])

    def test_logs_can_be_filtered_by_inclusive_date_range(self) -> None:
        end_date = date.today()
        start_date = end_date - timedelta(days=6)
        with self.database.connect() as connection:
            for log_id, timestamp in (
                ("before-range", f"{start_date - timedelta(days=1)}T23:59:00+08:00"),
                ("in-range-start", f"{start_date}T00:00:00+08:00"),
                ("in-range-end", f"{end_date}T23:59:00+08:00"),
                ("after-range", f"{end_date + timedelta(days=1)}T00:00:00+08:00"),
            ):
                connection.execute(
                    """
                    INSERT INTO logs(
                        id, occurred_at, sequence, type, status, content,
                        execution_duration_seconds, state_segment_id
                    ) VALUES (?, ?, 1, 'TEST', 'SCHEDULE', ?, NULL, NULL)
                    """,
                    (log_id, timestamp, log_id),
                )
        logs = self.service.logs(start_date, end_date, limit=None)
        ids = {log["content"] for log in logs}
        self.assertIn("in-range-start", ids)
        self.assertIn("in-range-end", ids)
        self.assertNotIn("before-range", ids)
        self.assertNotIn("after-range", ids)

    def test_task_validation_rejects_empty_name_and_invalid_estimate(self) -> None:
        with self.assertRaises(ValueError):
            self.service.start_task("  ")
        with self.assertRaises(ValueError):
            self.service.start_task("有效任务", estimated_minutes=1441)
        self.assertEqual(self.service.current_state()["status"], "SCHEDULE")

    def test_goal_crud_persists_all_fields_and_orders_incomplete_first(self) -> None:
        created = date(2026, 12, 1)
        starts = date(2026, 12, 7)
        ends = date(2027, 1, 7)
        goal_id = self.service.create_goal(
            "月",
            "完成 Python 学习计划",
            created,
            starts,
            ends,
            "学习",
            "完成基础语法和项目练习",
            12.5,
            80,
            35,
            False,
        )
        goal = self.service.goals()[0]
        self.assertEqual(goal["id"], goal_id)
        self.assertEqual(goal["period"], "月")
        self.assertEqual(goal["title"], "完成 Python 学习计划")
        self.assertEqual(goal["created_date"], created.isoformat())
        self.assertEqual(goal["estimated_hours"], 12.5)
        self.assertEqual(goal["progress"], 35)
        self.assertEqual(goal["is_completed"], 0)
        self.assertEqual(goal["accumulated_hours"], 0)
        self.assertIsNone(goal["parent_goal_id"])

        self.service.update_goal(
            goal_id,
            "季",
            "完成 Python 学习计划",
            created,
            starts,
            ends,
            "学习",
            "完成基础语法、练习和复盘",
            16,
            100,
            100,
            True,
        )
        updated = self.service.goals()[0]
        self.assertEqual(updated["period"], "季")
        self.assertEqual(updated["progress"], 100)
        self.assertEqual(updated["is_completed"], 1)
        self.service.delete_goal(goal_id)
        self.assertEqual(self.service.goals(), [])

    def test_goal_earned_score_uses_hours_and_completion_reward(self) -> None:
        today = date.today()
        goal_id = self.service.create_goal(
            "周", "计分目标", today, today, today, "学习", "", 5, 20, 0, False
        )
        goal = self.service.goals()[0]
        self.assertAlmostEqual(goal["earned_score"], -1)

        with self.database.connect() as connection:
            connection.execute(
                "UPDATE goals SET accumulated_hours = ? WHERE id = ?",
                (2.5, goal_id),
            )
        goal = self.service.goals()[0]
        self.assertAlmostEqual(goal["earned_score"], 1.5)

        self.service.update_goal(
            goal_id,
            "周",
            "计分目标",
            today,
            today,
            today,
            "学习",
            "",
            5,
            20,
            0,
            True,
        )
        goal = self.service.goals()[0]
        self.assertAlmostEqual(goal["earned_score"], 22.5)

    def test_goals_archive_after_end_date_and_restore_when_extended(self) -> None:
        today = date.today()
        active_id = self.service.create_goal(
            "周", "进行中目标", today, today, today, "个人", "", 1, 1, 0, False
        )
        archived_id = self.service.create_goal(
            "周",
            "已结束目标",
            today,
            today - timedelta(days=6),
            today - timedelta(days=1),
            "个人",
            "",
            1,
            1,
            0,
            False,
        )
        all_goals = {
            goal["id"]: goal
            for goal in self.service.goals(include_archived=True)
        }
        self.assertFalse(all_goals[active_id]["archived"])
        self.assertTrue(all_goals[archived_id]["archived"])
        self.assertEqual(
            [goal["id"] for goal in self.service.goals()], [active_id]
        )

        self.service.update_goal(
            archived_id,
            "周",
            "已结束目标",
            today,
            today - timedelta(days=6),
            today,
            "个人",
            "",
            1,
            1,
            0,
            False,
        )
        self.assertEqual(
            {goal["id"] for goal in self.service.goals()},
            {active_id, archived_id},
        )

    def test_goal_validation_rejects_invalid_period_dates_and_progress(self) -> None:
        values = (
            "周",
            "目标",
            date.today(),
            date(2026, 12, 8),
            date(2026, 12, 7),
            "学习",
            "",
            1.0,
            10,
            0,
            False,
        )
        with self.assertRaises(ValueError):
            self.service.create_goal(*values)
        values = (*values[:0], "未知周期", *values[1:])
        with self.assertRaises(ValueError):
            self.service.create_goal(*values)
        values = ("周", "目标", date.today(), date.today(), date.today(),
                  "学习", "", 1.0, 10, -1, False)
        with self.assertRaises(ValueError):
            self.service.create_goal(*values)

    def test_goal_progress_can_exceed_100_percent(self) -> None:
        today = date.today()
        goal_id = self.service.create_goal(
            "周", "超额进度目标", today, today, today, "学习", "",
            1, 10, 150, False,
        )
        self.assertEqual(self.service.goals()[0]["progress"], 150)
        self.service.update_goal(
            goal_id, "周", "超额进度目标", today, today, today, "学习", "",
            1, 10, 10000000, False,
        )
        self.assertEqual(self.service.goals()[0]["progress"], 10000000)

    def test_goal_schema_upgrade_preserves_existing_task_and_state_data(self) -> None:
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO tasks(
                    id, name, description, plan, started_at, saved
                ) VALUES ('existing-task', '既有任务', '', '', ?, 1)
                """,
                (datetime.now().astimezone().isoformat(timespec="seconds"),),
            )
            connection.execute("DROP TABLE goals")
            connection.execute("PRAGMA user_version = 5")

        upgraded = Database(self.database.path)
        with upgraded.connect() as connection:
            task = connection.execute(
                "SELECT name FROM tasks WHERE id = 'existing-task'"
            ).fetchone()
            goal_table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'goals'"
            ).fetchone()
        self.assertEqual(task["name"], "既有任务")
        self.assertIsNotNone(goal_table)
        self.assertEqual(DiaryService(upgraded).current_state()["status"], "SCHEDULE")

    def test_database_migrates_version_six_goal_tracking_fields(self) -> None:
        legacy_path = Path(self.temp_dir.name) / "version-six.sqlite3"
        connection = sqlite3.connect(legacy_path)
        connection.executescript(
            """
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                plan TEXT NOT NULL,
                completion_notes TEXT NOT NULL DEFAULT '',
                is_completed INTEGER NOT NULL DEFAULT 0,
                estimated_minutes INTEGER,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                actual_seconds INTEGER,
                saved INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE goals (
                id TEXT PRIMARY KEY,
                period TEXT NOT NULL,
                title TEXT NOT NULL,
                created_date TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                category TEXT NOT NULL,
                short_name TEXT NOT NULL,
                details TEXT NOT NULL,
                estimated_hours REAL NOT NULL,
                reward_score INTEGER NOT NULL,
                progress INTEGER NOT NULL,
                is_completed INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO goals(
                id, period, title, created_date, start_date, end_date,
                category, short_name, details, estimated_hours, reward_score,
                progress
            ) VALUES (
                'v6-goal', '周', '既有目标', '2026-12-01', '2026-12-01',
                '2026-12-07', '学习', '目标', '', 5, 10, 20
            );
            INSERT INTO tasks(
                id, name, description, plan, started_at
            ) VALUES ('v6-task', '既有任务', '', '', '2026-12-01T10:00:00+08:00');
            PRAGMA user_version = 6;
            """
        )
        connection.close()

        upgraded = Database(legacy_path)
        with upgraded.connect() as connection:
            task = connection.execute(
                "SELECT name, goal_id FROM tasks WHERE id = 'v6-task'"
            ).fetchone()
            goal = connection.execute(
                "SELECT title, accumulated_hours, parent_goal_id "
                "FROM goals WHERE id = 'v6-goal'"
            ).fetchone()
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            goal_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(goals)")
            }
            violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        self.assertEqual(task["name"], "既有任务")
        self.assertIsNone(task["goal_id"])
        self.assertEqual(goal["title"], "既有目标")
        self.assertEqual(goal["accumulated_hours"], 0)
        self.assertIsNone(goal["parent_goal_id"])
        self.assertNotIn("short_name", goal_columns)
        self.assertEqual(version, 11)
        self.assertEqual(violations, [])

    def test_database_migrates_goal_progress_limit_and_preserves_links(self) -> None:
        legacy_path = Path(self.temp_dir.name) / "progress-legacy.sqlite3"
        legacy_schema = SCHEMA.replace(
            "progress INTEGER NOT NULL CHECK (progress >= 0)",
            "progress INTEGER NOT NULL CHECK (progress BETWEEN 0 AND 100)",
        )
        connection = sqlite3.connect(legacy_path)
        try:
            connection.executescript(legacy_schema)
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(
                "INSERT INTO goals(id, period, title, created_date, start_date, "
                "end_date, category, details, estimated_hours, reward_score, "
                "progress, is_completed, accumulated_hours) VALUES "
                "('parent', '年', '长期目标', '2026-01-01', '2026-01-01', "
                "'2026-12-31', '学习', '', 10, 5, 50, 0, 0)"
            )
            connection.execute(
                "INSERT INTO goals(id, period, title, created_date, start_date, "
                "end_date, category, details, estimated_hours, reward_score, "
                "progress, is_completed, accumulated_hours, parent_goal_id) VALUES "
                "('child', '月', '短期目标', '2026-01-01', '2026-01-01', "
                "'2026-01-31', '学习', '', 5, 5, 30, 0, 0, 'parent')"
            )
            connection.execute(
                "INSERT INTO tasks(id, name, description, plan, started_at, goal_id) "
                "VALUES ('task', '任务', '', '', '2026-01-01T10:00:00+08:00', 'child')"
            )
            connection.execute("PRAGMA user_version = 10")
            connection.commit()
        finally:
            connection.close()

        migrated = Database(legacy_path)
        with migrated.connect() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            connection.execute(
                "UPDATE goals SET progress = 150 WHERE id = 'child'"
            )
            progress = connection.execute(
                "SELECT progress FROM goals WHERE id = 'child'"
            ).fetchone()[0]
            connection.execute("DELETE FROM goals WHERE id = 'parent'")
            parent_link = connection.execute(
                "SELECT parent_goal_id FROM goals WHERE id = 'child'"
            ).fetchone()[0]
            task_goal_before = connection.execute(
                "SELECT goal_id FROM tasks WHERE id = 'task'"
            ).fetchone()[0]
            connection.execute("DELETE FROM goals WHERE id = 'child'")
            task_goal_after = connection.execute(
                "SELECT goal_id FROM tasks WHERE id = 'task'"
            ).fetchone()[0]
            violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        self.assertEqual(version, 11)
        self.assertEqual(progress, 150)
        self.assertIsNone(parent_link)
        self.assertEqual(task_goal_before, "child")
        self.assertIsNone(task_goal_after)
        self.assertEqual(violations, [])

    def test_rest_substates_and_custom_consumer_item_are_persisted(self) -> None:
        self.service.transition(
            "BIOLOGICAL",
            rest_category="生理起居",
            rest_item="吃喝",
        )
        state = self.service.current_state()
        self.assertEqual(state["status"], "BIOLOGICAL")
        self.assertEqual(state["rest_category"], "生理起居")
        self.assertEqual(state["rest_item"], "吃喝")

        self.service.transition(
            "CONSUMER",
            rest_category="消费者",
            rest_item="播客",
        )
        state = self.service.current_state()
        self.assertEqual(state["rest_category"], "消费者")
        self.assertEqual(state["rest_item"], "播客")
        self.assertIn("播客", self.service.rest_items("消费者"))

        self.service.transition("SCHEDULE")
        self.assertEqual(self.service.current_state()["status"], "SCHEDULE")

    def test_entering_consumer_writes_start_log(self) -> None:
        self.service.transition(
            "CONSUMER",
            rest_category="消费者",
            rest_item="看书",
        )

        log = next(
            log
            for log in self.service.logs()
            if log["type"] == "START_CONSUMER"
        )
        self.assertEqual(log["status"], "CONSUMER")
        self.assertEqual(log["content"], "开始消费者：看书")

    def test_housework_is_available_as_biological_rest_item(self) -> None:
        self.assertIn("家务", self.service.rest_items("生理起居"))
        self.service.transition(
            "BIOLOGICAL",
            rest_category="生理起居",
            rest_item="家务",
        )
        self.assertEqual(self.service.current_state()["rest_item"], "家务")

    def test_same_rest_category_can_switch_to_a_different_item(self) -> None:
        self.service.transition(
            "BIOLOGICAL",
            rest_category="生理起居",
            rest_item="吃喝",
        )
        self.service.transition(
            "BIOLOGICAL",
            rest_category="生理起居",
            rest_item="拉撒",
        )
        self.assertEqual(self.service.current_state()["rest_item"], "拉撒")
        with self.assertRaises(ValueError):
            self.service.transition(
                "BIOLOGICAL",
                rest_category="生理起居",
                rest_item="拉撒",
            )

        self.service.transition(
            "CONSUMER",
            rest_category="消费者",
            rest_item="看书",
        )
        self.service.transition(
            "CONSUMER",
            rest_category="消费者",
            rest_item="电视电影",
        )
        self.assertEqual(self.service.current_state()["rest_item"], "电视电影")
        with self.assertRaises(ValueError):
            self.service.transition(
                "CONSUMER",
                rest_category="消费者",
                rest_item="电视电影",
            )

    def test_rest_cannot_transition_directly_to_execute(self) -> None:
        self.service.transition(
            "BIOLOGICAL",
            rest_category="生理起居",
            rest_item="睡",
        )
        with self.assertRaises(ValueError):
            self.service.transition("EXECUTE")

    def test_start_task_and_transition_back_saves_duration(self) -> None:
        self.service.start_task("测试任务", "描述", "计划", 30)
        state = self.service.current_state()
        self.assertEqual(state["status"], "EXECUTE")
        self.assertEqual(state["task_name"], "测试任务")

        self.service.transition("SCHEDULE")
        self.assertEqual(self.service.current_state()["status"], "SCHEDULE")
        with self.database.connect() as connection:
            task = connection.execute("SELECT saved, actual_seconds FROM tasks").fetchone()
            execute_log = connection.execute(
                "SELECT execution_duration_seconds FROM logs WHERE type = 'START_EXECUTE'"
            ).fetchone()
        self.assertEqual(task["saved"], 1)
        self.assertGreaterEqual(task["actual_seconds"], 0)
        self.assertGreaterEqual(execute_log["execution_duration_seconds"], 0)

    def test_ending_goal_linked_task_accumulates_actual_hours(self) -> None:
        today = date.today()
        long_term_goal_id = self.service.create_goal(
            "长期",
            "长期目标",
            today,
            today,
            today,
            "学习",
            "",
            100,
            200,
            0,
            False,
        )
        yearly_goal_id = self.service.create_goal(
            "年",
            "年度目标",
            today,
            today,
            today,
            "学习",
            "",
            50,
            100,
            0,
            False,
            long_term_goal_id,
        )
        goal_id = self.service.create_goal(
            "周",
            "本周目标",
            today,
            today,
            today,
            "学习",
            "",
            10,
            20,
            0,
            False,
            yearly_goal_id,
        )
        started_at = datetime.now().astimezone().replace(microsecond=0)
        duration_seconds = 5415
        with patch("diary.service.local_now") as now:
            now.return_value = started_at
            self.service.start_task("关联目标任务", goal_id=goal_id)
            now.return_value = started_at + timedelta(seconds=duration_seconds)
            self.service.transition("SCHEDULE")

        with self.database.connect() as connection:
            task = connection.execute(
                "SELECT goal_id, plan, actual_seconds, is_completed FROM tasks"
            ).fetchone()
        goals = {goal["id"]: goal for goal in self.service.goals()}
        self.assertEqual(task["goal_id"], goal_id)
        self.assertEqual(task["plan"], "[周] 本周目标")
        self.assertEqual(task["actual_seconds"], duration_seconds)
        self.assertEqual(task["is_completed"], 0)
        for accumulated_goal_id in (
            goal_id,
            yearly_goal_id,
            long_term_goal_id,
        ):
            self.assertAlmostEqual(
                goals[accumulated_goal_id]["accumulated_hours"],
                duration_seconds / 3600,
                places=8,
            )

    def test_goal_hierarchy_rejects_non_longer_parents_and_protects_children(self) -> None:
        today = date.today()
        week_goal_id = self.service.create_goal(
            "周", "周目标", today, today, today, "学习", "", 1, 1, 0, False
        )
        month_goal_id = self.service.create_goal(
            "月", "月目标", today, today, today, "学习", "", 1, 1, 0, False
        )
        with self.assertRaisesRegex(ValueError, "周期更长"):
            self.service.create_goal(
                "月",
                "无效关联目标",
                today,
                today,
                today,
                "学习",
                "",
                1,
                1,
                0,
                False,
                week_goal_id,
            )

        self.service.update_goal(
            week_goal_id,
            "季",
            "周目标",
            today,
            today,
            today,
            "学习",
            "",
            1,
            1,
            0,
            False,
        )
        self.service.update_goal(
            month_goal_id,
            "月",
            "月目标",
            today,
            today,
            today,
            "学习",
            "",
            1,
            1,
            0,
            False,
            week_goal_id,
        )
        with self.assertRaisesRegex(ValueError, "已关联的短期目标"):
            self.service.update_goal(
                week_goal_id,
                "月",
                "周目标",
                today,
                today,
                today,
                "学习",
                "",
                1,
                1,
                0,
                False,
            )

    def test_deleting_parent_goal_unlinks_children(self) -> None:
        today = date.today()
        parent_goal_id = self.service.create_goal(
            "年", "年度目标", today, today, today, "学习", "", 1, 1, 0, False
        )
        child_goal_id = self.service.create_goal(
            "月",
            "月度目标",
            today,
            today,
            today,
            "学习",
            "",
            1,
            1,
            0,
            False,
            parent_goal_id,
        )

        self.service.delete_goal(parent_goal_id)

        child = next(goal for goal in self.service.goals() if goal["id"] == child_goal_id)
        self.assertIsNone(child["parent_goal_id"])

    def test_end_execute_log_formats_execution_time_as_hours_and_minutes(self) -> None:
        started_at = datetime.now().astimezone().replace(
            hour=10, minute=0, second=0, microsecond=0
        )
        with patch("diary.service.local_now") as now:
            now.return_value = started_at
            self.service.start_task("时长格式测试")
            now.return_value = started_at + timedelta(seconds=3660)
            self.service.transition("SCHEDULE")

        end_log = next(
            log for log in self.service.logs() if log["type"] == "END_EXECUTE"
        )
        self.assertIn("(执行时间：01:01)", end_log["content"])

    def test_incomplete_task_is_recorded_and_suggested_after_ending(self) -> None:
        self.service.start_task("未完成任务")
        self.service.transition("REST", completion_notes="完成一半")
        with self.database.connect() as connection:
            task = connection.execute(
                "SELECT saved, completion_notes FROM tasks"
            ).fetchone()
            end_log = connection.execute(
                "SELECT content FROM logs WHERE type = 'END_EXECUTE'"
            ).fetchone()
        self.assertEqual(task["saved"], 1)
        self.assertEqual(task["completion_notes"], "完成一半")
        self.assertIn("完成情况：完成一半", end_log["content"])
        self.assertIn("任务已完成：否", end_log["content"])
        self.assertEqual(self.service.incomplete_task_names_for_today(), ["未完成任务"])
        self.assertEqual(self.service.current_state()["status"], "BIOLOGICAL")

    def test_completion_notes_are_restored_and_logged_when_task_ends(self) -> None:
        self.service.start_task("记录结果")
        task_id = self.service.current_state()["task_id"]
        self.service.update_completion_notes(task_id, "已完成核心功能")
        self.assertEqual(self.service.current_state()["completion_notes"], "已完成核心功能")
        self.service.transition("SCHEDULE")
        end_log = next(log for log in self.service.logs() if log["type"] == "END_EXECUTE")
        self.assertIn("完成情况：已完成核心功能", end_log["content"])

    def test_completion_notes_are_limited_to_1000_characters(self) -> None:
        self.service.start_task("结果长度校验")
        task_id = self.service.current_state()["task_id"]
        with self.assertRaises(ValueError):
            self.service.update_completion_notes(task_id, "x" * 1001)

    def test_completed_task_is_persisted_and_logged(self) -> None:
        self.service.start_task("完成状态任务")
        task_id = self.service.current_state()["task_id"]
        self.service.update_task_completed(task_id, True)
        self.assertEqual(self.service.current_state()["is_completed"], 1)
        self.service.transition("SCHEDULE")
        with self.database.connect() as connection:
            completed = connection.execute(
                "SELECT is_completed FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()["is_completed"]
        end_log = next(log for log in self.service.logs() if log["type"] == "END_EXECUTE")
        self.assertEqual(completed, 1)
        self.assertIn("任务已完成：是", end_log["content"])

    def test_today_suggestions_only_include_ended_incomplete_tasks(self) -> None:
        self.service.start_task("今天未完成")
        self.service.transition("SCHEDULE")
        self.assertEqual(self.service.incomplete_task_names_for_today(), ["今天未完成"])

        self.service.start_task("今天已完成")
        task_id = self.service.current_state()["task_id"]
        self.service.update_task_completed(task_id, True)
        self.service.transition("SCHEDULE")
        self.assertEqual(self.service.incomplete_task_names_for_today(), ["今天未完成"])

    def test_today_suggestions_exclude_tasks_started_on_previous_day(self) -> None:
        started = datetime.combine(
            date.today() - timedelta(days=1), time(23, 50)
        ).astimezone()
        ended = started + timedelta(minutes=20)
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO tasks(
                    id, name, description, plan, started_at, ended_at,
                    actual_seconds, saved, completion_notes, is_completed
                ) VALUES (?, ?, '', '', ?, ?, 1200, 0, '', 0)
                """,
                (
                    "yesterday-task",
                    "昨天开始的任务",
                    started.isoformat(timespec="seconds"),
                    ended.isoformat(timespec="seconds"),
                ),
            )
        self.assertNotIn(
            "昨天开始的任务", self.service.incomplete_task_names_for_today()
        )

    def test_service_transition_ends_task_without_prompt_choice(self) -> None:
        self.service.start_task("测试任务")
        self.service.transition("SCHEDULE")
        self.assertEqual(self.service.current_state()["status"], "SCHEDULE")

    def test_logs_store_duration_only_for_closed_state(self) -> None:
        with patch("diary.service.local_now") as now:
            now.return_value = datetime(2026, 12, 1, 10, 0, 0).astimezone()
            service = DiaryService(Database(Path(self.temp_dir.name) / "timed.sqlite3"))
            now.return_value = datetime(2026, 12, 1, 10, 0, 12).astimezone()
            service.transition("REST")
        with service.database.connect() as connection:
            schedule_log = connection.execute(
                "SELECT execution_duration_seconds FROM logs WHERE type = 'SYSTEM_START'"
            ).fetchone()
            rest_log = connection.execute(
                "SELECT execution_duration_seconds FROM logs WHERE type = 'START_BIOLOGICAL'"
            ).fetchone()
        self.assertEqual(schedule_log["execution_duration_seconds"], 12)
        self.assertIsNone(rest_log["execution_duration_seconds"])

    def test_statistics_include_status_totals_and_saved_tasks(self) -> None:
        self.service.start_task("统计任务")
        self.service.transition("SCHEDULE")
        today = date.today()
        data = self.service.statistics(today, today)
        self.assertIn("SCHEDULE", data["totals_seconds"])
        self.assertEqual(data["saved_task_count"], 1)
        self.assertEqual(data["tasks"][0]["name"], "统计任务")
        self.assertGreaterEqual(data["totals_seconds"]["EXECUTE"], 0)

    def test_statistics_reject_reversed_dates(self) -> None:
        with self.assertRaises(ValueError):
            self.service.statistics(date.today(), date.today() - timedelta(days=1))

    def test_statistics_split_overnight_state_across_selected_days(self) -> None:
        today = date.today()
        yesterday = today - timedelta(days=1)
        started = datetime.combine(yesterday, time(23, 0)).astimezone()
        ended = datetime.combine(today, time(1, 0)).astimezone()
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO state_segments(id, status, started_at, ended_at)
                VALUES ('overnight', 'BIOLOGICAL', ?, ?)
                """,
                (started.isoformat(timespec="seconds"), ended.isoformat(timespec="seconds")),
            )
        data = self.service.statistics(yesterday, today)
        self.assertEqual(data["totals_seconds"]["BIOLOGICAL"], 7200)
        self.assertEqual(data["daily"][0]["BIOLOGICAL"], 3600)
        self.assertEqual(data["daily"][1]["BIOLOGICAL"], 3600)

    def test_statistics_uses_client_timezone_offset_for_day_boundaries(self) -> None:
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO state_segments(id, status, started_at, ended_at)
                VALUES ('tz-offset', 'EXECUTE',
                        '2026-12-10T16:30:00+00:00',
                        '2026-12-10T17:30:00+00:00')
                """
            )
        day = date(2026, 12, 11)
        local_data = self.service.statistics(day, day, tz_offset_minutes=480)
        self.assertEqual(local_data["totals_seconds"]["EXECUTE"], 3600)
        self.assertEqual(local_data["daily"][0]["EXECUTE"], 3600)

        utc_data = self.service.statistics(day, day, tz_offset_minutes=0)
        self.assertEqual(utc_data["totals_seconds"]["EXECUTE"], 0)

        with self.assertRaises(ValueError):
            self.service.statistics(day, day, tz_offset_minutes=2000)

    def test_database_migrates_existing_tasks_table(self) -> None:
        legacy_path = Path(self.temp_dir.name) / "legacy.sqlite3"
        connection = sqlite3.connect(legacy_path)
        try:
            connection.execute(
                """
                CREATE TABLE tasks (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    plan TEXT NOT NULL,
                    estimated_minutes INTEGER,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    actual_seconds INTEGER,
                    saved INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            connection.execute(
                """
                INSERT INTO tasks(
                    id, name, description, plan, started_at, saved
                ) VALUES ('legacy-task', '旧任务', '', '', '2026-01-01T10:00:00+08:00', 1)
                """
            )
            connection.commit()
        finally:
            connection.close()
        migrated = Database(legacy_path)
        with migrated.connect() as connection:
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(tasks)")
            }
            task = connection.execute(
                "SELECT name, completion_notes, is_completed "
                "FROM tasks WHERE id = 'legacy-task'"
            ).fetchone()
        self.assertIn("completion_notes", columns)
        self.assertIn("is_completed", columns)
        self.assertEqual(task["name"], "旧任务")
        self.assertEqual(task["completion_notes"], "")
        self.assertEqual(task["is_completed"], 0)

    def test_database_migrates_rest_codes_and_preserves_consumer_history(self) -> None:
        legacy_path = Path(self.temp_dir.name) / "rest-legacy.sqlite3"
        connection = sqlite3.connect(legacy_path)
        connection.execute(
            """
            CREATE TABLE state_segments (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                task_id TEXT,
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
                status TEXT NOT NULL,
                content TEXT NOT NULL,
                execution_duration_seconds INTEGER,
                state_segment_id TEXT,
                UNIQUE (occurred_at, sequence)
            )
            """
        )
        connection.execute(
            """
            INSERT INTO state_segments(
                id, status, started_at, ended_at, rest_category, rest_item
            )
            VALUES
                ('rest-old', 'REST', '2026-01-01T09:00:00+08:00',
                 '2026-01-01T10:00:00+08:00', NULL, NULL),
                ('consumer-old', 'REST_CONSUMER', '2026-01-01T10:00:00+08:00',
                 NULL, '消费者', '看书')
            """
        )
        connection.execute(
            """
            INSERT INTO logs(
                id, occurred_at, sequence, type, status, content,
                execution_duration_seconds, state_segment_id
            ) VALUES
                ('rest-log', '2026-01-01T09:00:00+08:00', 1,
                 'START_REST', 'REST', '开始休息', NULL, 'rest-old'),
                ('consumer-log', '2026-01-01T10:00:00+08:00', 1,
                 'START_REST_CONSUMER', 'REST_CONSUMER', '开始消费者：看书',
                 NULL, 'consumer-old')
            """
        )
        connection.commit()
        connection.close()
        migrated = Database(legacy_path)
        with migrated.connect() as connection:
            segment = connection.execute(
                "SELECT status, rest_category, rest_item FROM state_segments "
                "WHERE id = 'rest-old'"
            ).fetchone()
            log = connection.execute(
                "SELECT type, status, content FROM logs WHERE id = 'rest-log'"
            ).fetchone()
            consumer_segment = connection.execute(
                "SELECT status, rest_category, rest_item FROM state_segments "
                "WHERE id = 'consumer-old'"
            ).fetchone()
            consumer_log = connection.execute(
                "SELECT type, status, content FROM logs WHERE id = 'consumer-log'"
            ).fetchone()
        self.assertEqual(segment["status"], "BIOLOGICAL")
        self.assertEqual(segment["rest_category"], "生理起居")
        self.assertEqual(segment["rest_item"], "吃喝")
        self.assertEqual(log["type"], "START_BIOLOGICAL")
        self.assertEqual(log["status"], "BIOLOGICAL")
        self.assertEqual(log["content"], "开始休息")
        self.assertEqual(consumer_segment["status"], "CONSUMER")
        self.assertEqual(consumer_segment["rest_category"], "消费者")
        self.assertEqual(consumer_segment["rest_item"], "看书")
        self.assertEqual(consumer_log["type"], "START_CONSUMER")
        self.assertEqual(consumer_log["status"], "CONSUMER")
        self.assertEqual(consumer_log["content"], "开始消费者：看书")

    def test_database_does_not_remigrate_current_rest_segments(self) -> None:
        self.service.transition(
            "BIOLOGICAL",
            rest_category="生理起居",
            rest_item="拉撒",
        )
        self.service.transition(
            "CONSUMER",
            rest_category="消费者",
            rest_item="看书",
        )

        reopened = Database(self.database.path)
        with reopened.connect() as connection:
            segments = connection.execute(
                "SELECT status, rest_category, rest_item FROM state_segments "
                "WHERE status IN ('BIOLOGICAL', 'CONSUMER') "
                "ORDER BY started_at"
            ).fetchall()
            logs = connection.execute(
                "SELECT type, status, content FROM logs "
                "WHERE type IN ('START_BIOLOGICAL', 'START_CONSUMER') "
                "ORDER BY occurred_at, sequence"
            ).fetchall()

        self.assertEqual(
            [(row["status"], row["rest_category"], row["rest_item"]) for row in segments],
            [
                ("BIOLOGICAL", "生理起居", "拉撒"),
                ("CONSUMER", "消费者", "看书"),
            ],
        )
        self.assertEqual(
            [(row["type"], row["status"], row["content"]) for row in logs],
            [
                ("START_BIOLOGICAL", "BIOLOGICAL", "开始生理起居：拉撒"),
                ("START_CONSUMER", "CONSUMER", "开始消费者：看书"),
            ],
        )

    def test_database_location_migration_preserves_source_and_is_idempotent(self) -> None:
        source = Path(self.temp_dir.name) / "old" / "diary.sqlite3"
        destination = Path(self.temp_dir.name) / "app" / "diary.sqlite3"
        source_service = DiaryService(Database(source))
        source_service.transition(
            "CONSUMER",
            rest_category="消费者",
            rest_item="看书",
        )

        self.assertTrue(migrate_database_location(source, destination))
        self.assertTrue(source.exists())
        self.assertFalse(migrate_database_location(source, destination))

        destination_service = DiaryService(Database(destination))
        self.assertEqual(destination_service.current_state()["status"], "CONSUMER")
        self.assertTrue(
            any(
                log["type"] == "START_CONSUMER"
                for log in destination_service.logs(limit=None)
            )
        )
        with Database(source).connect() as connection:
            self.assertIsNone(
                connection.execute(
                    "SELECT value FROM settings WHERE key = 'database_migrated_from'"
                ).fetchone()
            )

    def test_database_location_migration_refuses_unmarked_existing_target(self) -> None:
        source = Path(self.temp_dir.name) / "old.sqlite3"
        destination = Path(self.temp_dir.name) / "existing.sqlite3"
        Database(source)
        Database(destination)

        with self.assertRaises(FileExistsError):
            migrate_database_location(source, destination)

    def test_default_database_path_is_next_to_application(self) -> None:
        self.assertEqual(
            default_database_path(),
            Path(__file__).resolve().parents[1] / "diary.sqlite3",
        )

    def test_weekly_statistics_scores_and_goal_completion(self) -> None:
        first_goal_id = self.service.create_goal(
            "周",
            "第50周目标",
            date(2026, 12, 7),
            date(2026, 12, 7),
            date(2026, 12, 13),
            "学习",
            "",
            2,
            10,
            50,
            True,
        )
        second_goal_id = self.service.create_goal(
            "周",
            "同周目标",
            date(2026, 12, 7),
            date(2026, 12, 7),
            date(2026, 12, 13),
            "工作",
            "",
            1,
            0,
            0,
            False,
        )
        self.service.create_goal(
            "周",
            "第49周目标",
            date(2026, 11, 30),
            date(2026, 11, 30),
            date(2026, 12, 6),
            "学习",
            "",
            1,
            1,
            0,
            False,
        )
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE goals SET accumulated_hours = 3.5 WHERE id = ?",
                (first_goal_id,),
            )
            connection.execute(
                "UPDATE goals SET accumulated_hours = 1.0 WHERE id = ?",
                (second_goal_id,),
            )

        statistics = self.service.weekly_statistics("2026-W50", "2026-W50")
        self.assertEqual(statistics["start_week"]["label"], "2026-W50")
        week = statistics["weeks"][0]
        self.assertEqual(week["start_date"], "2026-12-07")
        self.assertEqual(week["end_date"], "2026-12-13")
        self.assertEqual(week["goal_count"], 2)
        self.assertEqual(week["completed_count"], 1)
        self.assertAlmostEqual(week["score"], 13.5)
        self.assertEqual(
            {goal["title"] for goal in week["goals"]},
            {"第50周目标", "同周目标"},
        )

        ranged = self.service.weekly_statistics("2026-W49", "2026-W50")
        self.assertEqual(
            [item["label"] for item in ranged["weeks"]],
            ["2026-W49", "2026-W50"],
        )
        self.assertAlmostEqual(ranged["weeks"][0]["score"], -1.0)
        self.assertAlmostEqual(ranged["weeks"][1]["score"], 13.5)

        cross_year = self.service.weekly_statistics("2025-W52", "2026-W01")
        self.assertEqual(
            [item["label"] for item in cross_year["weeks"]],
            ["2025-W52", "2026-W01"],
        )

        rows = self.service.weekly_export_rows("2026-W49", "2026-W50")
        self.assertEqual(rows[0][0], "周次")
        titles = [row[3] for row in rows[1:]]
        self.assertIn("第50周目标", titles)
        self.assertIn("同周目标", titles)
        self.assertIn("未完成", [row[6] for row in rows[1:]])
        self.assertIn("已完成", [row[6] for row in rows[1:]])

    def test_weekly_statistics_rejects_invalid_or_too_wide_weeks(self) -> None:
        with self.assertRaises(ValueError):
            self.service.weekly_statistics("2026-W60", "2026-W60")
        with self.assertRaises(ValueError):
            self.service.weekly_statistics("2026-W50", "2026-W49")
        with self.assertRaises(ValueError):
            self.service.weekly_statistics("2020-W01", "2030-W01")

    def test_health_items_calculate_scores_with_unit_factors(self) -> None:
        run_id = self.service.create_health_item("跑步", "reward", "公里", 5, 3.0)
        water_id = self.service.create_health_item("喝水", "reward", "次", 1, 1.0)
        stay_up_id = self.service.create_health_item("熬夜", "penalty", "分钟", 30, 6.0)
        now = datetime.now().astimezone().replace(microsecond=0)
        self.service.add_health_record(run_id, 10, now.isoformat())
        self.service.add_health_record(water_id, 3, now.isoformat())
        self.service.add_health_record(stay_up_id, 30, now.isoformat())

        items = {item["name"]: item for item in self.service.health_items()}
        self.assertEqual(items["跑步"]["unit_factor"], 5.0)
        self.assertEqual(items["跑步"]["unit_label"], "公里")
        self.assertAlmostEqual(items["跑步"]["unit_points"], 3.0)

        daily = self.service.health_daily(now.date())
        self.assertAlmostEqual(daily["reward_points"], 9.0)
        self.assertAlmostEqual(daily["penalty_points"], -6.0)
        self.assertAlmostEqual(daily["score"], 3.0)
        self.assertEqual(daily["record_count"], 3)
        item_summary = {item["name"]: item for item in daily["items"]}
        self.assertAlmostEqual(item_summary["跑步"]["points"], 6.0)
        self.assertAlmostEqual(item_summary["熬夜"]["points"], -6.0)

    def test_health_item_edits_keep_history_and_lock_units(self) -> None:
        item_id = self.service.create_health_item("跑步", "reward", "公里", 5, 3.0)
        now = datetime.now().astimezone().replace(microsecond=0)
        self.service.add_health_record(item_id, 10, now.isoformat())
        daily_before = self.service.health_daily(now.date())
        self.assertAlmostEqual(daily_before["score"], 6.0)

        self.service.update_health_item(item_id, unit_points=6.0)
        daily_after = self.service.health_daily(now.date())
        self.assertAlmostEqual(daily_after["score"], 6.0)

        self.service.add_health_record(item_id, 5, now.isoformat())
        self.assertAlmostEqual(
            self.service.health_daily(now.date())["score"], 12.0
        )
        with self.assertRaises(ValueError):
            self.service.update_health_item(item_id, unit_amount=10)
        with self.assertRaises(ValueError):
            self.service.update_health_item(item_id, kind="penalty")

        self.service.archive_health_item(item_id)
        with self.assertRaises(ValueError):
            self.service.add_health_record(item_id, 5, now.isoformat())
        self.service.archive_health_item(item_id, archived=False)
        with self.assertRaises(ValueError):
            self.service.delete_health_item(item_id)

    def test_health_record_can_be_edited_and_deleted(self) -> None:
        item_id = self.service.create_health_item("跑步", "reward", "公里", 5, 3.0)
        now = datetime.now().astimezone().replace(microsecond=0)
        record_id = self.service.add_health_record(item_id, 5, now.isoformat())
        self.assertAlmostEqual(
            self.service.health_daily(now.date())["score"], 3.0
        )
        self.service.update_health_record(record_id, quantity=10)
        self.assertAlmostEqual(
            self.service.health_daily(now.date())["score"], 6.0
        )
        self.service.delete_health_record(record_id)
        self.assertAlmostEqual(
            self.service.health_daily(now.date())["score"], 0.0
        )

    def test_health_validation_rejects_bad_units_and_quantities(self) -> None:
        with self.assertRaises(ValueError):
            self.service.create_health_item("跑步", "reward", "公里", 0, 3.0)
        with self.assertRaises(ValueError):
            self.service.create_health_item("跑步", "reward", "", 1, 3.0)
        item_id = self.service.create_health_item("喝水", "reward", "次", 1, 1.0)
        with self.assertRaises(ValueError):
            self.service.add_health_record(item_id, 0)
        future = datetime.now().astimezone() + timedelta(days=1)
        with self.assertRaises(ValueError):
            self.service.add_health_record(
                item_id, 1, future.isoformat(timespec="seconds")
            )

    def test_health_weekly_and_report_sheets(self) -> None:
        item_id = self.service.create_health_item("跑步", "reward", "公里", 5, 3.0)
        moment = datetime(2026, 12, 7, 9, 0, tzinfo=datetime.now().astimezone().tzinfo)
        self.service.add_health_record(item_id, 10, moment.isoformat())
        self.service.add_health_record(
            item_id, 5, (moment + timedelta(days=1)).isoformat()
        )

        weekly = self.service.health_weekly("2026-W50", "2026-W50")
        week = weekly["weeks"][0]
        self.assertEqual(week["start_date"], "2026-12-07")
        self.assertEqual(week["end_date"], "2026-12-13")
        self.assertAlmostEqual(week["score"], 9.0)
        self.assertEqual(week["record_count"], 2)
        self.assertEqual(len(week["days"]), 7)
        self.assertAlmostEqual(week["days"][0]["score"], 6.0)
        self.assertAlmostEqual(week["days"][1]["score"], 3.0)

        sheets = self.service.health_report_sheets(
            date(2026, 12, 7), date(2026, 12, 13)
        )
        names = [name for name, _rows in sheets]
        self.assertEqual(names, ["概览", "每日分数", "每周分数", "项目", "记录明细"])
        record_rows = sheets[-1][1]
        self.assertEqual(record_rows[0][0], "时间")
        self.assertTrue(any(row[1] == "跑步" for row in record_rows[1:]))

    # -- 统计页流水账 -----------------------------------------------------
    def _reset_timeline_segments(self) -> None:
        with self.database.connect() as connection:
            connection.execute("DELETE FROM logs")
            connection.execute("DELETE FROM state_segments")

    def _insert_segment(
        self,
        segment_id: str,
        status: str,
        started_at: str,
        ended_at: str | None,
        rest_category: str | None = None,
        rest_item: str | None = None,
        task_id: str | None = None,
    ) -> None:
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO state_segments(
                    id, status, started_at, ended_at, task_id,
                    rest_category, rest_item
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    segment_id,
                    status,
                    started_at,
                    ended_at,
                    task_id,
                    rest_category,
                    rest_item,
                ),
            )

    def _insert_history_segments(self) -> None:
        self._reset_timeline_segments()
        self._insert_segment(
            "s1",
            "SCHEDULE",
            "2026-11-19T23:00:00+08:00",
            "2026-11-20T07:30:00+08:00",
        )
        self._insert_segment(
            "s2",
            "BIOLOGICAL",
            "2026-11-20T07:30:00+08:00",
            "2026-11-20T08:05:00+08:00",
            "生理起居",
            "睡",
        )
        self._insert_segment(
            "s3",
            "CONSUMER",
            "2026-11-20T08:05:00+08:00",
            "2026-11-20T09:00:00+08:00",
            "消费者",
            "看书",
        )
        self._insert_segment(
            "s4",
            "SCHEDULE",
            "2026-11-20T09:00:00+08:00",
            "2026-11-20T12:00:00+08:00",
        )

    def test_timeline_returns_clipped_segments_and_editable_boundaries(self) -> None:
        self._insert_history_segments()

        timeline = self.service.timeline(date(2026, 11, 20), 480)

        self.assertEqual(
            [item["id"] for item in timeline["segments"]],
            ["s1", "s2", "s3", "s4"],
        )
        self.assertTrue(timeline["segments"][0]["start_clipped"])
        self.assertEqual(timeline["segments"][0]["seconds"], 27000)
        self.assertEqual(timeline["segments"][1]["title"], "睡")
        self.assertEqual(timeline["segments"][1]["detail"], "生理起居")
        self.assertEqual(timeline["segments"][2]["title"], "看书")
        self.assertEqual(timeline["totals_seconds"]["SCHEDULE"], 37800)
        self.assertEqual(timeline["totals_seconds"]["BIOLOGICAL"], 2100)
        self.assertEqual(timeline["totals_seconds"]["CONSUMER"], 3300)
        boundaries = timeline["boundaries"]
        self.assertEqual(len(boundaries), 3)
        first = boundaries[0]
        self.assertEqual((first["before_id"], first["after_id"]), ("s1", "s2"))
        self.assertTrue(first["editable"])
        self.assertEqual(first["at"], "2026-11-20T07:30:00+08:00")
        self.assertEqual(first["min_at"], "2026-11-20T00:00:01+08:00")
        self.assertEqual(first["max_at"], "2026-11-20T08:04:59+08:00")

    def test_adjust_segment_boundary_updates_both_sides(self) -> None:
        self._insert_history_segments()

        timeline = self.service.adjust_segment_boundary(
            "s2", "s3", "2026-11-20T08:30:00+08:00", 480
        )

        by_id = {item["id"]: item for item in timeline["segments"]}
        self.assertEqual(by_id["s2"]["end"], "2026-11-20T08:30:00+08:00")
        self.assertEqual(by_id["s3"]["start"], "2026-11-20T08:30:00+08:00")
        self.assertEqual(by_id["s2"]["seconds"], 3600)
        self.assertEqual(by_id["s3"]["seconds"], 1800)
        self.assertEqual(timeline["totals_seconds"]["BIOLOGICAL"], 3600)
        self.assertEqual(timeline["totals_seconds"]["CONSUMER"], 1800)

    def test_adjust_segment_boundary_rejects_invalid_ranges(self) -> None:
        self._insert_history_segments()

        with self.assertRaises(ValueError):
            self.service.adjust_segment_boundary(
                "s2", "s3", "2026-11-20T09:00:00+08:00", 480
            )
        with self.assertRaises(RuntimeError):
            self.service.adjust_segment_boundary(
                "s1", "s3", "2026-11-20T08:00:00+08:00", 480
            )
        with self.assertRaises(ValueError):
            self.service.adjust_segment_boundary(
                "s2", "s3", "2027-01-01T08:00:00+08:00", 480
            )

    def test_adjust_boundary_syncs_task_goal_and_logs(self) -> None:
        self._reset_timeline_segments()
        goal_id = self.service.create_goal(
            "周",
            "写周报",
            date(2026, 11, 16),
            date(2026, 11, 16),
            date(2026, 11, 22),
            "工作",
            "",
            10,
            50,
            0,
            False,
        )
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE goals SET accumulated_hours = 1.0 WHERE id = ?",
                (goal_id,),
            )
            connection.execute(
                """
                INSERT INTO tasks(
                    id, name, description, plan, completion_notes,
                    is_completed, estimated_minutes, started_at, ended_at,
                    actual_seconds, saved, goal_id
                ) VALUES (?, ?, '', '', '', 0, NULL, ?, ?, 3600, 1, ?)
                """,
                (
                    "task-1",
                    "写周报",
                    "2026-11-20T10:00:00+08:00",
                    "2026-11-20T11:00:00+08:00",
                    goal_id,
                ),
            )
            connection.executemany(
                "INSERT INTO state_segments(id, status, started_at, ended_at) "
                "VALUES (?, ?, ?, ?)",
                [
                    (
                        "s1",
                        "SCHEDULE",
                        "2026-11-20T09:00:00+08:00",
                        "2026-11-20T10:00:00+08:00",
                    ),
                    (
                        "s3",
                        "SCHEDULE",
                        "2026-11-20T11:00:00+08:00",
                        "2026-11-20T12:00:00+08:00",
                    ),
                ],
            )
            connection.execute(
                """
                INSERT INTO state_segments(id, status, started_at, ended_at, task_id)
                VALUES ('task-seg', 'EXECUTE', '2026-11-20T10:00:00+08:00',
                        '2026-11-20T11:00:00+08:00', 'task-1')
                """
            )
            connection.executemany(
                """
                INSERT INTO logs(
                    id, occurred_at, sequence, type, status, content,
                    execution_duration_seconds, state_segment_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        "log-start",
                        "2026-11-20T10:00:00+08:00",
                        1,
                        "START_EXECUTE",
                        "EXECUTE",
                        "开始执行任务：写周报",
                        3600,
                        "task-seg",
                    ),
                    (
                        "log-end",
                        "2026-11-20T11:00:00+08:00",
                        2,
                        "END_EXECUTE",
                        "EXECUTE",
                        "结束任务：写周报 (执行时间：01:00)\n"
                        "完成情况：未填写\n任务已完成：否",
                        3600,
                        "task-seg",
                    ),
                    (
                        "log-s3",
                        "2026-11-20T11:00:00+08:00",
                        3,
                        "START_SCHEDULE",
                        "SCHEDULE",
                        "开始调度",
                        None,
                        "s3",
                    ),
                ],
            )

        self.service.adjust_segment_boundary(
            "task-seg", "s3", "2026-11-20T11:30:00+08:00", 480
        )
        with self.database.connect() as connection:
            task = connection.execute(
                "SELECT started_at, ended_at, actual_seconds FROM tasks "
                "WHERE id = 'task-1'"
            ).fetchone()
            goal = connection.execute(
                "SELECT accumulated_hours FROM goals WHERE id = ?", (goal_id,)
            ).fetchone()
            end_log = connection.execute(
                "SELECT occurred_at, content, execution_duration_seconds "
                "FROM logs WHERE id = 'log-end'"
            ).fetchone()
            start_log = connection.execute(
                "SELECT execution_duration_seconds FROM logs "
                "WHERE id = 'log-start'"
            ).fetchone()
            schedule_log = connection.execute(
                "SELECT occurred_at, execution_duration_seconds FROM logs "
                "WHERE id = 'log-s3'"
            ).fetchone()
        self.assertEqual(task["actual_seconds"], 5400)
        self.assertEqual(task["ended_at"], "2026-11-20T11:30:00+08:00")
        self.assertAlmostEqual(goal["accumulated_hours"], 1.5)
        self.assertEqual(end_log["occurred_at"], "2026-11-20T11:30:00+08:00")
        self.assertIn("执行时间：01:30", end_log["content"])
        self.assertEqual(end_log["execution_duration_seconds"], 5400)
        self.assertEqual(start_log["execution_duration_seconds"], 5400)
        self.assertEqual(schedule_log["occurred_at"], "2026-11-20T11:30:00+08:00")
        self.assertEqual(schedule_log["execution_duration_seconds"], 1800)

        self.service.adjust_segment_boundary(
            "s1", "task-seg", "2026-11-20T10:15:00+08:00", 480
        )
        with self.database.connect() as connection:
            task = connection.execute(
                "SELECT started_at, actual_seconds FROM tasks WHERE id = 'task-1'"
            ).fetchone()
            goal = connection.execute(
                "SELECT accumulated_hours FROM goals WHERE id = ?", (goal_id,)
            ).fetchone()
            start_log = connection.execute(
                "SELECT occurred_at FROM logs WHERE id = 'log-start'"
            ).fetchone()
            end_log = connection.execute(
                "SELECT content FROM logs WHERE id = 'log-end'"
            ).fetchone()
        self.assertEqual(task["started_at"], "2026-11-20T10:15:00+08:00")
        self.assertEqual(task["actual_seconds"], 4500)
        self.assertAlmostEqual(goal["accumulated_hours"], 1.25)
        self.assertEqual(start_log["occurred_at"], "2026-11-20T10:15:00+08:00")
        self.assertIn("执行时间：01:15", end_log["content"])

    def test_timeline_keeps_handles_next_to_short_segments(self) -> None:
        self._reset_timeline_segments()
        self._insert_segment(
            "short-before",
            "SCHEDULE",
            "2026-11-20T09:00:00+08:00",
            "2026-11-20T09:00:10+08:00",
        )
        self._insert_segment(
            "task",
            "EXECUTE",
            "2026-11-20T09:00:10+08:00",
            "2026-11-20T09:30:10+08:00",
        )
        self._insert_segment(
            "short-after",
            "SCHEDULE",
            "2026-11-20T09:30:10+08:00",
            "2026-11-20T09:30:16+08:00",
        )
        self._insert_segment(
            "tail",
            "SCHEDULE",
            "2026-11-20T09:30:16+08:00",
            "2026-11-20T10:00:00+08:00",
        )

        timeline = self.service.timeline(date(2026, 11, 20), 480)
        boundaries = {
            (item["before_id"], item["after_id"]): item
            for item in timeline["boundaries"]
        }
        start = boundaries[("short-before", "task")]
        end = boundaries[("task", "short-after")]
        self.assertTrue(start["editable"])
        self.assertTrue(end["editable"])
        self.assertEqual(start["min_at"], "2026-11-20T09:00:01+08:00")
        self.assertEqual(end["max_at"], "2026-11-20T09:30:15+08:00")

        adjusted = self.service.adjust_segment_boundary(
            "task", "short-after", "2026-11-20T09:30:13+08:00", 480
        )
        by_id = {item["id"]: item for item in adjusted["segments"]}
        self.assertEqual(by_id["task"]["seconds"], 1803)
        self.assertEqual(by_id["short-after"]["seconds"], 3)

    def test_adjust_active_segment_start_moves_live_boundary(self) -> None:
        self._reset_timeline_segments()
        anchor = datetime.now().astimezone().replace(second=0, microsecond=0)
        previous_end = anchor - timedelta(hours=2)
        active_start = previous_end
        self._insert_segment(
            "prev",
            "SCHEDULE",
            (previous_end - timedelta(hours=1)).isoformat(timespec="seconds"),
            previous_end.isoformat(timespec="seconds"),
        )
        self._insert_segment(
            "active",
            "BIOLOGICAL",
            active_start.isoformat(timespec="seconds"),
            None,
            "生理起居",
            "睡",
        )
        timeline = self.service.timeline(anchor.date(), None)
        self.assertTrue(timeline["segments"][-1]["active"])
        self.assertIsNone(timeline["segments"][-1]["end"])
        boundary = next(
            item
            for item in timeline["boundaries"]
            if item["before_id"] == "prev" and item["after_id"] == "active"
        )
        self.assertTrue(boundary["editable"])

        new_start = active_start + timedelta(minutes=30)
        adjusted = self.service.adjust_segment_boundary(
            "prev", "active", new_start.isoformat(timespec="seconds"), None
        )
        self.assertEqual(
            adjusted["segments"][0]["end"],
            new_start.isoformat(timespec="seconds"),
        )
        self.assertEqual(
            adjusted["segments"][-1]["start"],
            new_start.isoformat(timespec="seconds"),
        )
        self.assertTrue(adjusted["segments"][-1]["active"])


if __name__ == "__main__":
    unittest.main()
