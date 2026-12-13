from __future__ import annotations

import json
import os
import sys
import sqlite3
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from diary.database import Database, migrate_database_location
from diary.remote import ApiDiaryService
from diary.service import DiaryService, default_database_path, legacy_database_path
from diary.web import StatisticsServer
from diary.window import MainWindow


def configured_server_url() -> str | None:
    value = os.environ.get("DIARY_SERVER_URL", "").strip()
    if value:
        return value
    config_path = Path(__file__).with_name("client.json")
    if not config_path.exists():
        return None
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    server_url = str(data.get("server_url", "")).strip()
    return server_url or None


def main() -> int:
    app = QApplication(sys.argv)
    statistics_server: StatisticsServer | None = None
    service: DiaryService | ApiDiaryService
    try:
        server_url = configured_server_url()
        if server_url:
            service = ApiDiaryService(server_url)
            statistics_url = service.statistics_url()
        else:
            database_path = default_database_path()
            migrate_database_location(legacy_database_path(), database_path)
            service = DiaryService(Database(database_path))
            statistics_server = StatisticsServer(service)
            statistics_url = statistics_server.start()
    except (OSError, sqlite3.Error, RuntimeError) as error:
        QMessageBox.critical(None, "个人管理系统启动失败", str(error))
        return 1

    window = MainWindow(service, statistics_url)
    window.show()
    window.initialize_wake_hotkey()
    try:
        result = app.exec()
    finally:
        try:
            window.release_wake_hotkey()
        finally:
            if statistics_server is not None:
                statistics_server.stop()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
