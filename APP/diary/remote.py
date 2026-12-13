from __future__ import annotations

import json
from datetime import date
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .service import DiaryService


class ApiDiaryService:
    """Diary service backed by the Linux HTTP API, with the same surface."""

    is_remote = True

    def __init__(self, base_url: str, timeout: float = 3.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def statistics_url(self) -> str:
        return f"{self.base_url}/stats"

    # -- transport -----------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        url = self.base_url + path
        if params:
            query = urlencode(
                {key: value for key, value in params.items() if value is not None}
            )
            if query:
                url = f"{url}?{query}"
        body = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
        except HTTPError as error:
            message = self._error_message(error)
            if 400 <= error.code < 500:
                raise ValueError(message) from error
            raise RuntimeError(message) from error
        except (URLError, TimeoutError, OSError) as error:
            raise RuntimeError(
                f"无法连接服务器 {self.base_url}：{error}"
            ) from error
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError as error:
            raise RuntimeError("服务器返回了无法解析的数据") from error

    @staticmethod
    def _error_message(error: HTTPError) -> str:
        try:
            payload = json.loads(error.read().decode("utf-8"))
            return str(payload.get("error") or f"请求失败（{error.code}）")
        except Exception:  # noqa: BLE001
            return f"请求失败（{error.code}）"

    @staticmethod
    def _goal_payload(data: dict[str, Any]) -> dict[str, Any]:
        payload = dict(data)
        for key in ("created_date", "start_date", "end_date"):
            value = payload.get(key)
            if isinstance(value, date):
                payload[key] = value.isoformat()
        return payload

    # -- state ---------------------------------------------------------
    def current_state(self) -> dict[str, Any]:
        return self._request("GET", "/api/state")

    def transition(
        self,
        target: str,
        completion_notes: str | None = None,
        rest_category: str | None = None,
        rest_item: str | None = None,
    ) -> None:
        self._request(
            "POST",
            "/api/transitions",
            {
                "target": target,
                "completion_notes": completion_notes,
                "rest_category": rest_category,
                "rest_item": rest_item,
            },
        )

    # -- tasks ---------------------------------------------------------
    def start_task(
        self,
        name: str,
        description: str = "",
        plan: str = "",
        estimated_minutes: int | None = None,
        goal_id: str | None = None,
    ) -> None:
        self._request(
            "POST",
            "/api/tasks",
            {
                "name": name,
                "description": description,
                "plan": plan,
                "estimated_minutes": estimated_minutes,
                "goal_id": goal_id,
            },
        )

    def update_completion_notes(
        self, task_id: str, completion_notes: str
    ) -> None:
        self._request(
            "PATCH",
            f"/api/tasks/{task_id}/completion",
            {"completion_notes": completion_notes},
        )

    def update_task_completed(self, task_id: str, is_completed: bool) -> None:
        self._request(
            "PATCH",
            f"/api/tasks/{task_id}/completed",
            {"is_completed": is_completed},
        )

    def incomplete_task_names_for_today(self) -> list[str]:
        return self._request("GET", "/api/incomplete-task-names")

    # -- logs ----------------------------------------------------------
    def logs(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int | None = 300,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/api/logs",
            params={
                "start": start_date.isoformat() if start_date else None,
                "end": end_date.isoformat() if end_date else None,
                "limit": limit,
            },
        )

    # -- goals ---------------------------------------------------------
    validate_goal = staticmethod(DiaryService.validate_goal)

    def goals(self, include_archived: bool = False) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/api/goals",
            params={"include_archived": "1" if include_archived else None},
        )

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
        payload = self._goal_payload(
            {
                "period": period,
                "title": title,
                "created_date": created_date,
                "start_date": start_date,
                "end_date": end_date,
                "category": category,
                "details": details,
                "estimated_hours": estimated_hours,
                "reward_score": reward_score,
                "progress": progress,
                "is_completed": is_completed,
                "parent_goal_id": parent_goal_id,
            }
        )
        result = self._request("POST", "/api/goals", payload)
        return str(result["id"])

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
        payload = self._goal_payload(
            {
                "period": period,
                "title": title,
                "created_date": created_date,
                "start_date": start_date,
                "end_date": end_date,
                "category": category,
                "details": details,
                "estimated_hours": estimated_hours,
                "reward_score": reward_score,
                "progress": progress,
                "is_completed": is_completed,
                "parent_goal_id": parent_goal_id,
            }
        )
        self._request("PUT", f"/api/goals/{goal_id}", payload)

    def delete_goal(self, goal_id: str) -> None:
        self._request("DELETE", f"/api/goals/{goal_id}")

    # -- rest / settings / statistics ---------------------------------
    def rest_items(self, category: str) -> list[str]:
        return self._request(
            "GET", "/api/rest-items", params={"category": category}
        )

    def get_setting(self, key: str, default: str = "") -> str:
        result = self._request(
            "GET", "/api/settings", params={"key": key, "default": default}
        )
        return str(result["value"])

    def set_setting(self, key: str, value: str) -> None:
        self.set_settings({key: value})

    def set_settings(self, settings: dict[str, str]) -> None:
        self._request("POST", "/api/settings", {"settings": settings})

    def statistics(
        self,
        start_date: date,
        end_date: date,
        tz_offset_minutes: int | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "start": start_date.isoformat(),
            "end": end_date.isoformat(),
        }
        if tz_offset_minutes is not None:
            params["tz_offset"] = tz_offset_minutes
        return self._request("GET", "/api/stats", params=params)

    def weekly_statistics(
        self,
        start_week: str,
        end_week: str,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/api/weekly",
            params={"start": start_week, "end": end_week},
        )

    # -- 健康管理 ------------------------------------------------------
    def health_items(self, include_archived: bool = False) -> list[dict[str, Any]]:
        result = self._request(
            "GET",
            "/api/health/items",
            params={"include_archived": "1" if include_archived else None},
        )
        return result["items"]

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
        result = self._request(
            "POST",
            "/api/health/items",
            {
                "name": name,
                "kind": kind,
                "unit": unit,
                "unit_amount": unit_amount,
                "unit_points": unit_points,
                "note": note,
                "sort_order": sort_order,
            },
        )
        return str(result["id"])

    def update_health_item(self, item_id: str, **fields: Any) -> None:
        payload = {
            key: value
            for key, value in fields.items()
            if value is not None
        }
        self._request("PUT", f"/api/health/items/{item_id}", payload)

    def archive_health_item(self, item_id: str, archived: bool = True) -> None:
        self.update_health_item(item_id, archived=archived)

    def delete_health_item(self, item_id: str) -> None:
        self._request("DELETE", f"/api/health/items/{item_id}")

    def health_records(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        tz_offset_minutes: int | None = None,
        item_id: str | None = None,
    ) -> list[dict[str, Any]]:
        result = self._request(
            "GET",
            "/api/health/records",
            params={
                "start": start_date.isoformat() if start_date else None,
                "end": end_date.isoformat() if end_date else None,
                "tz_offset": tz_offset_minutes,
                "item_id": item_id,
            },
        )
        return result["records"]

    def add_health_record(
        self,
        item_id: str,
        quantity: float,
        occurred_at: Any = None,
        note: str = "",
    ) -> str:
        result = self._request(
            "POST",
            "/api/health/records",
            {
                "item_id": item_id,
                "quantity": quantity,
                "occurred_at": occurred_at,
                "note": note,
            },
        )
        return str(result["id"])

    def update_health_record(self, record_id: str, **fields: Any) -> None:
        payload = {
            key: value
            for key, value in fields.items()
            if value is not None
        }
        self._request(
            "PUT", f"/api/health/records/{record_id}", payload
        )

    def delete_health_record(self, record_id: str) -> None:
        self._request("DELETE", f"/api/health/records/{record_id}")

    def health_daily(
        self,
        day: date,
        tz_offset_minutes: int | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/api/health/daily",
            params={
                "date": day.isoformat(),
                "tz_offset": tz_offset_minutes,
            },
        )

    def health_weekly(
        self,
        start_week: str,
        end_week: str,
        tz_offset_minutes: int | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/api/health/weekly",
            params={
                "start": start_week,
                "end": end_week,
                "tz_offset": tz_offset_minutes,
            },
        )

    def health_report_bytes(
        self,
        start_date: date,
        end_date: date,
        tz_offset_minutes: int | None = None,
    ) -> bytes:
        params = {
            "start": start_date.isoformat(),
            "end": end_date.isoformat(),
        }
        if tz_offset_minutes is not None:
            params["tz_offset"] = tz_offset_minutes
        query = urlencode(params)
        url = f"{self.base_url}/api/health/report?{query}"
        try:
            with urlopen(url, timeout=self.timeout) as response:
                return response.read()
        except HTTPError as error:
            message = self._error_message(error)
            if 400 <= error.code < 500:
                raise ValueError(message) from error
            raise RuntimeError(message) from error
        except (URLError, TimeoutError, OSError) as error:
            raise RuntimeError(
                f"无法连接服务器 {self.base_url}：{error}"
            ) from error

    def timeline(
        self,
        day: date,
        tz_offset_minutes: int | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"date": day.isoformat()}
        if tz_offset_minutes is not None:
            params["tz_offset"] = tz_offset_minutes
        return self._request("GET", "/api/timeline", params=params)

    def adjust_segment_boundary(
        self,
        before_id: str,
        after_id: str,
        at: str,
        tz_offset_minutes: int | None = None,
    ) -> dict[str, Any]:
        result = self._request(
            "PUT",
            "/api/timeline/boundary",
            {
                "before_id": before_id,
                "after_id": after_id,
                "at": at,
                "tz_offset": tz_offset_minutes,
            },
        )
        return result["timeline"]
