from __future__ import annotations

import sqlite3
import webbrowser
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QDate, QEvent, Qt, QTime, QTimer
from PySide6.QtGui import (
    QColor,
    QIcon,
    QKeySequence,
    QPaintEvent,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCalendarWidget,
    QCheckBox,
    QComboBox,
    QDialog,
    QDateEdit,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QKeySequenceEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QStyle,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .hotkey import DEFAULT_WAKE_SHORTCUT, GlobalHotkeyManager, parse_global_hotkey
from .service import (
    DiaryService,
    GOAL_PERIODS,
    STATUS_LABELS,
    elapsed_seconds,
    parse_datetime,
)

DESKTOP_STYLESHEET = """
QMainWindow, QWidget {
    color: #202b3c;
    font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
    font-size: 13px;
}
QWidget#mainRoot {
    background: #f3f5f8;
}
QWidget#statusPanel, QWidget#taskPanel, QWidget#logsPanel, QWidget#weeklyGoalsPanel {
    background: #ffffff;
    border: 1px solid #e1e6ed;
    border-radius: 8px;
}
QLabel#appTitle {
    color: #192536;
    font-size: 20px;
    font-weight: 600;
}
QLabel#sectionTitle {
    color: #202b3c;
    font-size: 15px;
    font-weight: 600;
}
QLabel#currentStatus {
    font-size: 20px;
    font-weight: 600;
}
QWidget#modeIndicator {
    background: #eef4ff;
    border: 1px solid #c7d6ec;
    border-radius: 10px;
}
QWidget#modeIndicator[mode="local"] {
    background: #eef7ef;
    border: 1px solid #c9e3cd;
}
QLabel#modeText {
    color: #3269cc;
    font-size: 12px;
    font-weight: 600;
}
QWidget#modeIndicator[mode="local"] QLabel#modeText {
    color: #3f7d4a;
}
QLabel#currentStatus[statusColor="schedule"] { color: #4381d6; }
QLabel#currentStatus[statusColor="execute"] { color: #e0a12f; }
QLabel#currentStatus[statusColor="biological"] { color: #55a868; }
QLabel#currentStatus[statusColor="consumer"] { color: #a66cc1; }
QLabel#timerLabel {
    color: #17263b;
    font-size: 34px;
    font-weight: 600;
}
QLabel#countdownLabel {
    color: #9a6416;
    font-size: 14px;
}
QLineEdit, QComboBox, QDateEdit, QSpinBox, QTextEdit {
    background: #ffffff;
    border: 1px solid #cfd7e2;
    border-radius: 5px;
    padding: 7px 9px;
    selection-background-color: #cfe0ff;
}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus, QTextEdit:focus {
    border: 1px solid #4d7fe0;
}
QDateEdit {
    background: #f7f9fc;
    color: #26364d;
    font-size: 14px;
    min-height: 38px;
    padding: 7px 38px 7px 10px;
}
QDateEdit::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 34px;
    background: #e9eef5;
    border-left: 1px solid #c5cfdb;
    border-top-right-radius: 4px;
    border-bottom-right-radius: 4px;
}
QDateEdit::drop-down:pressed {
    background: #cbd8e8;
}
QDateEdit::down-arrow {
    width: 0px;
    height: 0px;
    border: 0;
    image: none;
}
QPushButton {
    background: #3269cc;
    border: 0;
    border-radius: 5px;
    color: #ffffff;
    min-height: 34px;
    padding: 0 15px;
    font-weight: 600;
}
QPushButton:hover { background: #285bb7; }
QPushButton:pressed { background: #204c9c; }
QPushButton#healthKindToggle {
    background: #eef2f8;
    color: #445268;
    border: 1px solid #cfd7e2;
    min-width: 84px;
}
QPushButton#healthKindToggle:hover { background: #e2e9f3; }
QPushButton#healthKindToggle:checked {
    background: #3269cc;
    border-color: #3269cc;
    color: #ffffff;
}
QPushButton[statusColor="schedule"] { background: #4381d6; }
QPushButton[statusColor="schedule"]:hover { background: #3673c6; }
QPushButton[statusColor="execute"] { background: #e0a12f; color: #202b3c; }
QPushButton[statusColor="execute"]:hover { background: #cd9025; }
QPushButton[statusColor="biological"] { background: #55a868; }
QPushButton[statusColor="biological"]:hover { background: #478f59; }
QPushButton[statusColor="consumer"] { background: #a66cc1; }
QPushButton[statusColor="consumer"]:hover { background: #925ab0; }
QPushButton[kind="secondary"] {
    background: #e9eef5;
    color: #26364d;
}
QPushButton[kind="secondary"]:hover { background: #dce5f0; }
QPushButton#weeklyGoalCard {
    background: #ffffff;
    color: #26364d;
    border: 1px solid #d5deea;
    border-radius: 8px;
    min-height: 0;
    padding: 2px;
    font-size: 14px;
    font-weight: 600;
}
QPushButton#weeklyGoalCard:hover {
    background: #f2f6fd;
    border: 1px solid #8eabd6;
}
QLabel#weeklyGoalTitle, QLabel#weeklyGoalHours {
    background: transparent;
}
QLabel#weeklyGoalTitle {
    color: #26364d;
    font-weight: 600;
}
QLabel#weeklyGoalHours {
    color: #3269cc;
    font-size: 14px;
    font-weight: 600;
}
QWidget#weeklyScoreCard {
    background: #f3f7fe;
    border: 1px solid #c7d6ec;
    border-radius: 8px;
}
QLabel#weeklyScoreTitle, QLabel#weeklyScoreValue {
    background: transparent;
}
QLabel#weeklyScoreTitle {
    color: #26364d;
    font-size: 14px;
    font-weight: 600;
}
QLabel#weeklyScoreValue {
    color: #cc4832;
    font-size: 14px;
    font-weight: 600;
}
QCheckBox { spacing: 7px; color: #445268; }
QListWidget {
    background: #ffffff;
    border: 0;
    outline: 0;
    alternate-background-color: #f8fafc;
}
QListWidget::item {
    padding: 9px 10px;
    border-bottom: 1px solid #edf0f4;
}
QListWidget::item:selected {
    background: #eaf1ff;
    color: #1d4f9e;
}
QScrollBar:vertical {
    background: #f4f6f9;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #c7d0dc;
    min-height: 24px;
    border-radius: 5px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""

CALENDAR_STYLESHEET = """
QCalendarWidget {
    background: #ffffff;
    color: #26364d;
    border: 1px solid #dfe5ec;
}
QCalendarWidget QWidget {
    background: #ffffff;
    color: #26364d;
    alternate-background-color: #f7f9fc;
}
QCalendarWidget QToolButton {
    background: #f7f9fc;
    color: #26364d;
    border: 0;
    border-radius: 4px;
    padding: 6px;
    font-weight: 600;
}
QCalendarWidget QToolButton:hover {
    background: #e9eef5;
}
QCalendarWidget QSpinBox {
    background: #ffffff;
    color: #26364d;
    border: 1px solid #cfd7e2;
    border-radius: 4px;
    padding: 3px 6px;
}
QCalendarWidget QHeaderView::section {
    background: #f3f5f8;
    color: #566579;
    border: 0;
    padding: 6px;
    font-weight: 600;
}
QCalendarWidget QAbstractItemView {
    background: #ffffff;
    color: #26364d;
    alternate-background-color: #f7f9fc;
    selection-background-color: #4381d6;
    selection-color: #ffffff;
    outline: 0;
}
QCalendarWidget QAbstractItemView:disabled {
    color: #aab4c1;
}
"""


class FlatDateEdit(QDateEdit):
    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor("#40536b"), 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        center_x = self.width() - 17
        center_y = self.height() // 2
        painter.drawLine(center_x - 5, center_y - 3, center_x, center_y + 3)
        painter.drawLine(center_x, center_y + 3, center_x + 5, center_y - 3)


class GoalEditorDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        service: DiaryService,
        goal: dict | None = None,
    ):
        super().__init__(parent)
        self.service = service
        self.goal_id = goal["id"] if goal else None
        self.setWindowTitle("编辑目标" if goal else "新增目标")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.period_input = QComboBox()
        self.period_input.addItems(GOAL_PERIODS)
        self.parent_goal_input = QComboBox()
        self.title_input = QLineEdit()
        self.title_input.setMaxLength(100)
        self.created_date_input = QDateEdit()
        self.start_date_input = QDateEdit()
        self.end_date_input = QDateEdit()
        for date_input in (
            self.created_date_input,
            self.start_date_input,
            self.end_date_input,
        ):
            date_input.setCalendarPopup(True)
            date_input.setDisplayFormat("yyyy-MM-dd")
            MainWindow._style_calendar(date_input)
        today = QDate.currentDate()
        self.created_date_input.setDate(today)
        self.start_date_input.setDate(today)
        self.end_date_input.setDate(today)
        self.week_year_input = QSpinBox()
        self.week_year_input.setRange(2000, 2100)
        self.week_year_input.setValue(today.year())
        self.week_input = QComboBox()
        self.week_range_label = QLabel()
        week_picker = QWidget()
        week_picker_layout = QHBoxLayout(week_picker)
        week_picker_layout.setContentsMargins(0, 0, 0, 0)
        week_picker_layout.setSpacing(6)
        week_picker_layout.addWidget(QLabel("年份"))
        week_picker_layout.addWidget(self.week_year_input)
        week_picker_layout.addWidget(QLabel("第"))
        week_picker_layout.addWidget(self.week_input)
        week_picker_layout.addWidget(QLabel("周"))
        week_picker_layout.addStretch()
        self.category_input = QLineEdit()
        self.category_input.setMaxLength(50)
        self.category_input.setPlaceholderText("例如：健康、学习、工作")
        self.details_input = QTextEdit()
        self.details_input.setMaximumHeight(120)
        self.estimated_hours_input = QDoubleSpinBox()
        self.estimated_hours_input.setRange(0, 100000)
        self.estimated_hours_input.setDecimals(2)
        self.estimated_hours_input.setSingleStep(0.5)
        self.estimated_hours_input.setSuffix(" 小时")
        self.reward_score_input = QSpinBox()
        self.reward_score_input.setRange(0, 10000000)
        self.progress_input = QSpinBox()
        self.progress_input.setRange(0, 10000000)
        self.progress_input.setSuffix("%")
        self.completed_input = QCheckBox("已完成")
        self.accumulated_hours_label = QLabel(
            f"{goal['accumulated_hours']:.2f} 小时" if goal else "0.00 小时"
        )
        self._accumulated_hours = (
            float(goal["accumulated_hours"]) if goal else 0.0
        )
        self.earned_score_label = QLabel()
        self.earned_score_label.setObjectName("goalEarnedScore")
        self.form = form
        self.form_rows: dict[str, int] = {}
        for label, widget in (
            ("目标周期", self.period_input),
            ("关联更长期目标", self.parent_goal_input),
            ("目标题目 *", self.title_input),
            ("制定日期", self.created_date_input),
            ("开始日期", self.start_date_input),
            ("结束日期", self.end_date_input),
            ("目标周 *", week_picker),
            ("周期范围", self.week_range_label),
            ("目标类别 *", self.category_input),
            ("详细内容", self.details_input),
            ("预计工时", self.estimated_hours_input),
            ("奖励分数", self.reward_score_input),
            ("当前进度", self.progress_input),
            ("完成情况", self.completed_input),
            ("累计工时", self.accumulated_hours_label),
            ("获得分数", self.earned_score_label),
        ):
            form.addRow(label, widget)
            self.form_rows[label] = form.rowCount() - 1
        layout.addLayout(form)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.confirm_button = QPushButton("确定")
        self.back_button = QPushButton("返回")
        self.back_button.clicked.connect(self.reject)
        buttons.addWidget(self.confirm_button)
        buttons.addWidget(self.back_button)
        layout.addLayout(buttons)
        if goal:
            self.period_input.setCurrentText(goal["period"])
            self.title_input.setText(goal["title"])
            self.created_date_input.setDate(
                QDate.fromString(goal["created_date"], "yyyy-MM-dd")
            )
            self.start_date_input.setDate(
                QDate.fromString(goal["start_date"], "yyyy-MM-dd")
            )
            self.end_date_input.setDate(
                QDate.fromString(goal["end_date"], "yyyy-MM-dd")
            )
            self.category_input.setText(goal["category"])
            self.details_input.setPlainText(goal["details"])
            self.estimated_hours_input.setValue(goal["estimated_hours"])
            self.reward_score_input.setValue(goal["reward_score"])
            self.progress_input.setValue(goal["progress"])
            self.completed_input.setChecked(bool(goal["is_completed"]))
            if goal["period"] == "周":
                self._set_week_from_date(date.fromisoformat(goal["start_date"]))
        self._populate_week_options()
        self.refresh_parent_goal_options(
            goal["parent_goal_id"] if goal else None
        )
        self.period_input.currentTextChanged.connect(self._on_period_changed)
        self.week_year_input.valueChanged.connect(self._on_week_year_changed)
        self.week_input.currentIndexChanged.connect(self._update_week_range_label)
        self.reward_score_input.valueChanged.connect(
            self.refresh_earned_score_label
        )
        self.completed_input.toggled.connect(self.refresh_earned_score_label)
        self.refresh_earned_score_label()
        self._sync_goal_period_rows()

    def _on_period_changed(self, _period: str) -> None:
        self._sync_goal_period_rows()
        self.refresh_parent_goal_options()

    def _on_week_year_changed(self, _year: int) -> None:
        self._populate_week_options()

    def _populate_week_options(self, preferred_week: int | None = None) -> None:
        year = self.week_year_input.value()
        week_count = date(year, 12, 28).isocalendar().week
        if preferred_week is None:
            current = self.week_input.currentData()
            preferred_week = (
                int(current)
                if current is not None
                else date.today().isocalendar().week
            )
        preferred_week = min(max(int(preferred_week), 1), week_count)
        self.week_input.blockSignals(True)
        self.week_input.clear()
        for week in range(1, week_count + 1):
            self.week_input.addItem(f"第{week}周", week)
        index = self.week_input.findData(preferred_week)
        self.week_input.setCurrentIndex(max(0, index))
        self.week_input.blockSignals(False)
        self._update_week_range_label()

    def _update_week_range_label(self, _index: int | None = None) -> None:
        week = self.week_input.currentData()
        if week is None:
            self.week_range_label.setText("")
            return
        year = self.week_year_input.value()
        start = date.fromisocalendar(year, int(week), 1)
        end = date.fromisocalendar(year, int(week), 7)
        self.week_range_label.setText(
            f"开始日期：{start.isoformat()}　结束日期：{end.isoformat()}"
        )

    def _set_week_from_date(self, value: date) -> None:
        iso = value.isocalendar()
        self.week_year_input.setValue(iso.year)
        self._populate_week_options(preferred_week=iso.week)

    def _selected_week_range(self) -> tuple[date, date]:
        year = self.week_year_input.value()
        week = int(self.week_input.currentData() or 1)
        return (
            date.fromisocalendar(year, week, 1),
            date.fromisocalendar(year, week, 7),
        )

    def _sync_goal_period_rows(self) -> None:
        weekly = self.period_input.currentText() == "周"
        for label in ("开始日期", "结束日期"):
            self.form.setRowVisible(self.form_rows[label], not weekly)
        for label in ("目标周 *", "周期范围"):
            self.form.setRowVisible(self.form_rows[label], weekly)
        self._update_week_range_label()

    def refresh_earned_score_label(self) -> None:
        reward = (
            self.reward_score_input.value()
            if self.completed_input.isChecked()
            else -1
        )
        self.earned_score_label.setText(f"{self._accumulated_hours + reward:.2f} 分")

    def refresh_parent_goal_options(
        self, selected_goal_id: str | None = None
    ) -> None:
        try:
            goals = self.service.goals(include_archived=True)
        except sqlite3.Error as error:
            QMessageBox.warning(self, "读取关联目标失败", str(error))
            return
        if selected_goal_id is None:
            selected_goal_id = self.parent_goal_input.currentData()
        current_rank = GOAL_PERIODS.index(self.period_input.currentText())
        self.parent_goal_input.clear()
        self.parent_goal_input.addItem("不关联更长期目标", None)
        for candidate in goals:
            if candidate["id"] == self.goal_id:
                continue
            if candidate["archived"] and candidate["id"] != selected_goal_id:
                continue
            if candidate["period"] not in GOAL_PERIODS:
                continue
            if GOAL_PERIODS.index(candidate["period"]) <= current_rank:
                continue
            label = f"[{candidate['period']}] {candidate['title']}"
            self.parent_goal_input.addItem(label, candidate["id"])
        selected_index = self.parent_goal_input.findData(selected_goal_id)
        self.parent_goal_input.setCurrentIndex(max(0, selected_index))

    def goal_data(self) -> dict:
        period = self.period_input.currentText()
        if period == "周":
            start_date, end_date = self._selected_week_range()
        else:
            start_date = date.fromisoformat(
                self.start_date_input.date().toString("yyyy-MM-dd")
            )
            end_date = date.fromisoformat(
                self.end_date_input.date().toString("yyyy-MM-dd")
            )
        return {
            "period": period,
            "title": self.title_input.text(),
            "created_date": date.fromisoformat(
                self.created_date_input.date().toString("yyyy-MM-dd")
            ),
            "start_date": start_date,
            "end_date": end_date,
            "category": self.category_input.text(),
            "details": self.details_input.toPlainText(),
            "estimated_hours": self.estimated_hours_input.value(),
            "reward_score": self.reward_score_input.value(),
            "progress": self.progress_input.value(),
            "is_completed": self.completed_input.isChecked(),
            "parent_goal_id": self.parent_goal_input.currentData(),
        }


class HealthItemDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        item: dict | None = None,
        unit_locked: bool = False,
    ):
        super().__init__(parent)
        self.item_data_source = item
        self.unit_locked = unit_locked
        self.setWindowTitle("编辑健康项目" if item else "新增健康项目")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name_input = QLineEdit()
        self.name_input.setMaxLength(50)
        self.kind_group = QButtonGroup(self)
        self.reward_button = QPushButton("加分项")
        self.penalty_button = QPushButton("减分项")
        for button in (self.reward_button, self.penalty_button):
            button.setCheckable(True)
            button.setObjectName("healthKindToggle")
            self.kind_group.addButton(button)
        self.kind_group.setExclusive(True)
        self.reward_button.setChecked(True)
        kind_widget = QWidget()
        kind_layout = QHBoxLayout(kind_widget)
        kind_layout.setContentsMargins(0, 0, 0, 0)
        kind_layout.setSpacing(8)
        kind_layout.addWidget(self.reward_button)
        kind_layout.addWidget(self.penalty_button)
        kind_layout.addStretch()
        self.unit_input = QLineEdit()
        self.unit_input.setMaxLength(50)
        self.unit_input.setPlaceholderText("例如：公里、分钟、次")
        self.unit_amount_input = QDoubleSpinBox()
        self.unit_amount_input.setRange(1, 1_000_000)
        self.unit_amount_input.setDecimals(2)
        self.unit_amount_input.setSingleStep(1)
        self.unit_amount_input.setValue(1)
        self.points_input = QDoubleSpinBox()
        self.points_input.setRange(0, 1_000_000)
        self.points_input.setDecimals(2)
        self.points_input.setSuffix(" 分")
        self.note_input = QLineEdit()
        self.note_input.setMaxLength(200)
        self.sort_input = QSpinBox()
        self.sort_input.setRange(0, 100_000)
        self.hint_label = QLabel()
        self.hint_label.setWordWrap(True)
        self.lock_label = QLabel()
        self.lock_label.setWordWrap(True)
        for label, widget in (
            ("项目名称 *", self.name_input),
            ("类型", kind_widget),
            ("单位 *", self.unit_input),
            ("单位量 *", self.unit_amount_input),
            ("每单位分值", self.points_input),
            ("备注", self.note_input),
            ("排序", self.sort_input),
        ):
            form.addRow(label, widget)
        layout.addLayout(form)
        layout.addWidget(self.hint_label)
        layout.addWidget(self.lock_label)
        if item is not None:
            self.name_input.setText(item["name"])
            if item["kind"] == "reward":
                self.reward_button.setChecked(True)
            else:
                self.penalty_button.setChecked(True)
            self.unit_input.setText(item["unit_label"])
            self.unit_amount_input.setValue(float(item["unit_factor"]))
            self.points_input.setValue(float(item["unit_points"]))
            self.note_input.setText(item["note"])
            self.sort_input.setValue(int(item["sort_order"]))
            if unit_locked:
                self.reward_button.setEnabled(False)
                self.penalty_button.setEnabled(False)
                self.unit_input.setEnabled(False)
                self.unit_amount_input.setEnabled(False)
                self.lock_label.setText(
                    "该项目已有记录：单位、单位量和加减类型不可修改；"
                    "修改每单位分值只影响之后新增的记录。"
                )
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.confirm_button = QPushButton("确定")
        self.back_button = QPushButton("返回")
        self.back_button.clicked.connect(self.reject)
        self.confirm_button.clicked.connect(self._confirm)
        buttons.addWidget(self.confirm_button)
        buttons.addWidget(self.back_button)
        layout.addLayout(buttons)
        self.unit_input.textChanged.connect(self.update_hint)
        self.unit_amount_input.valueChanged.connect(self.update_hint)
        self.points_input.valueChanged.connect(self.update_hint)
        self.update_hint()

    def _confirm(self) -> None:
        try:
            name = self.name_input.text().strip()
            if not 1 <= len(name) <= 50:
                raise ValueError("项目名称必填，且不能超过 50 个字符")
            DiaryService._validate_health_unit_label(self.unit_input.text())
            DiaryService._validate_health_unit_amount(
                self.unit_amount_input.value()
            )
            DiaryService._validate_health_unit_points(self.points_input.value())
        except ValueError as error:
            QMessageBox.warning(self, "项目信息无效", str(error))
            return
        self.accept()

    def update_hint(self) -> None:
        try:
            label = DiaryService._validate_health_unit_label(
                self.unit_input.text()
            )
            amount = DiaryService._validate_health_unit_amount(
                self.unit_amount_input.value()
            )
        except ValueError:
            self.hint_label.setText(
                "单位填名称（如“公里”），单位量填数字（如 5），"
                "记录 10 公里时按 10 ÷ 5 × 分值计算。"
            )
            return
        self.hint_label.setText(
            f"每 {amount:g} {label} 得 {self.points_input.value():.2f} 分"
        )

    def data(self) -> dict:
        return {
            "name": self.name_input.text(),
            "kind": "reward" if self.reward_button.isChecked() else "penalty",
            "unit": self.unit_input.text(),
            "unit_amount": self.unit_amount_input.value(),
            "unit_points": self.points_input.value(),
            "note": self.note_input.text(),
            "sort_order": self.sort_input.value(),
        }


class HealthRecordDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        items: list[dict],
        record: dict | None = None,
    ):
        super().__init__(parent)
        self.items = {item["id"]: item for item in items}
        self.record = record
        self.setWindowTitle("编辑健康记录" if record else "新增健康记录")
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.item_combo = QComboBox()
        for item in items:
            kind = "加分" if item["kind"] == "reward" else "减分"
            self.item_combo.addItem(
                f"[{kind}] {item['name']}"
                f"（每 {item['unit_factor']:g} {item['unit_label']} "
                f"得 {item['unit_points']:.2f} 分）",
                item["id"],
            )
        self.quantity_input = QDoubleSpinBox()
        self.quantity_input.setRange(1, 1_000_000)
        self.quantity_input.setDecimals(2)
        self.quantity_input.setSingleStep(1)
        self.date_input = QDateEdit()
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        MainWindow._style_calendar(self.date_input)
        self.date_input.setDate(QDate.currentDate())
        self.time_input = QTimeEdit()
        self.time_input.setDisplayFormat("HH:mm")
        self.time_input.setTime(QTime.currentTime())
        self.note_input = QLineEdit()
        self.note_input.setMaxLength(200)
        self.preview_label = QLabel()
        for label, widget in (
            ("项目", self.item_combo),
            ("日期", self.date_input),
            ("时间", self.time_input),
            ("数量", self.quantity_input),
            ("备注", self.note_input),
        ):
            form.addRow(label, widget)
        layout.addLayout(form)
        layout.addWidget(self.preview_label)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.confirm_button = QPushButton("确定")
        self.back_button = QPushButton("返回")
        self.back_button.clicked.connect(self.reject)
        self.confirm_button.clicked.connect(self.accept)
        buttons.addWidget(self.confirm_button)
        buttons.addWidget(self.back_button)
        layout.addLayout(buttons)
        if record is not None:
            index = self.item_combo.findData(record["item_id"])
            if index >= 0:
                self.item_combo.setCurrentIndex(index)
            self.item_combo.setEnabled(False)
            self.quantity_input.setValue(float(record["quantity"]))
            moment = parse_datetime(record["occurred_at"])
            self.date_input.setDate(
                QDate(moment.year, moment.month, moment.day)
            )
            self.time_input.setTime(QTime(moment.hour, moment.minute))
            self.note_input.setText(record["note"])
        self.item_combo.currentIndexChanged.connect(self.refresh_rate)
        self.quantity_input.valueChanged.connect(self.refresh_rate)
        self.refresh_rate()

    def _rate(self) -> tuple[float, float, str, str] | None:
        if self.record is not None:
            return (
                float(self.record["unit_factor"]),
                float(self.record["unit_points"]),
                self.record["kind"],
                self.record["unit_label"],
            )
        item = self.items.get(self.item_combo.currentData())
        if item is None:
            return None
        return (
            float(item["unit_factor"]),
            float(item["unit_points"]),
            item["kind"],
            item["unit_label"],
        )

    def refresh_rate(self) -> None:
        rate = self._rate()
        if rate is None:
            self.preview_label.setText("请选择项目")
            return
        factor, unit_points, kind, unit_label = rate
        self.quantity_input.setSuffix(f" {unit_label}")
        points = (
            self.quantity_input.value() / factor * unit_points
            * (1 if kind == "reward" else -1)
        )
        self.preview_label.setText(f"本记录将 {points:+.2f} 分")

    def data(self) -> dict:
        day = self.date_input.date()
        moment_time = self.time_input.time()
        moment = datetime(
            day.year(),
            day.month(),
            day.day(),
            moment_time.hour(),
            moment_time.minute(),
            tzinfo=datetime.now().astimezone().tzinfo,
        )
        return {
            "item_id": self.item_combo.currentData(),
            "quantity": self.quantity_input.value(),
            "occurred_at": moment.isoformat(timespec="seconds"),
            "note": self.note_input.text(),
        }


class HealthWindow(QDialog):
    def __init__(self, parent: QWidget, service: DiaryService):
        super().__init__(parent)
        self.service = service
        self.health_items_cache: list[dict] = []
        self.day_data: dict = {}
        self.setWindowTitle("健康管理")
        self.resize(1000, 720)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._build_records_tab(), "记录")
        tabs.addTab(self._build_items_tab(), "加减分项")
        tabs.addTab(self._build_stats_tab(), "统计")
        layout.addWidget(tabs, 1)
        self.refresh_items()
        self.refresh_day()
        self.refresh_items_table()
        self.refresh_stats()

    # -- 记录页 -------------------------------------------------------
    def _build_records_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        form_box = QWidget()
        grid = QGridLayout(form_box)
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        MainWindow._style_calendar(self.date_edit)
        self.date_edit.setDate(QDate.currentDate())
        self.item_combo = QComboBox()
        self.item_combo.setMinimumWidth(320)
        self.quantity_input = QDoubleSpinBox()
        self.quantity_input.setRange(1, 1_000_000)
        self.quantity_input.setDecimals(2)
        self.quantity_input.setSingleStep(1)
        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        self.time_edit.setTime(QTime.currentTime())
        self.note_input = QLineEdit()
        self.note_input.setMaxLength(200)
        self.preview_label = QLabel()
        self.add_button = QPushButton("添加记录")
        grid.setColumnMinimumWidth(0, 100)
        grid.setColumnMinimumWidth(2, 100)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        grid.addWidget(QLabel("日期"), 0, 0, alignment=Qt.AlignHCenter | Qt.AlignVCenter)
        grid.addWidget(self.date_edit, 0, 1)
        grid.addWidget(QLabel("时间"), 0, 2, alignment=Qt.AlignHCenter | Qt.AlignVCenter)
        grid.addWidget(self.time_edit, 0, 3)
        grid.addWidget(QLabel("项目"), 1, 0, alignment=Qt.AlignHCenter | Qt.AlignVCenter)
        grid.addWidget(self.item_combo, 1, 1)
        grid.addWidget(QLabel("数量"), 1, 2, alignment=Qt.AlignHCenter | Qt.AlignVCenter)
        grid.addWidget(self.quantity_input, 1, 3)
        grid.addWidget(QLabel("备注"), 2, 0, alignment=Qt.AlignHCenter | Qt.AlignVCenter)
        grid.addWidget(self.note_input, 2, 1)
        grid.addWidget(self.add_button, 2, 3)
        layout.addWidget(form_box)
        layout.addWidget(self.preview_label, alignment=Qt.AlignHCenter | Qt.AlignVCenter)
        self.records_table = QTableWidget(0, 5)
        self.records_table.setHorizontalHeaderLabels(
            ["时间", "项目", "数量", "得分", "备注"]
        )
        self.records_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.records_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.records_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.records_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        layout.addWidget(self.records_table, 1)
        self.day_summary_label = QLabel()
        layout.addWidget(self.day_summary_label)
        buttons = QHBoxLayout()
        self.edit_record_button = QPushButton("编辑记录")
        self.delete_record_button = QPushButton("删除记录")
        buttons.addWidget(self.edit_record_button)
        buttons.addWidget(self.delete_record_button)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.date_edit.dateChanged.connect(self.refresh_day)
        self.item_combo.currentIndexChanged.connect(self.update_preview)
        self.quantity_input.valueChanged.connect(self.update_preview)
        self.add_button.clicked.connect(self.add_record)
        self.edit_record_button.clicked.connect(self.edit_record)
        self.delete_record_button.clicked.connect(self.delete_record)
        return page

    def refresh_items(self) -> None:
        selected = self.item_combo.currentData()
        try:
            self.health_items_cache = self.service.health_items()
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "读取健康项目失败", str(error))
            return
        self.item_combo.blockSignals(True)
        self.item_combo.clear()
        for item in self.health_items_cache:
            kind = "加分" if item["kind"] == "reward" else "减分"
            self.item_combo.addItem(
                f"[{kind}] {item['name']}"
                f"（每 {item['unit_factor']:g} {item['unit_label']} "
                f"得 {item['unit_points']:.2f} 分）",
                item["id"],
            )
        index = self.item_combo.findData(selected)
        if index >= 0:
            self.item_combo.setCurrentIndex(index)
        self.item_combo.blockSignals(False)
        self.add_button.setEnabled(bool(self.health_items_cache))
        self.update_preview()

    def update_preview(self) -> None:
        item = next(
            (
                candidate
                for candidate in self.health_items_cache
                if candidate["id"] == self.item_combo.currentData()
            ),
            None,
        )
        if item is None:
            self.preview_label.setText("暂无健康项目，请先在“项目设置”中新增。")
            return
        points = (
            self.quantity_input.value()
            / item["unit_factor"]
            * item["unit_points"]
            * (1 if item["kind"] == "reward" else -1)
        )
        self.quantity_input.setSuffix(f" {item['unit_label']}")
        self.preview_label.setText(f"本记录将 {points:+.2f} 分")

    def refresh_day(self) -> None:
        day = self.date_edit.date().toPython()
        try:
            self.day_data = self.service.health_daily(day)
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "读取健康记录失败", str(error))
            return
        data = self.day_data
        self.day_summary_label.setText(
            f"{data['record_count']} 条记录：净分 {data['score']:+.2f}　加分 {data['reward_points']:+.2f}　"
            f"减分 {data['penalty_points']:+.2f}"
        )
        records = data["records"]
        self.records_table.setRowCount(len(records))
        for row, record in enumerate(records):
            moment = parse_datetime(record["occurred_at"])
            values = [
                moment.strftime("%H:%M"),
                record["item_name"],
                f"{record['quantity']:g} {record['unit_label']}",
                f"{record['points']:+.2f}",
                record["note"],
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, record["id"])
                self.records_table.setItem(row, column, item)

    def add_record(self) -> None:
        item_id = self.item_combo.currentData()
        if not item_id:
            QMessageBox.information(self, "新增健康记录", "请先选择项目。")
            return
        day = self.date_edit.date()
        moment_time = self.time_edit.time()
        occurred = datetime(
            day.year(),
            day.month(),
            day.day(),
            moment_time.hour(),
            moment_time.minute(),
            tzinfo=datetime.now().astimezone().tzinfo,
        ).isoformat(timespec="seconds")
        try:
            self.service.add_health_record(
                item_id,
                self.quantity_input.value(),
                occurred,
                self.note_input.text(),
            )
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "新增健康记录失败", str(error))
            return
        self.note_input.clear()
        self.refresh_day()

    def edit_record(self) -> None:
        row = self.records_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "编辑记录", "请先选择一条记录。")
            return
        record_id = self.records_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        record = next(
            (
                candidate
                for candidate in self.day_data.get("records", [])
                if candidate["id"] == record_id
            ),
            None,
        )
        if record is None:
            self.refresh_day()
            return
        try:
            dialog_items = self.service.health_items(include_archived=True)
        except (ValueError, RuntimeError, sqlite3.Error):
            dialog_items = self.health_items_cache
        dialog = HealthRecordDialog(self, dialog_items, record)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        data = dialog.data()
        try:
            self.service.update_health_record(
                record_id,
                quantity=data["quantity"],
                occurred_at=data["occurred_at"],
                note=data["note"],
            )
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "编辑健康记录失败", str(error))
            return
        self.refresh_day()

    def delete_record(self) -> None:
        row = self.records_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "删除记录", "请先选择一条记录。")
            return
        record_id = self.records_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if QMessageBox.question(
            self, "删除记录", "确定删除这条健康记录吗？此操作不可撤销。"
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.service.delete_health_record(record_id)
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "删除健康记录失败", str(error))
            return
        self.refresh_day()

    # -- 项目设置页 ---------------------------------------------------
    def _build_items_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.items_table = QTableWidget(0, 6)
        self.items_table.setHorizontalHeaderLabels(
            ["名称", "单位", "类型", "每单位分值", "状态", "备注"]
        )
        self.items_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.items_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.items_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.items_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        layout.addWidget(self.items_table, 1)
        buttons = QHBoxLayout()
        self.add_item_button = QPushButton("新增项目")
        self.edit_item_button = QPushButton("编辑项目")
        self.archive_item_button = QPushButton("归档/恢复")
        self.delete_item_button = QPushButton("删除项目")
        for button in (
            self.add_item_button,
            self.edit_item_button,
            self.archive_item_button,
            self.delete_item_button,
        ):
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.add_item_button.clicked.connect(self.add_health_item)
        self.edit_item_button.clicked.connect(self.edit_health_item)
        self.archive_item_button.clicked.connect(self.archive_health_item)
        self.delete_item_button.clicked.connect(self.delete_health_item)
        return page

    def refresh_items_table(self) -> None:
        try:
            items = self.service.health_items(include_archived=True)
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "读取健康项目失败", str(error))
            return
        self.items_table.setRowCount(len(items))
        for row, item in enumerate(items):
            values = [
                item["name"],
                f"{item['unit_factor']:g} {item['unit_label']}",
                "加" if item["kind"] == "reward" else "减",
                f"{item['unit_points']:.2f} 分",
                "已归档" if item["archived"] else "启用",
                item["note"],
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if column == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, item["id"])
                self.items_table.setItem(row, column, cell)

    def _selected_item(self) -> dict | None:
        row = self.items_table.currentRow()
        if row < 0:
            return None
        item_id = self.items_table.item(row, 0).data(
            Qt.ItemDataRole.UserRole
        )
        return next(
            (
                item
                for item in self.service.health_items(include_archived=True)
                if item["id"] == item_id
            ),
            None,
        )

    def add_health_item(self) -> None:
        dialog = HealthItemDialog(self, None)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.service.create_health_item(**dialog.data())
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "新增健康项目失败", str(error))
            return
        self.refresh_items()
        self.refresh_items_table()
        self.refresh_stats()

    def edit_health_item(self) -> None:
        item = self._selected_item()
        if item is None:
            QMessageBox.information(self, "编辑项目", "请先选择一个项目。")
            return
        record_count = len(
            self.service.health_records(None, None, None, item["id"])
        )
        dialog = HealthItemDialog(self, item, unit_locked=record_count > 0)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.service.update_health_item(item["id"], **dialog.data())
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "编辑健康项目失败", str(error))
            return
        self.refresh_items()
        self.refresh_items_table()
        self.refresh_day()
        self.refresh_stats()

    def archive_health_item(self) -> None:
        item = self._selected_item()
        if item is None:
            QMessageBox.information(self, "归档/恢复项目", "请先选择一个项目。")
            return
        try:
            self.service.archive_health_item(item["id"], not item["archived"])
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "更新项目状态失败", str(error))
            return
        self.refresh_items()
        self.refresh_items_table()
        self.refresh_day()
        self.refresh_stats()

    def delete_health_item(self) -> None:
        item = self._selected_item()
        if item is None:
            QMessageBox.information(self, "删除项目", "请先选择一个项目。")
            return
        if QMessageBox.question(
            self,
            "删除项目",
            "确定删除这个健康项目吗？已有记录的项目只能归档。",
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.service.delete_health_item(item["id"])
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "删除健康项目失败", str(error))
            return
        self.refresh_items()
        self.refresh_items_table()
        self.refresh_day()
        self.refresh_stats()

    # -- 统计页 -------------------------------------------------------
    def _build_stats_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        controls = QHBoxLayout()
        self.stats_mode = QComboBox()
        self.stats_mode.addItem("按日", "day")
        self.stats_mode.addItem("按周", "week")
        self.stats_date = QDateEdit()
        self.stats_date.setCalendarPopup(True)
        self.stats_date.setDisplayFormat("yyyy-MM-dd")
        MainWindow._style_calendar(self.stats_date)
        self.stats_date.setDate(QDate.currentDate())
        self.stats_year = QSpinBox()
        self.stats_year.setRange(2000, 2100)
        self.stats_year.setValue(QDate.currentDate().year())
        self.stats_week = QComboBox()
        self.stats_export_button = QPushButton("导出健康报告")
        controls.addWidget(QLabel("范围"))
        controls.addWidget(self.stats_mode)
        controls.addWidget(self.stats_date)
        controls.addWidget(self.stats_year)
        controls.addWidget(self.stats_week)
        self.stretch_label = QLabel()
        controls.addWidget(self.stretch_label, 1)
        controls.addWidget(self.stats_export_button)
        layout.addLayout(controls)
        self.stats_summary_label = QLabel()
        layout.addWidget(self.stats_summary_label)
        self.stats_table = QTableWidget(0, 5)
        self.stats_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.stats_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        layout.addWidget(self.stats_table, 1)
        self.stats_mode.currentIndexChanged.connect(self.on_stats_mode_changed)
        self.stats_date.dateChanged.connect(self.refresh_stats)
        self.stats_year.valueChanged.connect(self.populate_health_weeks)
        self.stats_week.currentIndexChanged.connect(self.refresh_stats)
        self.stats_export_button.clicked.connect(self.export_health_report)
        self.populate_health_weeks()
        self.on_stats_mode_changed()
        return page

    def populate_health_weeks(self, _value: int | None = None) -> None:
        year = self.stats_year.value()
        week_count = date(year, 12, 28).isocalendar().week
        current = self.stats_week.currentData()
        preferred = int(current) if current is not None else date.today().isocalendar().week
        preferred = min(max(preferred, 1), week_count)
        self.stats_week.blockSignals(True)
        self.stats_week.clear()
        for week in range(1, week_count + 1):
            self.stats_week.addItem(f"第{week}周", week)
        index = self.stats_week.findData(preferred)
        self.stats_week.setCurrentIndex(max(0, index))
        self.stats_week.blockSignals(False)
        self.refresh_stats()

    def on_stats_mode_changed(self, _index: int | None = None) -> None:
        weekly = self.stats_mode.currentData() == "week"
        self.stats_date.setVisible(not weekly)
        self.stats_year.setVisible(weekly)
        self.stats_week.setVisible(weekly)
        self.refresh_stats()

    def _selected_week_range(self) -> tuple[date, date]:
        year = self.stats_year.value()
        week = int(self.stats_week.currentData() or 1)
        return (
            date.fromisocalendar(year, week, 1),
            date.fromisocalendar(year, week, 7),
        )

    def refresh_stats(self, *_args) -> None:
        if self.stats_mode.currentData() == "week":
            start, end = self._selected_week_range()
            iso = start.isocalendar()
            try:
                data = self.service.health_weekly(
                    f"{iso[0]}-W{iso[1]:02d}", f"{iso[0]}-W{iso[1]:02d}"
                )
            except (ValueError, RuntimeError, sqlite3.Error) as error:
                QMessageBox.warning(self, "读取健康周统计失败", str(error))
                return
            week = data["weeks"][0]
            self.stats_summary_label.setText(
                f"周分数 {week['score']:+.2f}　加分 {week['reward_points']:+.2f}　"
                f"减分 {week['penalty_points']:+.2f}"
            )
            self.stats_table.setColumnCount(5)
            self.stats_table.setHorizontalHeaderLabels(
                ["日期", "加分", "减分", "净分", "记录数"]
            )
            self.stats_table.setRowCount(len(week["days"]))
            for row, day in enumerate(week["days"]):
                values = [
                    day["date"],
                    f"{day['reward_points']:+.2f}",
                    f"{day['penalty_points']:+.2f}",
                    f"{day['score']:+.2f}",
                    str(day["record_count"]),
                ]
                for column, value in enumerate(values):
                    self.stats_table.setItem(
                        row, column, QTableWidgetItem(value)
                    )
            return
        day = self.stats_date.date().toPython()
        try:
            data = self.service.health_daily(day)
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "读取健康日统计失败", str(error))
            return
        self.stats_summary_label.setText(
            f"净分 {data['score']:+.2f}　加分 {data['reward_points']:+.2f}　"
            f"减分 {data['penalty_points']:+.2f}"
        )
        self.stats_table.setColumnCount(4)
        self.stats_table.setHorizontalHeaderLabels(
            ["项目", "次数", "数量", "得分"]
        )
        self.stats_table.setRowCount(len(data["items"]))
        for row, item in enumerate(data["items"]):
            values = [
                item["name"],
                str(item["count"]),
                f"{item['quantity']:g} {item['unit_label']}",
                f"{item['points']:+.2f}",
            ]
            for column, value in enumerate(values):
                self.stats_table.setItem(row, column, QTableWidgetItem(value))

    def export_health_report(self) -> None:
        if self.stats_mode.currentData() == "week":
            start, end = self._selected_week_range()
        else:
            start = end = self.stats_date.date().toPython()
        path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "导出健康报告",
            f"健康报告_{start.isoformat()}_{end.isoformat()}.xlsx",
            "Excel 文件 (*.xlsx)",
        )
        if not path:
            return
        try:
            if getattr(self.service, "is_remote", False):
                payload = self.service.health_report_bytes(start, end)
            else:
                from .web import xlsx_workbook

                payload = xlsx_workbook(
                    self.service.health_report_sheets(start, end)
                )
            Path(path).write_bytes(payload)
        except (ValueError, RuntimeError, sqlite3.Error, OSError) as error:
            QMessageBox.warning(self, "导出健康报告失败", str(error))
            return
        QMessageBox.information(self, "导出健康报告", f"已导出：{path}")


class SystemSettingsDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        always_on_top: bool,
        wake_shortcut: str,
    ):
        super().__init__(parent)
        self.setWindowTitle("系统设置")
        self.setMinimumWidth(320)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)
        form = QFormLayout()
        form.setContentsMargins(6, 6, 6, 6)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)
        self.always_on_top_input = QCheckBox("窗口置顶")
        self.always_on_top_input.setChecked(always_on_top)
        self.wake_shortcut_input = QKeySequenceEdit()
        self.wake_shortcut_input.setObjectName("wakeShortcutInput")
        self.wake_shortcut_input.setMaximumSequenceLength(1)
        self.wake_shortcut_input.setKeySequence(
            QKeySequence(
                wake_shortcut, QKeySequence.SequenceFormat.PortableText
            )
        )
        self.version_label = QLabel(__version__)
        self.version_label.setObjectName("softwareVersionLabel")
        form.addRow("软件版本", self.version_label)
        form.addRow("窗口显示", self.always_on_top_input)
        form.addRow("全局唤醒快捷键", self.wake_shortcut_input)
        layout.addLayout(form)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.save_button = QPushButton("保存")
        self.cancel_button = QPushButton("取消")
        self.save_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.cancel_button)
        buttons.addStretch()
        layout.addLayout(buttons)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowDeactivate and self.isVisible():
            self.reject()


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def format_log_duration(seconds: int) -> str:
    total_minutes = max(0, int(seconds)) // 60
    hours, minutes = divmod(total_minutes, 60)
    return f"{hours:02d}:{minutes:02d}"


class MainWindow(QMainWindow):
    def __init__(self, service: DiaryService, statistics_url: str):
        super().__init__()
        self.service = service
        self.statistics_url = statistics_url
        self.setWindowTitle("个人管理系统")
        self.setWindowIcon(QIcon(str(Path(__file__).parent / "assets" / "logo.svg")))
        self.resize(880, 760)
        self._deadline_notified_task: str | None = None
        try:
            self._always_on_top = (
                service.get_setting("always_on_top", "0") == "1"
            )
            self._wake_shortcut = service.get_setting(
                "wake_shortcut", DEFAULT_WAKE_SHORTCUT
            )
        except RuntimeError:
            self._always_on_top = False
            self._wake_shortcut = DEFAULT_WAKE_SHORTCUT
        self._wake_hotkey_manager: GlobalHotkeyManager | None = None

        central = QWidget()
        central.setObjectName("mainRoot")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(22, 18, 22, 22)
        root.setSpacing(14)

        header = QHBoxLayout()
        logo_label = QLabel()
        logo_label.setPixmap(self.windowIcon().pixmap(40, 40))
        logo_label.setAccessibleName("个人管理系统 Logo")
        status_prefix = QLabel("当前状态：")
        status_prefix.setObjectName("appTitle")
        header.addWidget(status_prefix)
        self.current_status_label = QLabel()
        self.current_status_label.setObjectName("currentStatus")
        self.current_status_label.setTextFormat(Qt.TextFormat.PlainText)
        header.addWidget(self.current_status_label)
        header.addStretch()
        remote_mode = bool(getattr(service, "is_remote", False))
        self.mode_indicator = QWidget()
        self.mode_indicator.setObjectName("modeIndicator")
        self.mode_indicator.setProperty(
            "mode", "remote" if remote_mode else "local"
        )
        self.mode_indicator.setAccessibleName(
            "远程数据" if remote_mode else "本地数据"
        )
        self.mode_indicator.setToolTip(
            f"当前使用远程服务器：{getattr(service, 'base_url', '')}"
            if remote_mode
            else "当前使用本地数据库"
        )
        mode_layout = QHBoxLayout(self.mode_indicator)
        mode_layout.setContentsMargins(8, 2, 8, 2)
        mode_layout.setSpacing(4)
        self.mode_icon_label = QLabel()
        self.mode_icon_label.setObjectName("modeIcon")
        mode_icon = self.style().standardIcon(
            QStyle.StandardPixmap.SP_DriveNetIcon
            if remote_mode
            else QStyle.StandardPixmap.SP_ComputerIcon
        )
        self.mode_icon_label.setPixmap(mode_icon.pixmap(16, 16))
        self.mode_text_label = QLabel("远程" if remote_mode else "本地")
        self.mode_text_label.setObjectName("modeText")
        mode_layout.addWidget(self.mode_icon_label)
        mode_layout.addWidget(self.mode_text_label)
        header.addWidget(self.mode_indicator)
        self.settings_button = QPushButton("系统设置")
        self.settings_button.clicked.connect(self.open_system_settings)
        header.addWidget(self.settings_button)
        self.stats_button = QPushButton("查看统计")
        self.stats_button.clicked.connect(self.open_statistics)
        header.addWidget(self.stats_button)
        self.goals_button = QPushButton("目标管理")
        self.goals_button.clicked.connect(self.open_goal_manager)
        header.addWidget(self.goals_button)
        self.health_button = QPushButton("健康管理")
        self.health_button.clicked.connect(self.open_health_manager)
        header.addWidget(self.health_button)
        root.addLayout(header)

        weekly_goals_panel = QWidget()
        weekly_goals_panel.setObjectName("weeklyGoalsPanel")
        weekly_goals_panel.setMinimumHeight(100)
        weekly_goals_layout = QHBoxLayout(weekly_goals_panel)
        weekly_goals_layout.setContentsMargins(16, 10, 16, 10)
        weekly_goals_layout.setSpacing(12)
        self.weekly_score_card = QWidget()
        self.weekly_score_card.setObjectName("weeklyScoreCard")
        self.weekly_score_card.setFixedSize(80, 80)
        self.weekly_score_card.setAccessibleName("本周分数")
        score_layout = QVBoxLayout(self.weekly_score_card)
        score_layout.setContentsMargins(3, 3, 3, 3)
        score_layout.setSpacing(2)
        score_title_label = QLabel("本周分数")
        score_title_label.setObjectName("weeklyScoreTitle")
        score_title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        score_layout.addWidget(score_title_label, 1)
        self.weekly_score_value_label = QLabel("0.00")
        self.weekly_score_value_label.setObjectName("weeklyScoreValue")
        self.weekly_score_value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        score_layout.addWidget(self.weekly_score_value_label)
        weekly_goals_layout.addWidget(self.weekly_score_card)
        weekly_goals_content = QWidget()
        self.weekly_goals_grid = QGridLayout(weekly_goals_content)
        self.weekly_goals_grid.setContentsMargins(0, 0, 0, 0)
        self.weekly_goals_grid.setHorizontalSpacing(6)
        self.weekly_goals_grid.setVerticalSpacing(6)
        weekly_goals_layout.addWidget(weekly_goals_content, 1)
        root.addWidget(weekly_goals_panel)

        status_panel = QWidget()
        status_panel.setObjectName("statusPanel")
        status_layout = QVBoxLayout(status_panel)
        status_layout.setContentsMargins(20, 16, 20, 16)
        status_layout.setSpacing(6)
        self.timer_label = QLabel()
        self.timer_label.setObjectName("timerLabel")
        status_layout.addWidget(self.timer_label)
        self.countdown_label = QLabel()
        self.countdown_label.setObjectName("countdownLabel")
        status_layout.addWidget(self.countdown_label)
        self.task_info_label = QLabel()
        self.task_info_label.setWordWrap(True)
        self.task_info_label.setStyleSheet("font-size: 15px;")
        status_layout.addWidget(self.task_info_label)
        root.addWidget(status_panel)
        self.completion_widget = QWidget()
        self.completion_widget.setObjectName("taskPanel")
        completion_layout = QVBoxLayout(self.completion_widget)
        completion_layout.setContentsMargins(16, 14, 16, 14)
        completion_layout.setSpacing(8)
        completion_title = QLabel("完成情况")
        completion_title.setObjectName("sectionTitle")
        completion_layout.addWidget(completion_title)
        self.completion_input = QTextEdit()
        self.completion_input.setPlaceholderText("记录已完成内容或未完成原因，记得保存过程文件！")
        self.completion_input.setMaximumHeight(110)
        self.completion_input.textChanged.connect(self.queue_completion_save)
        completion_layout.addWidget(self.completion_input)
        self.completion_save_status = QLabel()
        self.completion_save_status.setStyleSheet("color: #647184;")
        completion_layout.addWidget(self.completion_save_status)
        self.completed_checkbox = QCheckBox("任务已完成")
        self.completed_checkbox.toggled.connect(self.persist_task_completed)
        completion_layout.addWidget(self.completed_checkbox)
        root.addWidget(self.completion_widget)

        self.form_widget = QWidget()
        self.form_widget.setObjectName("taskPanel")
        form = QFormLayout(self.form_widget)
        form.setContentsMargins(18, 14, 18, 14)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        self.name_input = QComboBox()
        self.name_input.setObjectName("taskNameInput")
        self.name_input.setEditable(True)
        self.name_input.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.name_input.lineEdit().setMaxLength(50)
        self.name_input.lineEdit().setPlaceholderText("输入任务名称或选择当天未完成任务")
        self.description_input = QTextEdit()
        self.description_input.setMaximumHeight(90)
        self.plan_input = QComboBox()
        self.plan_input.setObjectName("taskGoalInput")
        self.estimate_input = QSpinBox()
        self.estimate_input.setRange(0, 1440)
        self.estimate_input.setSingleStep(30)
        self.estimate_input.setSpecialValueText("不设置")
        form.addRow("任务名 *", self.name_input)
        form.addRow("具体描述", self.description_input)
        form.addRow("相关计划", self.plan_input)
        form.addRow("预计时间（分钟）", self.estimate_input)
        root.addWidget(self.form_widget)

        actions = QHBoxLayout()
        self.start_task_button = QPushButton("执行")
        self.start_task_button.setProperty("statusColor", "execute")
        self.start_task_button.clicked.connect(self.open_execute_dialog)
        self.schedule_button = QPushButton("开始调度")
        self.schedule_button.setProperty("statusColor", "schedule")
        self.schedule_button.clicked.connect(lambda: self.transition("SCHEDULE"))
        self.biological_button = QPushButton("生理起居")
        self.biological_button.setProperty("statusColor", "biological")
        self.biological_button.clicked.connect(
            lambda: self.open_rest_dialog("生理起居")
        )
        self.consumer_button = QPushButton("消费者")
        self.consumer_button.setProperty("statusColor", "consumer")
        self.consumer_button.clicked.connect(
            lambda: self.open_rest_dialog("消费者")
        )
        actions.addWidget(self.start_task_button)
        actions.addWidget(self.schedule_button)
        actions.addWidget(self.biological_button)
        actions.addWidget(self.consumer_button)
        actions.addStretch()
        root.addLayout(actions)

        logs_panel = QWidget()
        logs_panel.setObjectName("logsPanel")
        logs_layout = QVBoxLayout(logs_panel)
        logs_layout.setContentsMargins(16, 14, 16, 14)
        logs_layout.setSpacing(8)
        logs_title = QLabel("日志")
        logs_title.setObjectName("sectionTitle")
        logs_layout.addWidget(logs_title)
        log_filter = QHBoxLayout()
        log_filter.setSpacing(8)
        self.log_start_date = FlatDateEdit()
        self.log_start_date.setCalendarPopup(True)
        self._style_calendar(self.log_start_date)
        self.log_start_date.setDisplayFormat("yyyy-MM-dd")
        self.log_start_date.setDate(QDate.currentDate().addDays(-6))
        self.log_start_date.setMinimumWidth(146)
        self.log_start_date.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.log_end_date = FlatDateEdit()
        self.log_end_date.setCalendarPopup(True)
        self._style_calendar(self.log_end_date)
        self.log_end_date.setDisplayFormat("yyyy-MM-dd")
        self.log_end_date.setDate(QDate.currentDate())
        self.log_end_date.setMinimumWidth(146)
        self.log_end_date.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.log_query_button = QPushButton("查询")
        self.log_query_button.clicked.connect(
            lambda: self.refresh_logs(show_invalid_warning=True)
        )
        log_filter.addWidget(QLabel("起始日期"))
        log_filter.addWidget(self.log_start_date)
        log_filter.addWidget(QLabel("结束日期"))
        log_filter.addWidget(self.log_end_date)
        log_filter.addWidget(self.log_query_button)
        log_filter.addStretch()
        logs_layout.addLayout(log_filter)
        self.log_list = QListWidget()
        self.log_list.setAlternatingRowColors(True)
        logs_layout.addWidget(self.log_list, 1)
        root.addWidget(logs_panel, 1)

        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh_timer)
        self.timer.start()
        self.completion_save_timer = QTimer(self)
        self.completion_save_timer.setSingleShot(True)
        self.completion_save_timer.setInterval(500)
        self.completion_save_timer.timeout.connect(self.persist_completion_notes)
        self.remote_timer: QTimer | None = None
        if getattr(self.service, "is_remote", False):
            self.remote_timer = QTimer(self)
            self.remote_timer.setInterval(2000)
            self.remote_timer.timeout.connect(self.refresh_remote_state)
            self.remote_timer.start()
        self.connection_dialog: QMessageBox | None = None
        self.setStyleSheet(DESKTOP_STYLESHEET)
        self.refresh_all()
        self._apply_pin(self._always_on_top)

    @staticmethod
    def _style_calendar(date_edit: QDateEdit) -> None:
        calendar = date_edit.calendarWidget()
        calendar.setStyleSheet(CALENDAR_STYLESHEET)
        calendar.setVerticalHeaderFormat(
            QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader
        )
        calendar.setHorizontalHeaderFormat(
            QCalendarWidget.HorizontalHeaderFormat.ShortDayNames
        )
        calendar.setGridVisible(False)

    @staticmethod
    def _goal_plan_label(goal: dict) -> str:
        return f"[{goal['period']}] {goal['title']}"

    @staticmethod
    def _most_specific_goals(goals: list[dict]) -> list[dict]:
        """只保留最具体的目标：含有其他候选下级目标的目标不显示。"""
        candidate_ids = {goal["id"] for goal in goals}
        parent_ids = {
            goal.get("parent_goal_id")
            for goal in goals
            if goal.get("parent_goal_id") in candidate_ids
        }
        return [goal for goal in goals if goal["id"] not in parent_ids]

    def populate_goal_plans(
        self, combo: QComboBox, include_parent_goals: bool = True
    ) -> None:
        goals = self.service.goals()
        if not include_parent_goals:
            goals = self._most_specific_goals(goals)
        selected_goal_id = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("不关联目标", None)
        for goal in goals:
            combo.addItem(self._goal_plan_label(goal), goal["id"])
        selected_index = combo.findData(selected_goal_id)
        combo.setCurrentIndex(max(0, selected_index))
        combo.blockSignals(False)

    def initialize_wake_hotkey(self) -> None:
        if self._wake_hotkey_manager is not None:
            return
        app = QApplication.instance()
        if app is None:
            raise RuntimeError("Qt 应用尚未初始化，无法注册全局快捷键")
        try:
            self._wake_hotkey_manager = GlobalHotkeyManager(app, self.wake_window)
            self._wake_shortcut = self._wake_hotkey_manager.set_shortcut(
                self._wake_shortcut
            )
        except (OSError, ValueError, RuntimeError) as error:
            QMessageBox.warning(self, "全局快捷键不可用", str(error))

    def release_wake_hotkey(self) -> None:
        if self._wake_hotkey_manager is not None:
            manager = self._wake_hotkey_manager
            self._wake_hotkey_manager = None
            manager.close()

    def wake_window(self) -> None:
        active_window = QApplication.activeWindow()
        if (
            self.isActiveWindow()
            or active_window is self
            or (
                active_window is not None
                and self.isAncestorOf(active_window)
            )
        ):
            self.showMinimized()
            return
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def open_system_settings(self) -> None:
        dialog = SystemSettingsDialog(
            self, self._always_on_top, self._wake_shortcut
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            sequence = dialog.wake_shortcut_input.keySequence()
            shortcut, _, _ = parse_global_hotkey(sequence)
            self._save_system_settings(
                dialog.always_on_top_input.isChecked(), shortcut
            )
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(dialog, "系统设置保存失败", str(error))

    def _save_system_settings(
        self, always_on_top: bool, wake_shortcut: str
    ) -> None:
        previous_registered_shortcut = None
        if self._wake_hotkey_manager is not None:
            previous_registered_shortcut = self._wake_hotkey_manager.shortcut
            wake_shortcut = self._wake_hotkey_manager.set_shortcut(wake_shortcut)
        try:
            self.service.set_settings(
                {
                    "always_on_top": "1" if always_on_top else "0",
                    "wake_shortcut": wake_shortcut,
                }
            )
        except sqlite3.Error:
            if self._wake_hotkey_manager is not None:
                try:
                    if previous_registered_shortcut is None:
                        self._wake_hotkey_manager.clear()
                    else:
                        self._wake_hotkey_manager.set_shortcut(
                            previous_registered_shortcut
                        )
                except (OSError, ValueError, RuntimeError) as rollback_error:
                    raise RuntimeError(
                        f"设置未能保存，且恢复原快捷键失败：{rollback_error}"
                    ) from rollback_error
            raise
        self._always_on_top = always_on_top
        self._wake_shortcut = wake_shortcut
        self._apply_pin(always_on_top)

    def _apply_pin(self, enabled: bool) -> None:
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
        self.show()

    def open_statistics(self) -> None:
        try:
            opened = webbrowser.open(self.statistics_url)
        except (webbrowser.Error, OSError) as error:
            QMessageBox.warning(self, "无法打开统计页面", str(error))
            return
        if not opened:
            QMessageBox.warning(self, "无法打开统计页面", f"请在浏览器中打开：\n{self.statistics_url}")

    def open_health_manager(self) -> None:
        dialog = HealthWindow(self, self.service)
        dialog.exec()

    def open_goal_manager(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("目标管理")
        dialog.resize(760, 480)
        layout = QVBoxLayout(dialog)
        period_tabs = QTabWidget()
        period_tabs.setObjectName("goalPeriodTabs")
        goal_lists: dict[str | None, QListWidget] = {}
        period_options = [(period, period) for period in GOAL_PERIODS] + [
            ("全部目标", None),
            ("已归档", "archived"),
        ]
        for label, period in period_options:
            goal_list = QListWidget()
            goal_list.setAlternatingRowColors(True)
            goal_lists[period] = goal_list
            period_tabs.addTab(goal_list, label)
        layout.addWidget(period_tabs, 1)
        buttons = QHBoxLayout()
        add_button = QPushButton("新增目标")
        edit_button = QPushButton("编辑目标")
        delete_button = QPushButton("删除目标")
        close_button = QPushButton("关闭")
        buttons.addWidget(add_button)
        buttons.addWidget(edit_button)
        buttons.addWidget(delete_button)
        buttons.addStretch()
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

        def refresh_goals(selected_id: str | None = None) -> None:
            goals = self.service.goals(include_archived=True)
            for goal_list in goal_lists.values():
                goal_list.clear()

            def append_goal(goal: dict, goal_list: QListWidget) -> None:
                status = "已完成" if goal["is_completed"] else "未完成"
                prefix = "已归档  ·  " if goal["archived"] else ""
                text = prefix + (
                    f"[{goal['period']}] {goal['title']}  ·  "
                    f"{goal['start_date']} 至 {goal['end_date']}  ·  "
                    f"{goal['category']}  ·  进度 {goal['progress']}%  ·  "
                    f"累计工时 {goal['accumulated_hours']:.2f} 小时  ·  "
                    f"获得分数 {goal['earned_score']:.2f} 分  ·  {status}"
                )
                if goal["parent_goal_id"] is not None:
                    text += (
                        f"  ·  上级目标 [{goal['parent_period']}] "
                        f"{goal['parent_title']}"
                    )
                list_item = QListWidgetItem(text)
                list_item.setData(Qt.ItemDataRole.UserRole, goal["id"])
                goal_list.addItem(list_item)
                if goal["id"] == selected_id:
                    goal_list.setCurrentItem(list_item)

            active_goals = [goal for goal in goals if not goal["archived"]]
            archived_goals = sorted(
                (goal for goal in goals if goal["archived"]),
                key=lambda goal: goal["end_date"],
                reverse=True,
            )
            for goal in active_goals:
                for period in (None, goal["period"]):
                    append_goal(goal, goal_lists[period])
            for goal in archived_goals:
                append_goal(goal, goal_lists["archived"])

        def selected_goal_id() -> str | None:
            current_index = period_tabs.currentIndex()
            if current_index < len(GOAL_PERIODS):
                period: str | None = GOAL_PERIODS[current_index]
            elif current_index == len(GOAL_PERIODS):
                period = None
            else:
                period = "archived"
            current_list = goal_lists[period]
            item = current_list.currentItem()
            return item.data(Qt.ItemDataRole.UserRole) if item else None

        def edit_goal(goal_id: str | None = None) -> None:
            goal = None
            if goal_id:
                try:
                    goal = next(
                        (
                            item
                            for item in self.service.goals(include_archived=True)
                            if item["id"] == goal_id
                        ),
                        None,
                    )
                except (RuntimeError, sqlite3.Error) as error:
                    QMessageBox.critical(dialog, "读取目标失败", str(error))
                    return
                if goal is None:
                    QMessageBox.warning(dialog, "无法编辑目标", "所选目标不存在或已被删除。")
                    refresh_goals()
                    return
            self.open_goal_editor(
                goal,
                dialog,
                lambda saved_id, data: refresh_after_goal_save(saved_id, data),
            )

        def refresh_after_goal_save(saved_id: str, data: dict) -> None:
            try:
                if data["end_date"] < date.today():
                    period_tabs.setCurrentIndex(len(GOAL_PERIODS) + 1)
                else:
                    period_tabs.setCurrentIndex(GOAL_PERIODS.index(data["period"]))
                refresh_goals(saved_id)
            except sqlite3.Error as error:
                QMessageBox.warning(dialog, "读取目标失败", str(error))

        def delete_selected_goal() -> None:
            goal_id = selected_goal_id()
            if goal_id is None:
                QMessageBox.information(dialog, "删除目标", "请先选择一个目标。")
                return
            if QMessageBox.question(
                dialog,
                "删除目标",
                "确定删除所选目标吗？此操作不可撤销。",
            ) != QMessageBox.StandardButton.Yes:
                return
            try:
                self.service.delete_goal(goal_id)
                refresh_goals()
            except (RuntimeError, sqlite3.Error) as error:
                QMessageBox.warning(dialog, "删除目标失败", str(error))

        def edit_selected_goal() -> None:
            goal_id = selected_goal_id()
            if goal_id is None:
                QMessageBox.information(dialog, "编辑目标", "请先选择一个目标。")
                return
            edit_goal(goal_id)

        add_button.clicked.connect(lambda: edit_goal())
        edit_button.clicked.connect(edit_selected_goal)
        delete_button.clicked.connect(delete_selected_goal)
        close_button.clicked.connect(dialog.accept)
        try:
            refresh_goals()
        except sqlite3.Error as error:
            QMessageBox.critical(self, "读取目标失败", str(error))
            return
        dialog.exec()
        try:
            self.refresh_weekly_goals()
        except sqlite3.Error as error:
            QMessageBox.warning(self, "读取周目标失败", str(error))

    def open_goal_editor(
        self,
        goal: dict | None,
        parent: QWidget,
        on_saved: Callable[[str, dict], None] | None = None,
    ) -> None:
        try:
            editor = GoalEditorDialog(parent, self.service, goal)
        except (RuntimeError, sqlite3.Error) as error:
            QMessageBox.critical(parent, "读取关联目标失败", str(error))
            return

        def save_goal() -> None:
            try:
                data = editor.goal_data()
                self.service.validate_goal(**data)
                if goal is None:
                    saved_id = self.service.create_goal(**data)
                else:
                    saved_id = goal["id"]
                    self.service.update_goal(saved_id, **data)
            except (ValueError, RuntimeError, sqlite3.Error) as error:
                QMessageBox.warning(editor, "目标保存失败", str(error))
                return
            editor.accept()
            if on_saved is not None:
                on_saved(saved_id, data)
                return
            try:
                self.refresh_weekly_goals()
            except sqlite3.Error as error:
                QMessageBox.warning(self, "读取周目标失败", str(error))

        editor.confirm_button.clicked.connect(save_goal)
        editor.exec()

    def refresh_weekly_goals(self) -> None:
        today = date.today().isoformat()
        goals = [
            goal
            for goal in self.service.goals()
            if goal["period"] == "周"
            and goal["start_date"] <= today <= goal["end_date"]
        ]
        total_score = sum(goal["earned_score"] for goal in goals)
        self.weekly_score_value_label.setText(f"{total_score:.2f}")
        self.weekly_score_card.setToolTip(
            f"本周累计分数：{total_score:.2f} 分"
        )
        self.weekly_score_card.setAccessibleDescription(
            f"本周获得分数：{total_score:.2f} 分"
        )
        while self.weekly_goals_grid.count():
            item = self.weekly_goals_grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        if not goals:
            empty_label = QLabel("暂无进行中的周目标")
            empty_label.setObjectName("weeklyGoalsEmpty")
            self.weekly_goals_grid.addWidget(empty_label, 0, 0)
            return
        for index, goal in enumerate(goals):
            title = goal["title"][:10]
            card = QPushButton()
            card.setObjectName("weeklyGoalCard")
            card.setFixedSize(80, 80)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(3, 3, 3, 3)
            card_layout.setSpacing(2)
            title_lines = [line for line in (title[:5], title[5:10]) if line]
            title_label = QLabel("\n".join(title_lines))
            title_label.setObjectName("weeklyGoalTitle")
            title_label.setTextFormat(Qt.TextFormat.PlainText)
            title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            card_layout.addWidget(title_label, 1)
            hours_label = QLabel(f"{goal['accumulated_hours']:.2f}")
            hours_label.setObjectName("weeklyGoalHours")
            hours_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hours_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            card_layout.addWidget(hours_label)
            card.setToolTip(
                f"{goal['title']}\n累计工时 {goal['accumulated_hours']:.2f} 小时\n点击编辑目标"
            )
            card.setAccessibleName(goal["title"])
            card.setAccessibleDescription(
                f"累计工时 {goal['accumulated_hours']:.2f} 小时，点击编辑目标"
            )
            card.clicked.connect(
                lambda _checked=False, selected_goal=goal: self.open_goal_editor(
                    selected_goal, self
                )
            )
            self.weekly_goals_grid.addWidget(card, index // 6, index % 6)

    def refresh_all(self) -> None:
        try:
            self.state = self.service.current_state()
            self.refresh_timer()
            self.refresh_controls()
            self.refresh_weekly_goals()
            self.refresh_logs()
            self._set_connection_error(None)
        except (sqlite3.Error, RuntimeError) as error:
            if getattr(self.service, "is_remote", False):
                self._set_connection_error(str(error))
            else:
                QMessageBox.critical(self, "读取数据失败", str(error))

    def _set_connection_error(self, message: str | None) -> None:
        if message is None:
            self._close_connection_dialog()
        elif self.connection_dialog is None:
            self._open_connection_dialog(message)
        if self.remote_timer is not None:
            self.remote_timer.setInterval(10000 if message else 2000)

    def _open_connection_dialog(self, message: str) -> None:
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setWindowTitle("服务器连接失败")
        dialog.setText("服务器连接失败，正在重试…")
        dialog.setInformativeText(
            f"{message}\n\n请检查服务器地址与网络连接，恢复后会自动继续同步。"
        )
        dialog.setStandardButtons(QMessageBox.StandardButton.Ok)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.open()
        self.connection_dialog = dialog

    def _close_connection_dialog(self) -> None:
        dialog = self.connection_dialog
        if dialog is None:
            return
        self.connection_dialog = None
        dialog.close()
        dialog.deleteLater()

    def refresh_remote_state(self) -> None:
        if not getattr(self.service, "is_remote", False):
            return
        try:
            state = self.service.current_state()
        except RuntimeError as error:
            self._set_connection_error(str(error))
            return
        self._set_connection_error(None)
        previous = getattr(self, "state", None)
        self.state = state
        self.refresh_timer()
        try:
            changed = previous is None or (
                previous.get("status"),
                previous.get("task_id"),
                previous.get("rest_category"),
                previous.get("rest_item"),
            ) != (
                state.get("status"),
                state.get("task_id"),
                state.get("rest_category"),
                state.get("rest_item"),
            )
            if changed:
                self.refresh_controls()
                self.refresh_logs()
                self.refresh_weekly_goals()
                return
            if state["status"] == "EXECUTE":
                notes = state.get("completion_notes") or ""
                if not self.completion_input.hasFocus() and (
                    self.completion_input.toPlainText() != notes
                ):
                    self.completion_input.blockSignals(True)
                    self.completion_input.setPlainText(notes)
                    self.completion_input.blockSignals(False)
                self.completed_checkbox.blockSignals(True)
                self.completed_checkbox.setChecked(
                    bool(state.get("is_completed"))
                )
                self.completed_checkbox.blockSignals(False)
        except (sqlite3.Error, RuntimeError) as error:
            self._set_connection_error(str(error))

    def refresh_controls(self) -> None:
        status = self.state["status"]
        is_schedule = status == "SCHEDULE"
        is_execute = status == "EXECUTE"
        is_rest = status in {"BIOLOGICAL", "CONSUMER"}
        if is_rest:
            category = self.state.get("rest_category") or "生理起居"
            item = self.state.get("rest_item")
            status_text = category + (f"（{item}）" if item else "")
        elif is_execute:
            status_text = f"{STATUS_LABELS[status]}（{self.state['task_name']}）"
        else:
            status_text = STATUS_LABELS[status]
        status_colors = {
            "SCHEDULE": "schedule",
            "EXECUTE": "execute",
            "BIOLOGICAL": "biological",
            "CONSUMER": "consumer",
        }
        self.current_status_label.setText(status_text)
        self.current_status_label.setProperty("statusColor", status_colors[status])
        self.current_status_label.style().unpolish(self.current_status_label)
        self.current_status_label.style().polish(self.current_status_label)
        self.form_widget.setVisible(False)
        self.start_task_button.setVisible(is_schedule)
        self.completion_widget.setVisible(is_execute)
        self.schedule_button.setVisible(is_rest or is_execute)
        self.biological_button.setVisible(is_schedule or is_execute or is_rest)
        self.consumer_button.setVisible(is_schedule or is_execute or is_rest)
        if is_execute:
            self.completion_save_timer.stop()
            self.completion_input.blockSignals(True)
            self.completion_input.setPlainText(self.state["completion_notes"] or "")
            self.completion_input.blockSignals(False)
            self.completion_save_status.setText("")
            self.completed_checkbox.blockSignals(True)
            self.completed_checkbox.setChecked(bool(self.state["is_completed"]))
            self.completed_checkbox.blockSignals(False)
            self.task_info_label.setText(
                f"任务：{self.state['task_name']}\n"
                f"具体描述：{self.state['description'] or '（无）'}\n"
                f"相关计划：{self.state['plan'] or '（无）'}"
            )
        else:
            self.task_info_label.setText("")
            if is_schedule:
                current_name = self.name_input.currentText()
                self.name_input.clear()
                self.name_input.addItems(self.service.incomplete_task_names_for_today())
                self.name_input.setEditText(current_name)
                self.populate_goal_plans(self.plan_input)

    def open_execute_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("开始执行")
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        name_input = QComboBox()
        name_input.setObjectName("taskNameInput")
        name_input.setEditable(True)
        name_input.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        name_input.lineEdit().setMaxLength(50)
        description_input = QTextEdit()
        description_input.setMaximumHeight(90)
        plan_input = QComboBox()
        plan_input.setObjectName("taskGoalInput")
        show_parent_goals = QCheckBox("显示上级目标")
        show_parent_goals.setObjectName("showParentGoalsInput")
        show_parent_goals.setToolTip(
            "默认只列出最具体的目标；勾选后同时列出含有下级目标的上级目标"
        )
        try:
            name_input.addItems(self.service.incomplete_task_names_for_today())
            self.populate_goal_plans(plan_input, include_parent_goals=False)
        except sqlite3.Error as error:
            QMessageBox.warning(self, "读取执行表单数据失败", str(error))
            return
        estimate_input = QSpinBox()
        estimate_input.setRange(0, 1440)
        estimate_input.setSingleStep(30)
        estimate_input.setSpecialValueText("不设置")
        form.addRow("任务名 *", name_input)
        form.addRow("具体描述", description_input)
        plan_row = QWidget()
        plan_row_layout = QHBoxLayout(plan_row)
        plan_row_layout.setContentsMargins(0, 0, 0, 0)
        plan_row_layout.addWidget(plan_input, 1)
        plan_row_layout.addWidget(show_parent_goals)
        form.addRow("相关计划", plan_row)

        def refresh_plan_options(include_parent_goals: bool) -> None:
            try:
                self.populate_goal_plans(
                    plan_input, include_parent_goals=include_parent_goals
                )
            except sqlite3.Error as error:
                QMessageBox.warning(dialog, "读取执行表单数据失败", str(error))

        show_parent_goals.toggled.connect(refresh_plan_options)
        form.addRow("预计时间（分钟）", estimate_input)
        layout.addLayout(form)
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        confirm_button = QPushButton("确定")
        confirm_button.clicked.connect(dialog.accept)
        back_button = QPushButton("返回")
        back_button.clicked.connect(dialog.reject)
        button_layout.addWidget(confirm_button)
        button_layout.addWidget(back_button)
        button_layout.addStretch()
        layout.addLayout(button_layout)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.service.start_task(
                name_input.currentText(),
                description_input.toPlainText(),
                "",
                estimate_input.value() or None,
                plan_input.currentData(),
            )
            self.refresh_all()
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "无法开始执行", str(error))

    def open_rest_dialog(self, category: str) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(category)
        layout = QVBoxLayout(dialog)
        try:
            items = self.service.rest_items(category)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "读取生理起居子项失败", str(error))
            return
        if (
            self.state["status"] in {"BIOLOGICAL", "CONSUMER"}
            and self.state.get("rest_category") == category
        ):
            current_item = self.state.get("rest_item")
            items = [item for item in items if item != current_item]
        rest_item_group = QButtonGroup(dialog)
        rest_item_group.setExclusive(True)
        for index, item in enumerate(items):
            button = QRadioButton(item, dialog)
            rest_item_group.addButton(button)
            layout.addWidget(button)
            if index == 0:
                button.setChecked(True)
        consumer_item_input: QLineEdit | None = None
        if category == "消费者":
            layout.addWidget(QLabel("自定义子项（填写后优先使用）"))
            consumer_item_input = QLineEdit()
            consumer_item_input.setMaxLength(50)
            consumer_item_input.setPlaceholderText("可选")
            layout.addWidget(consumer_item_input)
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        confirm_button = QPushButton("确定")
        confirm_button.clicked.connect(dialog.accept)
        back_button = QPushButton("返回")
        back_button.clicked.connect(dialog.reject)
        button_layout.addWidget(confirm_button)
        button_layout.addWidget(back_button)
        button_layout.addStretch()
        layout.addLayout(button_layout)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        custom_item = consumer_item_input.text().strip() if consumer_item_input else ""
        selected_button = rest_item_group.checkedButton()
        item = (
            custom_item
            or (selected_button.text().strip() if selected_button else "")
        )
        target = "BIOLOGICAL" if category == "生理起居" else "CONSUMER"
        try:
            if self.state["status"] == "EXECUTE":
                completion_notes = self.completion_input.toPlainText()
                if len(completion_notes) > 1000:
                    QMessageBox.warning(self, "完成情况过长", "完成情况不能超过 1000 个字符。")
                    return
                self.completion_save_timer.stop()
                self.service.transition(
                    target,
                    completion_notes,
                    rest_category=category,
                    rest_item=item,
                )
            else:
                self.service.transition(
                    target,
                    rest_category=category,
                    rest_item=item,
                )
            self.refresh_all()
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "休息状态切换失败", str(error))

    def queue_completion_save(self) -> None:
        if len(self.completion_input.toPlainText()) > 1000:
            self.completion_save_status.setText("完成情况不能超过 1000 个字符")
            self.completion_save_timer.stop()
            return
        self.completion_save_status.setText("正在保存完成情况…")
        self.completion_save_timer.start()

    def persist_completion_notes(self) -> None:
        if self.state["status"] != "EXECUTE":
            return
        try:
            self.service.update_completion_notes(
                self.state["task_id"], self.completion_input.toPlainText()
            )
            self.completion_save_status.setText("完成情况已自动保存")
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            self.completion_save_status.setText(f"完成情况保存失败：{error}")

    def persist_task_completed(self, is_completed: bool) -> None:
        if self.state["status"] != "EXECUTE":
            return
        try:
            self.service.update_task_completed(self.state["task_id"], is_completed)
            self.state["is_completed"] = int(is_completed)
        except (RuntimeError, sqlite3.Error) as error:
            self.completed_checkbox.blockSignals(True)
            self.completed_checkbox.setChecked(not is_completed)
            self.completed_checkbox.blockSignals(False)
            QMessageBox.critical(self, "保存完成状态失败", str(error))

    def refresh_timer(self) -> None:
        state = getattr(self, "state", None)
        if not state:
            return
        now = datetime.now().astimezone()
        self.timer_label.setText(format_duration(elapsed_seconds(state["started_at"], now.isoformat())))
        if state["status"] == "EXECUTE":
            estimate = state["estimated_minutes"]
            if estimate is not None:
                task_started = parse_datetime(state["task_started_at"])
                task_elapsed = max(0, int((now - task_started).total_seconds()))
                remaining = max(0, estimate * 60 - task_elapsed)
                self.countdown_label.setText(f"倒计时：{format_duration(remaining)}")
                if remaining == 0:
                    self.countdown_label.setText("倒计时：00:00:00（预计时间已到）")
                    task_id = state["task_id"]
                    if self._deadline_notified_task != task_id:
                        self._deadline_notified_task = task_id
                        QMessageBox.information(self, "预计时间已到", "任务仍处于执行状态，正计时继续。")
            else:
                self.countdown_label.setText("")
        else:
            self.countdown_label.setText("")

    def refresh_logs(self, show_invalid_warning: bool = False) -> None:
        start_date = date.fromisoformat(self.log_start_date.date().toString("yyyy-MM-dd"))
        end_date = date.fromisoformat(self.log_end_date.date().toString("yyyy-MM-dd"))
        if end_date < start_date:
            if show_invalid_warning:
                QMessageBox.warning(self, "日期范围无效", "结束日期不能早于起始日期。")
            return
        self.log_list.clear()
        for log in self.service.logs(start_date, end_date, limit=None):
            occurred = parse_datetime(log["occurred_at"]).astimezone().strftime("%y-%m-%d %H:%M")
            duration = log["execution_duration_seconds"]
            suffix = (
                f"（执行时间 {format_log_duration(duration)}）"
                if duration is not None
                else ""
            )
            self.log_list.addItem(f"{occurred}  {log['content']}{suffix}")

    def start_task(self) -> None:
        estimate = self.estimate_input.value() or None
        try:
            self.service.start_task(
                self.name_input.currentText(),
                self.description_input.toPlainText(),
                "",
                estimate,
                self.plan_input.currentData(),
            )
            self.name_input.setEditText("")
            self.description_input.clear()
            self.plan_input.clear()
            self.estimate_input.setValue(0)
            self.refresh_all()
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "无法开始执行", str(error))

    def transition(self, target: str) -> None:
        completion_notes = self.completion_input.toPlainText()
        if self.state["status"] == "EXECUTE" and len(completion_notes) > 1000:
            QMessageBox.warning(self, "完成情况过长", "完成情况不能超过 1000 个字符。")
            return
        try:
            self.completion_save_timer.stop()
            self.service.transition(target, completion_notes)
            self._deadline_notified_task = None
            self.refresh_all()
        except (ValueError, RuntimeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "状态切换失败", str(error))
