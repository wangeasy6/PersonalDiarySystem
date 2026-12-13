from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PySide6.QtWidgets import QApplication, QLabel

APP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = APP_ROOT.parent
for root in (APP_ROOT, REPO_ROOT):
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

from Linux.diary.database import Database
from Linux.diary.server import DiaryServer
from Linux.diary.service import DiaryService
from diary.remote import ApiDiaryService
from diary.window import MainWindow


class DiaryServerApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.service = DiaryService(
            Database(Path(self.temp_dir.name) / "server.sqlite3")
        )
        self.server = DiaryServer(self.service, host="127.0.0.1", port=0)
        self.base = self.server.start()

    def tearDown(self) -> None:
        self.server.stop()
        self.temp_dir.cleanup()

    def request(
        self, method: str, path: str, payload: dict | None = None
    ) -> tuple[int, object]:
        data = (
            json.dumps(payload).encode("utf-8")
            if payload is not None
            else None
        )
        request = Request(
            self.base + path.lstrip("/"),
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, json.loads(
                    response.read().decode("utf-8")
                )
        except HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def test_state_and_transition_api(self) -> None:
        status, state = self.request("GET", "api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["status"], "SCHEDULE")

        status, _ = self.request(
            "POST",
            "api/transitions",
            {"target": "BIOLOGICAL", "rest_item": "睡"},
        )
        self.assertEqual(status, 200)
        _, state = self.request("GET", "api/state")
        self.assertEqual(state["status"], "BIOLOGICAL")
        self.assertEqual(state["rest_item"], "睡")

        status, body = self.request(
            "POST", "api/transitions", {"target": "NOT_A_STATUS"}
        )
        self.assertEqual(status, 400)
        self.assertIn("无效", body["error"])

    def test_task_and_completion_api(self) -> None:
        status, _ = self.request(
            "POST", "api/tasks", {"name": "手机任务", "estimated_minutes": 30}
        )
        self.assertEqual(status, 200)
        _, state = self.request("GET", "api/state")
        self.assertEqual(state["status"], "EXECUTE")
        self.assertEqual(state["task_name"], "手机任务")
        task_id = state["task_id"]

        status, _ = self.request(
            "PATCH",
            f"api/tasks/{task_id}/completion",
            {"completion_notes": "已完成一半"},
        )
        self.assertEqual(status, 200)
        status, _ = self.request(
            "PATCH",
            f"api/tasks/{task_id}/completed",
            {"is_completed": True},
        )
        self.assertEqual(status, 200)
        status, _ = self.request(
            "POST",
            "api/transitions",
            {"target": "SCHEDULE", "completion_notes": "已完成一半"},
        )
        self.assertEqual(status, 200)
        logs = self.service.logs(date.today(), date.today())
        self.assertTrue(any(log["type"] == "END_EXECUTE" for log in logs))

    def test_goal_api_and_archive(self) -> None:
        today = date.today()
        payload = {
            "period": "周",
            "title": "远程目标",
            "created_date": today.isoformat(),
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
            "category": "个人",
            "details": "",
            "estimated_hours": 2,
            "reward_score": 10,
            "progress": 0,
            "is_completed": False,
        }
        status, body = self.request("POST", "api/goals", payload)
        self.assertEqual(status, 200)
        goal_id = body["id"]

        _, goals = self.request("GET", "api/goals")
        self.assertEqual([goal["id"] for goal in goals], [goal_id])

        updated = dict(payload)
        updated.update({"progress": 50, "is_completed": True})
        status, _ = self.request("PUT", f"api/goals/{goal_id}", updated)
        self.assertEqual(status, 200)
        _, goals = self.request("GET", "api/goals")
        self.assertEqual(goals[0]["progress"], 50)

        ended = dict(payload)
        ended.update(
            {
                "title": "已结束目标",
                "start_date": (today - timedelta(days=6)).isoformat(),
                "end_date": (today - timedelta(days=1)).isoformat(),
            }
        )
        status, body = self.request("POST", "api/goals", ended)
        self.assertEqual(status, 200)
        ended_id = body["id"]
        _, goals = self.request("GET", "api/goals")
        self.assertEqual([goal["id"] for goal in goals], [goal_id])
        _, goals = self.request("GET", "api/goals?include_archived=1")
        self.assertEqual(
            {goal["id"] for goal in goals}, {goal_id, ended_id}
        )

        status, _ = self.request("DELETE", f"api/goals/{ended_id}")
        self.assertEqual(status, 200)
        _, goals = self.request("GET", "api/goals?include_archived=1")
        self.assertEqual([goal["id"] for goal in goals], [goal_id])

    def test_pages_and_stats(self) -> None:
        with urlopen(self.base, timeout=5) as response:
            page = response.read().decode("utf-8")
        self.assertIn("个人管理系统", page)
        self.assertIn("开始调度", page)
        self.assertIn("查看统计", page)
        self.assertIn("本周目标", page)
        self.assertIn("健康", page)
        self.assertIn("health-add", page)
        with urlopen(self.base + "stats", timeout=5) as response:
            stats_page = response.read().decode("utf-8")
        self.assertIn("统计", stats_page)
        today = date.today().isoformat()
        status, stats = self.request(
            "GET", f"api/stats?start={today}&end={today}&tz_offset=480"
        )
        self.assertEqual(status, 200)
        self.assertIn("totals_seconds", stats)

    def test_timeline_api_returns_and_updates_history(self) -> None:
        with self.service.database.connect() as connection:
            connection.execute("DELETE FROM logs")
            connection.execute("DELETE FROM state_segments")
            connection.executemany(
                "INSERT INTO state_segments(id, status, started_at, ended_at) "
                "VALUES (?, ?, ?, ?)",
                [
                    (
                        "s1",
                        "SCHEDULE",
                        "2026-11-20T08:00:00+08:00",
                        "2026-11-20T09:00:00+08:00",
                    ),
                    (
                        "s2",
                        "SCHEDULE",
                        "2026-11-20T09:00:00+08:00",
                        "2026-11-20T10:00:00+08:00",
                    ),
                ],
            )
        status, timeline = self.request(
            "GET", "api/timeline?date=2026-11-20&tz_offset=480"
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            [item["id"] for item in timeline["segments"]], ["s1", "s2"]
        )
        status, result = self.request(
            "PUT",
            "api/timeline/boundary",
            {
                "before_id": "s1",
                "after_id": "s2",
                "at": "2026-11-20T09:30:00+08:00",
                "tz_offset": 480,
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["timeline"]["segments"][0]["seconds"], 5400)
        self.assertEqual(result["timeline"]["segments"][1]["seconds"], 1800)

    def test_weekly_api_returns_week_scores(self) -> None:
        self.service.create_goal(
            "周",
            "远程周目标",
            date(2026, 12, 7),
            date(2026, 12, 7),
            date(2026, 12, 13),
            "个人",
            "",
            1,
            5,
            0,
            False,
        )
        status, data = self.request(
            "GET", "api/weekly?start=2026-W50&end=2026-W50"
        )
        self.assertEqual(status, 200)
        self.assertEqual(data["start_week"]["label"], "2026-W50")
        self.assertEqual(data["weeks"][0]["goals"][0]["title"], "远程周目标")
        status, _ = self.request(
            "GET", "api/weekly?start=2026-W50&end=2026-W49"
        )
        self.assertEqual(status, 400)
        with urlopen(
            self.base + "api/weekly/export?start=2026-W50&end=2026-W50",
            timeout=5,
        ) as response:
            self.assertIn(
                "spreadsheetml", response.headers.get("Content-Type", "")
            )
            payload = response.read()
        self.assertTrue(payload.startswith(b"PK"))

    def test_health_api_round_trip(self) -> None:
        status, created = self.request(
            "POST",
            "api/health/items",
            {
                "name": "跑步",
                "kind": "reward",
                "unit": "公里",
                "unit_amount": 5,
                "unit_points": 3,
            },
        )
        self.assertEqual(status, 200)
        item_id = created["id"]
        status, items = self.request("GET", "api/health/items")
        self.assertEqual(status, 200)
        self.assertEqual(items["items"][0]["unit_factor"], 5)
        now = datetime.now().astimezone().replace(microsecond=0)
        status, record = self.request(
            "POST",
            "api/health/records",
            {
                "item_id": item_id,
                "quantity": 10,
                "occurred_at": now.isoformat(timespec="seconds"),
            },
        )
        self.assertEqual(status, 200)
        day = now.date().isoformat()
        status, daily = self.request(
            "GET", f"api/health/daily?date={day}&tz_offset=480"
        )
        self.assertEqual(status, 200)
        self.assertAlmostEqual(daily["score"], 6.0)
        status, weekly = self.request(
            "GET", "api/health/weekly?start=2026-W50&end=2026-W50"
        )
        self.assertEqual(status, 200)
        self.assertIn("weeks", weekly)
        with urlopen(
            self.base
            + "api/health/report?start=2026-12-07&end=2026-12-13&tz_offset=480",
            timeout=5,
        ) as response:
            self.assertIn(
                "spreadsheetml", response.headers.get("Content-Type", "")
            )
            payload = response.read()
        self.assertTrue(payload.startswith(b"PK"))


class ApiDiaryServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.service = DiaryService(
            Database(Path(self.temp_dir.name) / "remote.sqlite3")
        )
        self.server = DiaryServer(self.service, host="127.0.0.1", port=0)
        self.base = self.server.start()
        self.client = ApiDiaryService(self.base)

    def tearDown(self) -> None:
        self.server.stop()
        self.temp_dir.cleanup()

    def test_remote_client_matches_desktop_surface(self) -> None:
        self.assertEqual(self.client.current_state()["status"], "SCHEDULE")
        self.client.transition("BIOLOGICAL", rest_item="睡")
        self.assertEqual(self.client.current_state()["rest_item"], "睡")
        self.client.transition("SCHEDULE")

        self.client.start_task("远程任务", "描述", "", 15, None)
        state = self.client.current_state()
        self.assertEqual(state["status"], "EXECUTE")
        self.client.update_completion_notes(state["task_id"], "备注")
        self.client.update_task_completed(state["task_id"], True)
        self.client.transition("SCHEDULE", "备注")
        self.assertEqual(self.client.current_state()["status"], "SCHEDULE")
        logs = self.client.logs(date.today(), date.today())
        self.assertTrue(logs)
        timeline = self.client.timeline(date.today(), 480)
        self.assertIn("segments", timeline)
        self.assertIn("boundaries", timeline)
        weekly = self.client.weekly_statistics("2026-W50", "2026-W50")
        self.assertIn("weeks", weekly)

    def test_remote_health_client(self) -> None:
        item_id = self.client.create_health_item(
            "跑步", "reward", "公里", 5, 3.0
        )
        now = datetime.now().astimezone().replace(microsecond=0)
        self.client.add_health_record(item_id, 10, now.isoformat())
        daily = self.client.health_daily(now.date())
        self.assertAlmostEqual(daily["score"], 6.0)
        week = now.date().isocalendar()
        weekly = self.client.health_weekly(
            f"{week[0]}-W{week[1]:02d}", f"{week[0]}-W{week[1]:02d}"
        )
        self.assertIn("weeks", weekly)
        report = self.client.health_report_bytes(now.date(), now.date())
        self.assertTrue(report.startswith(b"PK"))
        self.client.archive_health_item(item_id)
        self.assertEqual(
            [item["name"] for item in self.client.health_items()], []
        )

        today = date.today()
        goal_id = self.client.create_goal(
            "周", "远程目标", today, today, today, "个人", "", 1, 10, 0, False
        )
        self.assertEqual(
            [goal["id"] for goal in self.client.goals()], [goal_id]
        )
        self.client.update_goal(
            goal_id, "周", "远程目标", today, today, today, "个人", "",
            1, 10, 100, True,
        )
        self.assertEqual(self.client.goals()[0]["progress"], 100)
        self.client.delete_goal(goal_id)
        self.assertEqual(self.client.goals(), [])

        self.client.set_settings({"always_on_top": "1"})
        self.assertEqual(self.client.get_setting("always_on_top"), "1")
        self.assertEqual(self.client.rest_items("生理起居")[0], "吃喝")
        self.assertIn("stats", self.client.statistics_url())

        with self.assertRaises(ValueError):
            self.client.transition("NOT_A_STATUS")


class RemoteMainWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.service = DiaryService(
            Database(Path(self.temp_dir.name) / "window.sqlite3")
        )
        self.server = DiaryServer(self.service, host="127.0.0.1", port=0)
        self.base = self.server.start()
        self.client = ApiDiaryService(self.base, timeout=2)
        self.window = MainWindow(self.client, self.base + "stats")

    def tearDown(self) -> None:
        if self.window.connection_dialog is not None:
            self.window.connection_dialog.close()
        self.window.close()
        self.server.stop()
        self.temp_dir.cleanup()

    def test_remote_window_follows_server_state(self) -> None:
        self.assertEqual(self.window.current_status_label.text(), "调度")
        self.client.transition("BIOLOGICAL", rest_item="睡")
        self.window.refresh_remote_state()
        self.assertIn("生理起居", self.window.current_status_label.text())
        self.assertIsNone(self.window.connection_dialog)

    def test_remote_window_shows_remote_mode_indicator(self) -> None:
        mode_text = self.window.findChild(QLabel, "modeText")
        self.assertIsNotNone(mode_text)
        self.assertEqual(mode_text.text(), "远程")
        self.assertIn("远程服务器", self.window.mode_indicator.toolTip())

    def test_remote_window_pops_connection_error_dialog(self) -> None:
        self.server.stop()
        self.window.refresh_remote_state()
        dialog = self.window.connection_dialog
        self.assertIsNotNone(dialog)
        self.assertEqual(dialog.windowTitle(), "服务器连接失败")
        self.assertIn("服务器连接失败，正在重试…", dialog.text())
        self.assertIn("无法连接服务器", dialog.informativeText())
        self.assertTrue(dialog.isVisible())
        self.assertEqual(self.window.remote_timer.interval(), 10000)
        # 同一次断线期间重复轮询不应不断弹出新窗口。
        self.window.refresh_remote_state()
        self.assertIs(self.window.connection_dialog, dialog)

    def test_remote_window_closes_connection_error_dialog_after_recovery(self) -> None:
        state = self.service.current_state()
        with patch.object(
            self.client,
            "current_state",
            side_effect=[RuntimeError("无法连接服务器"), state, state],
        ):
            self.window.refresh_remote_state()
            dialog = self.window.connection_dialog
            self.assertIsNotNone(dialog)
            self.window.refresh_remote_state()
        self.assertIsNone(self.window.connection_dialog)
        self.assertFalse(dialog.isVisible())
        self.assertEqual(self.window.remote_timer.interval(), 2000)
