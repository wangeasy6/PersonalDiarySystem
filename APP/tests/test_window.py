from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QLineEdit,
    QLabel,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QTabWidget,
    QWidget,
)
from PySide6.QtCore import QDate, QEvent
from PySide6.QtGui import QKeySequence

from diary import __version__
from diary.database import Database
from diary.service import DiaryService
from diary.window import (
    GoalEditorDialog,
    HealthItemDialog,
    HealthRecordDialog,
    HealthWindow,
    MainWindow,
    SystemSettingsDialog,
    format_log_duration,
)


class MainWindowTransitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.service = DiaryService(Database(Path(self.temp_dir.name) / "window.sqlite3"))
        self.window = MainWindow(self.service, "http://127.0.0.1/")
        self.service.start_task("窗口切换测试")
        self.window.refresh_all()

    def tearDown(self) -> None:
        self.window.close()
        self.temp_dir.cleanup()

    def test_incomplete_task_transitions_without_confirmation(self) -> None:
        with patch.object(
            QMessageBox, "exec", side_effect=AssertionError("dialog should not show")
        ):
            self.window.transition("SCHEDULE")
        self.assertEqual(self.service.current_state()["status"], "SCHEDULE")
        self.assertEqual(
            sum(log["type"] == "END_EXECUTE" for log in self.service.logs()), 1
        )

    def test_completed_task_transitions_without_confirmation(self) -> None:
        task_id = self.service.current_state()["task_id"]
        self.service.update_task_completed(task_id, True)
        self.window.refresh_all()
        with patch.object(QMessageBox, "exec", side_effect=AssertionError("dialog should not show")):
            self.window.transition("SCHEDULE")
        self.assertEqual(self.service.current_state()["status"], "SCHEDULE")
        self.assertTrue(any(log["type"] == "END_EXECUTE" for log in self.service.logs()))

    def test_log_duration_uses_hours_and_minutes(self) -> None:
        self.assertEqual(format_log_duration(3660), "01:01")
        self.assertEqual(format_log_duration(90060), "25:01")

    def test_execute_status_displays_current_task_name(self) -> None:
        self.assertEqual(self.window.current_status_label.text(), "执行（窗口切换测试）")

    def test_log_display_uses_compact_date_and_duration_formats(self) -> None:
        log = {
            "occurred_at": "2026-12-06T05:12:59+08:00",
            "content": "状态测试",
            "execution_duration_seconds": 3660,
        }
        with patch.object(self.service, "logs", return_value=[log]):
            self.window.refresh_logs()
        self.assertIn("26-12-06 05:12", self.window.log_list.item(0).text())
        self.assertIn("执行时间 01:01", self.window.log_list.item(0).text())

    def test_log_date_filter_defaults_to_last_seven_days(self) -> None:
        today = self.window.log_end_date.date()
        self.assertEqual(self.window.log_start_date.date(), today.addDays(-6))

    def test_log_query_button_refreshes_selected_date_range(self) -> None:
        start = date(2026, 12, 1)
        end = date(2026, 12, 3)
        self.window.log_start_date.setDate(QDate(2026, 12, 1))
        self.window.log_end_date.setDate(QDate(2026, 12, 3))
        log = {
            "occurred_at": "2026-12-02T09:30:00+08:00",
            "content": "日期筛选结果",
            "execution_duration_seconds": None,
        }
        with patch.object(self.service, "logs", return_value=[log]) as logs:
            self.window.log_query_button.click()
        logs.assert_called_once_with(start, end, limit=None)
        self.assertEqual(self.window.log_list.count(), 1)
        self.assertIn("日期筛选结果", self.window.log_list.item(0).text())

    def test_goal_management_button_is_available(self) -> None:
        self.assertEqual(self.window.goals_button.text(), "目标管理")

    def test_health_management_button_is_available(self) -> None:
        self.assertEqual(self.window.health_button.text(), "健康管理")

    def test_health_window_lists_daily_records_and_score(self) -> None:
        item_id = self.service.create_health_item("跑步", "reward", "公里", 5, 3.0)
        now = datetime.now().astimezone().replace(microsecond=0)
        self.service.add_health_record(item_id, 10, now.isoformat())
        dialog = HealthWindow(self.window, self.service)
        self.assertEqual(dialog.records_table.rowCount(), 1)
        self.assertIn("+6.00", dialog.day_summary_label.text())
        self.assertEqual(dialog.items_table.rowCount(), 1)
        dialog.deleteLater()

    def test_health_record_dialog_previews_unit_factor_score(self) -> None:
        item_id = self.service.create_health_item("跑步", "reward", "公里", 5, 3.0)
        items = self.service.health_items()
        dialog = HealthRecordDialog(self.window, items)
        dialog.item_combo.setCurrentIndex(dialog.item_combo.findData(item_id))
        dialog.quantity_input.setValue(10)
        self.assertIn("+6.00", dialog.preview_label.text())
        dialog.deleteLater()

    def test_health_item_dialog_uses_unit_amount_and_kind_toggle(self) -> None:
        dialog = HealthItemDialog(self.window)
        dialog.name_input.setText("跑步")
        dialog.unit_input.setText("公里")
        dialog.unit_amount_input.setValue(5)
        dialog.points_input.setValue(3)
        data = dialog.data()
        self.assertEqual(data["unit"], "公里")
        self.assertEqual(data["unit_amount"], 5)
        self.assertEqual(data["kind"], "reward")
        dialog.penalty_button.setChecked(True)
        self.assertEqual(dialog.data()["kind"], "penalty")
        self.assertIn("每 5 公里 得 3.00 分", dialog.hint_label.text())
        dialog.deleteLater()

    def test_main_window_shows_local_mode_indicator(self) -> None:
        mode_text = self.window.findChild(QLabel, "modeText")
        self.assertIsNotNone(mode_text)
        self.assertEqual(mode_text.text(), "本地")
        self.assertIn("本地数据库", self.window.mode_indicator.toolTip())

    def test_weekly_goal_banner_shows_current_goals_and_accumulated_hours(self) -> None:
        today = date.today()
        current_goal_id = self.service.create_goal(
            "周",
            "本周重点事项一二三四五六",
            today,
            today,
            today,
            "个人",
            "",
            5,
            10,
            0,
            False,
        )
        future_date = today + timedelta(days=7)
        self.service.create_goal(
            "周",
            "下周目标",
            today,
            future_date,
            future_date + timedelta(days=6),
            "个人",
            "",
            5,
            10,
            0,
            False,
        )
        with self.service.database.connect() as connection:
            connection.execute(
                "UPDATE goals SET accumulated_hours = ? WHERE id = ?",
                (2.5, current_goal_id),
            )

        self.window.refresh_all()

        weekly_cards = self.window.findChildren(QPushButton, "weeklyGoalCard")
        self.assertEqual(len(weekly_cards), 1)
        weekly_panel = self.window.findChild(QWidget, "weeklyGoalsPanel")
        self.assertIsNotNone(weekly_panel)
        panel_margins = weekly_panel.layout().contentsMargins()
        self.assertGreaterEqual(
            weekly_panel.minimumHeight(),
            weekly_cards[0].height()
            + panel_margins.top()
            + panel_margins.bottom(),
        )
        score_card = self.window.findChild(QWidget, "weeklyScoreCard")
        self.assertIsNotNone(score_card)
        score_title = score_card.findChild(QLabel, "weeklyScoreTitle")
        score_value = score_card.findChild(QLabel, "weeklyScoreValue")
        self.assertIsNotNone(score_title)
        self.assertIsNotNone(score_value)
        self.assertEqual(score_title.text(), "本周分数")
        self.assertEqual(score_value.text(), "1.50")
        self.assertFalse(
            any(
                label.text() == "本周目标"
                for label in weekly_panel.findChildren(QLabel)
            )
        )
        title_label = weekly_cards[0].findChild(QLabel, "weeklyGoalTitle")
        hours_label = weekly_cards[0].findChild(QLabel, "weeklyGoalHours")
        self.assertIsNotNone(title_label)
        self.assertIsNotNone(hours_label)
        self.assertEqual(title_label.text(), "本周重点事\n项一二三四")
        self.assertEqual(hours_label.text(), "2.50")
        def inspect_editor(editor: GoalEditorDialog) -> QDialog.DialogCode:
            self.assertEqual(editor.goal_id, current_goal_id)
            self.assertEqual(editor.title_input.text(), "本周重点事项一二三四五六")
            return QDialog.DialogCode.Rejected

        with patch.object(GoalEditorDialog, "exec", new=inspect_editor):
            weekly_cards[0].click()

    def test_weekly_goal_editor_uses_iso_week_selection(self) -> None:
        dialog = GoalEditorDialog(self.window, self.service)
        dialog.period_input.setCurrentText("周")
        dialog.week_year_input.setValue(2026)
        index = dialog.week_input.findData(50)
        self.assertGreaterEqual(index, 0)
        dialog.week_input.setCurrentIndex(index)
        self.assertTrue(dialog.form.isRowVisible(dialog.form_rows["目标周 *"]))
        self.assertFalse(dialog.form.isRowVisible(dialog.form_rows["开始日期"]))
        data = dialog.goal_data()
        self.assertEqual(data["start_date"], date(2026, 12, 7))
        self.assertEqual(data["end_date"], date(2026, 12, 13))
        self.assertIn("2026-12-07", dialog.week_range_label.text())
        self.assertIn("2026-12-13", dialog.week_range_label.text())
        dialog.deleteLater()

    def test_weekly_goal_editor_restores_week_from_goal_dates(self) -> None:
        goal_id = self.service.create_goal(
            "周",
            "第50周目标",
            date(2026, 12, 7),
            date(2026, 12, 7),
            date(2026, 12, 13),
            "个人",
            "",
            1,
            1,
            0,
            False,
        )
        goal = next(
            item
            for item in self.service.goals(include_archived=True)
            if item["id"] == goal_id
        )
        dialog = GoalEditorDialog(self.window, self.service, goal)
        self.assertEqual(dialog.week_year_input.value(), 2026)
        self.assertEqual(dialog.week_input.currentData(), 50)
        data = dialog.goal_data()
        self.assertEqual(data["start_date"], date(2026, 12, 7))
        self.assertEqual(data["end_date"], date(2026, 12, 13))
        dialog.deleteLater()

    def test_non_weekly_goal_editor_keeps_date_inputs(self) -> None:
        dialog = GoalEditorDialog(self.window, self.service)
        dialog.period_input.setCurrentText("月")
        self.assertFalse(dialog.form.isRowVisible(dialog.form_rows["目标周 *"]))
        self.assertTrue(dialog.form.isRowVisible(dialog.form_rows["开始日期"]))
        dialog.start_date_input.setDate(QDate(2026, 12, 1))
        dialog.end_date_input.setDate(QDate(2027, 1, 31))
        data = dialog.goal_data()
        self.assertEqual(data["start_date"], date(2026, 12, 1))
        self.assertEqual(data["end_date"], date(2027, 1, 31))
        dialog.deleteLater()

    def test_goal_editor_shows_earned_score_below_accumulated_hours(self) -> None:
        today = date.today()
        goal_id = self.service.create_goal(
            "周", "计分目标", today, today, today, "个人", "", 5, 20, 0, True
        )
        with self.service.database.connect() as connection:
            connection.execute(
                "UPDATE goals SET accumulated_hours = ? WHERE id = ?",
                (3.0, goal_id),
            )
        goal = next(
            item for item in self.service.goals() if item["id"] == goal_id
        )
        dialog = GoalEditorDialog(self.window, self.service, goal)
        self.assertFalse(hasattr(dialog, "short_name_input"))
        earned = dialog.findChild(QLabel, "goalEarnedScore")
        self.assertIsNotNone(earned)
        self.assertEqual(earned.text(), "23.00 分")
        dialog.completed_input.setChecked(False)
        self.assertEqual(earned.text(), "2.00 分")
        dialog.completed_input.setChecked(True)
        self.assertEqual(earned.text(), "23.00 分")
        dialog.deleteLater()

    def test_weekly_score_card_sums_current_week_earned_scores(self) -> None:
        today = date.today()
        first_goal_id = self.service.create_goal(
            "周", "第一项", today, today, today, "个人", "", 1, 10, 0, True
        )
        second_goal_id = self.service.create_goal(
            "周",
            "第二项",
            today,
            today - timedelta(days=1),
            today + timedelta(days=1),
            "个人",
            "",
            1,
            99,
            0,
            False,
        )
        self.service.create_goal(
            "月", "月目标", today, today, today, "个人", "", 1, 1, 0, False
        )
        self.service.create_goal(
            "周",
            "下周目标",
            today,
            today + timedelta(days=7),
            today + timedelta(days=13),
            "个人",
            "",
            1,
            1,
            0,
            False,
        )
        with self.service.database.connect() as connection:
            connection.execute(
                "UPDATE goals SET accumulated_hours = ? WHERE id = ?",
                (1.25, first_goal_id),
            )
            connection.execute(
                "UPDATE goals SET accumulated_hours = ? WHERE id = ?",
                (2.5, second_goal_id),
            )

        self.window.refresh_all()
        score_value = self.window.findChild(QLabel, "weeklyScoreValue")
        self.assertIsNotNone(score_value)
        self.assertEqual(score_value.text(), "12.75")
        short_card = next(
            card
            for card in self.window.findChildren(QPushButton, "weeklyGoalCard")
            if card.accessibleName() == "第一项"
        )
        short_title = short_card.findChild(QLabel, "weeklyGoalTitle")
        self.assertIsNotNone(short_title)
        self.assertEqual(short_title.text(), "第一项")

        with self.service.database.connect() as connection:
            connection.execute("DELETE FROM goals")
        self.window.refresh_all()
        score_value = self.window.findChild(QLabel, "weeklyScoreValue")
        self.assertIsNotNone(score_value)
        self.assertEqual(score_value.text(), "0.00")

    def test_system_settings_store_pin_and_global_wake_shortcut(self) -> None:
        self.assertEqual(self.window.settings_button.text(), "系统设置")
        self.assertFalse(hasattr(self.window, "pin_checkbox"))

        def save_settings(dialog: SystemSettingsDialog) -> QDialog.DialogCode:
            self.assertEqual(dialog.version_label.text(), __version__)
            dialog.always_on_top_input.setChecked(True)
            dialog.wake_shortcut_input.setKeySequence(QKeySequence("Ctrl+Alt+W"))
            return QDialog.DialogCode.Accepted

        with patch.object(SystemSettingsDialog, "exec", new=save_settings):
            self.window.open_system_settings()

        self.assertEqual(self.service.get_setting("always_on_top"), "1")
        self.assertEqual(self.service.get_setting("wake_shortcut"), "Ctrl+Alt+W")
        self.assertTrue(self.window._always_on_top)

    def test_system_settings_center_buttons_and_dismiss_on_deactivation(self) -> None:
        dialog = SystemSettingsDialog(self.window, False, "Ctrl+Shift+D")
        margins = dialog.layout().contentsMargins()
        self.assertEqual(
            (margins.left(), margins.top(), margins.right(), margins.bottom()),
            (24, 20, 24, 20),
        )
        buttons = dialog.layout().itemAt(1).layout()
        self.assertIsNotNone(buttons.itemAt(0).spacerItem())
        self.assertIsNotNone(buttons.itemAt(3).spacerItem())

        with (
            patch.object(dialog, "isVisible", return_value=True),
            patch.object(dialog, "reject") as reject,
        ):
            dialog.changeEvent(QEvent(QEvent.Type.WindowDeactivate))
        reject.assert_called_once_with()
        dialog.deleteLater()

    def test_initializes_global_wake_hotkey(self) -> None:
        with patch("diary.window.GlobalHotkeyManager") as manager_type:
            manager_type.return_value.set_shortcut.return_value = "Ctrl+Shift+D"
            self.window.initialize_wake_hotkey()

        manager_type.assert_called_once_with(
            self.app, self.window.wake_window
        )
        manager_type.return_value.set_shortcut.assert_called_once_with("Ctrl+Shift+D")
        self.window.release_wake_hotkey()

    def test_global_wake_shortcut_minimizes_active_window(self) -> None:
        with (
            patch.object(self.window, "isActiveWindow", return_value=True),
            patch.object(self.window, "showMinimized") as minimize,
            patch.object(self.window, "showNormal") as restore,
        ):
            self.window.wake_window()

        minimize.assert_called_once_with()
        restore.assert_not_called()

    def test_global_wake_shortcut_restores_inactive_window(self) -> None:
        with (
            patch("diary.window.QApplication.activeWindow", return_value=None),
            patch.object(self.window, "isActiveWindow", return_value=False),
            patch.object(self.window, "isMinimized", return_value=True),
            patch.object(self.window, "showNormal") as restore,
            patch.object(self.window, "raise_") as raise_window,
            patch.object(self.window, "activateWindow") as activate,
        ):
            self.window.wake_window()

        restore.assert_called_once_with()
        raise_window.assert_called_once_with()
        activate.assert_called_once_with()

    def test_goal_editor_only_offers_strictly_longer_parent_goals(self) -> None:
        today = date.today()
        goal_ids = {}
        for period, title in (
            ("周", "周目标"),
            ("月", "月目标"),
            ("年", "年度目标"),
            ("长期", "长期目标"),
        ):
            goal_ids[period] = self.service.create_goal(
                period,
                title,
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

        dialog = GoalEditorDialog(self.window, self.service)
        dialog.period_input.setCurrentText("月")
        parent_ids = [
            dialog.parent_goal_input.itemData(index)
            for index in range(1, dialog.parent_goal_input.count())
        ]
        self.assertEqual(
            parent_ids,
            [goal_ids["年"], goal_ids["长期"]],
        )
        dialog.close()
        dialog.deleteLater()

    def test_execute_dialog_uses_goal_plan_dropdown(self) -> None:
        today = date.today()
        goal_id = self.service.create_goal(
            "月",
            "月度目标",
            today,
            today,
            today,
            "学习",
            "",
            20,
            50,
            0,
            False,
        )
        self.service.transition("SCHEDULE")
        self.window.refresh_all()

        def accept_with_goal(dialog: QDialog) -> QDialog.DialogCode:
            name_input = dialog.findChild(QComboBox, "taskNameInput")
            goal_input = dialog.findChild(QComboBox, "taskGoalInput")
            self.assertIsNotNone(goal_input)
            self.assertFalse(goal_input.isEditable())
            self.assertEqual(goal_input.count(), 2)
            self.assertEqual(goal_input.itemData(1), goal_id)
            name_input.setEditText("完成月度目标任务")
            goal_input.setCurrentIndex(1)
            return QDialog.DialogCode.Accepted

        with patch.object(QDialog, "exec", new=accept_with_goal):
            self.window.open_execute_dialog()

        state = self.service.current_state()
        self.assertEqual(state["status"], "EXECUTE")
        self.assertEqual(state["goal_id"], goal_id)
        self.assertEqual(state["plan"], "[月] 月度目标")

    def test_execute_dialog_exposes_parent_goals_only_on_request(self) -> None:
        today = date.today()
        year_id = self.service.create_goal(
            "年", "年度目标", today, today, today + timedelta(days=30),
            "学习", "", 100, 0, 0, False,
        )
        month_id = self.service.create_goal(
            "月", "月度目标", today, today, today + timedelta(days=10),
            "学习", "", 20, 0, 0, False, parent_goal_id=year_id,
        )
        week_id = self.service.create_goal(
            "周", "周度目标", today, today, today + timedelta(days=2),
            "学习", "", 5, 0, 0, False, parent_goal_id=month_id,
        )
        independent_id = self.service.create_goal(
            "月", "独立月目标", today, today + timedelta(days=1),
            today + timedelta(days=12), "学习", "", 10, 0, 0, False,
        )
        self.service.transition("SCHEDULE")
        self.window.refresh_all()
        seen: dict[str, list] = {}

        def option_ids(combo: QComboBox) -> list:
            return [combo.itemData(index) for index in range(1, combo.count())]

        def inspect(dialog: QDialog) -> QDialog.DialogCode:
            goal_input = dialog.findChild(QComboBox, "taskGoalInput")
            show_parents = dialog.findChild(QCheckBox, "showParentGoalsInput")
            self.assertIsNotNone(goal_input)
            self.assertIsNotNone(show_parents)
            self.assertFalse(show_parents.isChecked())
            seen["default"] = option_ids(goal_input)
            show_parents.setChecked(True)
            seen["expanded"] = option_ids(goal_input)
            show_parents.setChecked(False)
            seen["collapsed"] = option_ids(goal_input)
            return QDialog.DialogCode.Rejected

        with patch.object(QDialog, "exec", new=inspect):
            self.window.open_execute_dialog()

        self.assertEqual(set(seen["default"]), {week_id, independent_id})
        self.assertEqual(
            set(seen["expanded"]),
            {year_id, month_id, week_id, independent_id},
        )
        self.assertEqual(set(seen["collapsed"]), {week_id, independent_id})

    def test_archived_child_does_not_hide_parent_goal(self) -> None:
        today = date.today()
        parent_id = self.service.create_goal(
            "月", "进行中月目标", today, today, today + timedelta(days=10),
            "学习", "", 20, 0, 0, False,
        )
        self.service.create_goal(
            "周", "已归档周目标", today, today - timedelta(days=7),
            today - timedelta(days=1), "学习", "", 5, 0, 0, False,
            parent_goal_id=parent_id,
        )
        combo = QComboBox()
        self.window.populate_goal_plans(combo, include_parent_goals=False)
        self.assertEqual(
            [combo.itemData(index) for index in range(1, combo.count())],
            [parent_id],
        )
        combo.deleteLater()

    def test_goal_tabs_switch_to_selected_period(self) -> None:
        today = date.today()
        for period, title in (("周", "本周目标"), ("月", "本月目标")):
            self.service.create_goal(
                period,
                title,
                today,
                today,
                today,
                "个人",
                "",
                1,
                10,
                0,
                False,
            )

        def inspect_manager(dialog: QDialog) -> QDialog.DialogCode:
            period_tabs = dialog.findChild(QTabWidget, "goalPeriodTabs")
            self.assertIsNotNone(period_tabs)
            self.assertEqual(
                [period_tabs.tabText(index) for index in range(period_tabs.count())],
                ["周", "月", "季", "年", "长期", "全部目标", "已归档"],
            )
            self.assertEqual(period_tabs.widget(5).count(), 2)
            self.assertEqual(period_tabs.widget(6).count(), 0)
            period_tabs.setCurrentIndex(0)
            week_list = period_tabs.widget(0)
            self.assertEqual(week_list.count(), 1)
            self.assertIn("本周目标", week_list.item(0).text())
            return QDialog.DialogCode.Rejected

        with patch.object(QDialog, "exec", new=inspect_manager):
            self.window.open_goal_manager()
        weekly_cards = self.window.findChildren(QPushButton, "weeklyGoalCard")
        self.assertEqual(len(weekly_cards), 1)
        self.assertTrue(
            any(card.accessibleName() == "本周目标" for card in weekly_cards)
        )

    def test_add_goal_button_opens_editor_for_new_goal(self) -> None:
        opened_editors: list[GoalEditorDialog] = []

        def inspect_dialog(dialog: QDialog) -> QDialog.DialogCode:
            if isinstance(dialog, GoalEditorDialog):
                opened_editors.append(dialog)
                dialog.title_input.setText("新增目标测试")
                dialog.category_input.setText("个人")
                dialog.confirm_button.click()
                return QDialog.DialogCode.Rejected
            add_button = next(
                button
                for button in dialog.findChildren(QPushButton)
                if button.text() == "新增目标"
            )
            add_button.click()
            return QDialog.DialogCode.Rejected

        with patch.object(QDialog, "exec", new=inspect_dialog):
            self.window.open_goal_manager()

        self.assertEqual(len(opened_editors), 1)
        self.assertIsNone(opened_editors[0].goal_id)
        self.assertEqual(opened_editors[0].windowTitle(), "新增目标")
        goals = self.service.goals()
        self.assertEqual([goal["title"] for goal in goals], ["新增目标测试"])

    def test_ended_goals_are_moved_to_archive_tab(self) -> None:
        today = date.today()
        active_id = self.service.create_goal(
            "周", "进行中目标", today, today, today, "个人", "", 1, 1, 0, False
        )
        self.service.create_goal(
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
        plan_combo = QComboBox()
        self.window.populate_goal_plans(plan_combo)
        self.assertEqual(
            [plan_combo.itemData(index) for index in range(1, plan_combo.count())],
            [active_id],
        )
        plan_combo.deleteLater()

        def inspect_manager(dialog: QDialog) -> QDialog.DialogCode:
            period_tabs = dialog.findChild(QTabWidget, "goalPeriodTabs")
            week_list = period_tabs.widget(0)
            self.assertEqual(week_list.count(), 1)
            self.assertIn("进行中目标", week_list.item(0).text())
            all_list = period_tabs.widget(5)
            self.assertEqual(all_list.count(), 1)
            archive_list = period_tabs.widget(6)
            self.assertEqual(archive_list.count(), 1)
            self.assertIn("已结束目标", archive_list.item(0).text())
            self.assertIn("已归档", archive_list.item(0).text())
            return QDialog.DialogCode.Rejected

        with patch.object(QDialog, "exec", new=inspect_manager):
            self.window.open_goal_manager()

    def test_goal_editor_keeps_archived_current_parent_only(self) -> None:
        today = date.today()
        archived_parent_id = self.service.create_goal(
            "月",
            "已结束月目标",
            today,
            today - timedelta(days=30),
            today - timedelta(days=1),
            "个人",
            "",
            1,
            1,
            0,
            False,
        )
        other_archived_id = self.service.create_goal(
            "季",
            "已结束季目标",
            today,
            today - timedelta(days=60),
            today - timedelta(days=2),
            "个人",
            "",
            1,
            1,
            0,
            False,
        )
        child_id = self.service.create_goal(
            "周",
            "周目标",
            today,
            today,
            today,
            "个人",
            "",
            1,
            1,
            0,
            False,
            archived_parent_id,
        )
        goals = {
            goal["id"]: goal
            for goal in self.service.goals(include_archived=True)
        }
        dialog = GoalEditorDialog(self.window, self.service, goals[child_id])
        parent_ids = [
            dialog.parent_goal_input.itemData(index)
            for index in range(1, dialog.parent_goal_input.count())
        ]
        self.assertIn(archived_parent_id, parent_ids)
        self.assertNotIn(other_archived_id, parent_ids)
        dialog.deleteLater()

        new_dialog = GoalEditorDialog(self.window, self.service)
        new_dialog.period_input.setCurrentText("周")
        new_parent_ids = [
            new_dialog.parent_goal_input.itemData(index)
            for index in range(1, new_dialog.parent_goal_input.count())
        ]
        self.assertNotIn(archived_parent_id, new_parent_ids)
        self.assertNotIn(other_archived_id, new_parent_ids)
        new_dialog.deleteLater()

    def test_biological_dialog_hides_current_rest_item(self) -> None:
        self.service.transition(
            "BIOLOGICAL",
            rest_category="生理起居",
            rest_item="睡",
        )
        self.window.refresh_all()
        available_items: list[str] = []
        selected_count: list[int] = []

        def reject_dialog(dialog: QDialog) -> QDialog.DialogCode:
            options = dialog.findChildren(QRadioButton)
            available_items.extend(option.text() for option in options)
            selected_count.append(sum(option.isChecked() for option in options))
            return QDialog.DialogCode.Rejected

        with patch.object(QDialog, "exec", new=reject_dialog):
            self.window.open_rest_dialog("生理起居")
        self.assertNotIn("睡", available_items)
        self.assertEqual(len(available_items), 4)
        self.assertEqual(selected_count, [1])

    def test_biological_dialog_selects_exactly_one_radio_option(self) -> None:
        def accept_dialog(dialog: QDialog) -> QDialog.DialogCode:
            options = dialog.findChildren(QRadioButton)
            self.assertEqual(len(options), 5)
            options[-1].setChecked(True)
            self.assertEqual(sum(option.isChecked() for option in options), 1)
            return QDialog.DialogCode.Accepted

        with patch.object(QDialog, "exec", new=accept_dialog):
            self.window.open_rest_dialog("生理起居")

        self.assertEqual(self.service.current_state()["status"], "BIOLOGICAL")
        self.assertEqual(self.service.current_state()["rest_item"], "家务")

    def test_consumer_dialog_hides_current_rest_item(self) -> None:
        self.service.transition(
            "CONSUMER",
            rest_category="消费者",
            rest_item="看书",
        )
        self.window.refresh_all()
        available_items: list[str] = []
        input_fields: list[QLineEdit] = []

        def reject_dialog(dialog: QDialog) -> QDialog.DialogCode:
            available_items.extend(
                option.text() for option in dialog.findChildren(QRadioButton)
            )
            input_field = dialog.findChild(QLineEdit)
            if input_field is not None:
                input_fields.append(input_field)
            return QDialog.DialogCode.Rejected

        with patch.object(QDialog, "exec", new=reject_dialog):
            self.window.open_rest_dialog("消费者")
        self.assertNotIn("看书", available_items)
        self.assertEqual(available_items, ["电视电影", "流媒体视频"])
        self.assertEqual(len(input_fields), 1)
        self.assertEqual(input_fields[0].maxLength(), 50)

    def test_entering_consumer_adds_start_log_to_visible_log_list(self) -> None:
        def accept_dialog(dialog: QDialog) -> QDialog.DialogCode:
            options = dialog.findChildren(QRadioButton)
            options[0].setChecked(True)
            return QDialog.DialogCode.Accepted

        with patch.object(QDialog, "exec", new=accept_dialog):
            self.window.open_rest_dialog("消费者")

        self.assertEqual(self.service.current_state()["status"], "CONSUMER")
        self.assertTrue(
            any(
                "开始消费者：看书" in self.window.log_list.item(index).text()
                for index in range(self.window.log_list.count())
            )
        )

    def test_consumer_custom_input_overrides_selected_radio_option(self) -> None:
        def accept_dialog(dialog: QDialog) -> QDialog.DialogCode:
            options = dialog.findChildren(QRadioButton)
            options[-1].setChecked(True)
            dialog.findChild(QLineEdit).setText("自定义消费者项目")
            return QDialog.DialogCode.Accepted

        with patch.object(QDialog, "exec", new=accept_dialog):
            self.window.open_rest_dialog("消费者")

        state = self.service.current_state()
        self.assertEqual(state["status"], "CONSUMER")
        self.assertEqual(state["rest_item"], "自定义消费者项目")
        self.assertIn("自定义消费者项目", self.service.rest_items("消费者"))
        self.assertTrue(
            any(
                "开始消费者：自定义消费者项目"
                in self.window.log_list.item(index).text()
                for index in range(self.window.log_list.count())
            )
        )


if __name__ == "__main__":
    unittest.main()
