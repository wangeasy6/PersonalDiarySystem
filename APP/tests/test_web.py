from __future__ import annotations

import io
import json
import tempfile
import unittest
import zipfile
from datetime import date, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from diary.database import Database
from diary.service import DiaryService
from diary.web import StatisticsServer


class StatisticsServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.service = DiaryService(Database(Path(self.temp_dir.name) / "web.sqlite3"))
        self.server = StatisticsServer(self.service)
        self.url = self.server.start()

    def tearDown(self) -> None:
        self.server.stop()
        self.temp_dir.cleanup()

    def test_statistics_page_and_api_are_available_on_loopback(self) -> None:
        with urlopen(self.url, timeout=3) as response:
            page = response.read().decode("utf-8")
            self.assertEqual(response.status, 200)
            self.assertIn("个人管理系统", page)
            self.assertIn("单日查询", page)
            self.assertIn("起止日期查询", page)
            self.assertIn("单周查询", page)
            self.assertIn("起止周查询", page)
            self.assertIn("weekly-export", page)
            self.assertIn("week-start-year", page)
            self.assertIn("weekly-chart-section", page)
            self.assertIn("api/weekly", page)
            self.assertIn("health-export", page)
            self.assertIn("health-section", page)
            self.assertIn("api/health", page)
            self.assertIn("weekly-chart", page)
            self.assertIn("每周分数", page)
            self.assertIn("daily-grid", page)
            self.assertIn("overflow-x", page)
            self.assertIn("day-chart", page)
            self.assertIn("wheelNavigating", page)
            self.assertIn("tz_offset", page)
            self.assertIn("timeline-overlay", page)
            self.assertIn("api/timeline", page)
            self.assertIn("timeline-handle", page)

        day = date.today().isoformat()
        with urlopen(f"{self.url}api/stats?{urlencode({'start': day, 'end': day, 'tz_offset': 480})}", timeout=3) as response:
            data = json.loads(response.read())
        self.assertIn("SCHEDULE", data["totals_seconds"])
        self.assertIn("EXECUTE", data["totals_seconds"])
        self.assertIn("BIOLOGICAL", data["totals_seconds"])
        self.assertIn("CONSUMER", data["totals_seconds"])
        self.assertNotIn("REST", data["totals_seconds"])
        self.assertEqual(data["start_date"], day)

    def test_date_range_query_includes_each_day(self) -> None:
        today = date.today()
        yesterday = date.fromordinal(today.toordinal() - 1)
        url = f"{self.url}api/stats?{urlencode({'start': yesterday.isoformat(), 'end': today.isoformat()})}"
        with urlopen(url, timeout=3) as response:
            data = json.loads(response.read())
        dates = [row["date"] for row in data["daily"]]
        self.assertIn(yesterday.isoformat(), dates)
        self.assertIn(today.isoformat(), dates)

    def test_reversed_date_range_returns_client_error(self) -> None:
        today = date.today()
        yesterday = date.fromordinal(today.toordinal() - 1)
        url = f"{self.url}api/stats?{urlencode({'start': today.isoformat(), 'end': yesterday.isoformat()})}"
        with self.assertRaises(HTTPError) as error:
            urlopen(url, timeout=3)
        self.assertEqual(error.exception.code, 400)

    def _prepare_timeline_segments(self) -> None:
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
                    (
                        "s3",
                        "SCHEDULE",
                        "2026-11-20T10:00:00+08:00",
                        "2026-11-20T11:00:00+08:00",
                    ),
                ],
            )

    def _put_boundary(self, payload: dict) -> tuple[int, dict]:
        request = Request(
            f"{self.url}api/timeline/boundary",
            data=json.dumps(payload).encode("utf-8"),
            method="PUT",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=3) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_timeline_api_returns_segments_and_formats(self) -> None:
        self._prepare_timeline_segments()
        url = f"{self.url}api/timeline?{urlencode({'date': '2026-11-20', 'tz_offset': 480})}"
        with urlopen(url, timeout=3) as response:
            timeline = json.loads(response.read())
        self.assertEqual(
            [item["id"] for item in timeline["segments"]], ["s1", "s2", "s3"]
        )
        self.assertEqual(timeline["segments"][0]["start"], "2026-11-20T08:00:00+08:00")
        self.assertEqual(timeline["boundaries"][0]["at"], "2026-11-20T09:00:00+08:00")
        self.assertTrue(timeline["boundaries"][0]["editable"])

    def test_timeline_boundary_api_updates_segments(self) -> None:
        self._prepare_timeline_segments()
        status, result = self._put_boundary(
            {
                "before_id": "s1",
                "after_id": "s2",
                "at": "2026-11-20T09:30:00+08:00",
                "tz_offset": 480,
            }
        )
        self.assertEqual(status, 200)
        segments = {item["id"]: item for item in result["timeline"]["segments"]}
        self.assertEqual(segments["s1"]["seconds"], 5400)
        self.assertEqual(segments["s2"]["seconds"], 1800)
        self.assertEqual(segments["s2"]["start"], "2026-11-20T09:30:00+08:00")

    def test_timeline_boundary_api_rejects_short_and_conflicting_changes(self) -> None:
        self._prepare_timeline_segments()
        status, _ = self._put_boundary(
            {
                "before_id": "s1",
                "after_id": "s2",
                "at": "2026-11-20T10:00:00+08:00",
                "tz_offset": 480,
            }
        )
        self.assertEqual(status, 400)
        status, _ = self._put_boundary(
            {
                "before_id": "s1",
                "after_id": "s3",
                "at": "2026-11-20T09:30:00+08:00",
                "tz_offset": 480,
            }
        )
        self.assertEqual(status, 409)


    def test_weekly_api_returns_scores_and_goal_completion(self) -> None:
        goal_id = self.service.create_goal(
            "周",
            "第50周目标",
            date(2026, 12, 7),
            date(2026, 12, 7),
            date(2026, 12, 13),
            "学习",
            "",
            1,
            10,
            50,
            True,
        )
        with self.service.database.connect() as connection:
            connection.execute(
                "UPDATE goals SET accumulated_hours = 2.5 WHERE id = ?",
                (goal_id,),
            )
        url = f"{self.url}api/weekly?{urlencode({'start': '2026-W50', 'end': '2026-W50'})}"
        with urlopen(url, timeout=3) as response:
            data = json.loads(response.read())
        self.assertEqual(data["start_week"]["label"], "2026-W50")
        week = data["weeks"][0]
        self.assertEqual(week["goal_count"], 1)
        self.assertAlmostEqual(week["score"], 12.5)
        self.assertEqual(week["goals"][0]["title"], "第50周目标")
        self.assertTrue(week["goals"][0]["is_completed"])

    def test_weekly_export_returns_excel_workbook(self) -> None:
        self.service.create_goal(
            "周",
            "导出目标",
            date(2026, 12, 7),
            date(2026, 12, 7),
            date(2026, 12, 13),
            "学习",
            "",
            1,
            5,
            0,
            False,
        )
        url = f"{self.url}api/weekly/export?{urlencode({'start': '2026-W50', 'end': '2026-W50'})}"
        with urlopen(url, timeout=3) as response:
            self.assertEqual(response.status, 200)
            self.assertIn(
                "spreadsheetml", response.headers.get("Content-Type", "")
            )
            payload = response.read()
        self.assertTrue(payload.startswith(b"PK"))
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            names = set(archive.namelist())
            self.assertIn("[Content_Types].xml", names)
            for name in (
                "[Content_Types].xml",
                "xl/workbook.xml",
                "xl/worksheets/sheet1.xml",
            ):
                ElementTree.fromstring(archive.read(name))
            sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
        self.assertIn("导出目标", sheet)
        self.assertIn("未完成", sheet)

    def test_weekly_query_rejects_reversed_weeks(self) -> None:
        url = f"{self.url}api/weekly?{urlencode({'start': '2026-W50', 'end': '2026-W49'})}"
        with self.assertRaises(HTTPError) as error:
            urlopen(url, timeout=3)
        self.assertEqual(error.exception.code, 400)

    def _request_json(
        self, method: str, path: str, payload: dict | None = None
    ) -> tuple[int, dict]:
        data = (
            json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if payload is not None
            else None
        )
        request = Request(
            self.url + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=3) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_health_api_creates_records_and_returns_daily_summary(self) -> None:
        status, created = self._request_json(
            "POST",
            "api/health/items",
            {
                "name": "跑步",
                "kind": "reward",
                "unit": "公里",
                "unit_amount": 5,
                "unit_points": 3,
                "note": "",
                "sort_order": 0,
            },
        )
        self.assertEqual(status, 200)
        item_id = created["id"]
        status, items = self._request_json("GET", "api/health/items")
        self.assertEqual(status, 200)
        self.assertEqual(items["items"][0]["unit_factor"], 5)

        now = datetime.now().astimezone().replace(microsecond=0)
        status, created_record = self._request_json(
            "POST",
            "api/health/records",
            {
                "item_id": item_id,
                "quantity": 10,
                "occurred_at": now.isoformat(timespec="seconds"),
                "note": "晨跑",
            },
        )
        self.assertEqual(status, 200)
        day = now.date().isoformat()
        status, daily = self._request_json(
            "GET", f"api/health/daily?date={day}&tz_offset=480"
        )
        self.assertEqual(status, 200)
        self.assertAlmostEqual(daily["score"], 6.0)
        self.assertEqual(daily["records"][0]["item_name"], "跑步")

        status, _ = self._request_json(
            "DELETE", f"api/health/records/{created_record['id']}"
        )
        self.assertEqual(status, 200)

    def test_health_report_exports_multi_sheet_workbook(self) -> None:
        self.service.create_health_item("跑步", "reward", "公里", 5, 3.0)
        url = f"{self.url}api/health/report?{urlencode({'start': '2026-12-07', 'end': '2026-12-13', 'tz_offset': 480})}"
        with urlopen(url, timeout=3) as response:
            self.assertIn(
                "spreadsheetml", response.headers.get("Content-Type", "")
            )
            payload = response.read()
        self.assertTrue(payload.startswith(b"PK"))
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            names = set(archive.namelist())
            self.assertIn("xl/worksheets/sheet5.xml", names)
            workbook = archive.read("xl/workbook.xml").decode("utf-8")
            sheet = archive.read("xl/worksheets/sheet5.xml").decode("utf-8")
        self.assertIn("记录明细", workbook)
        self.assertIn("时间", sheet)


if __name__ == "__main__":
    unittest.main()
