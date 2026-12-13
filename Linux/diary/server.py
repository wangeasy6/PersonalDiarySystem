from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import traceback
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

from .database import Database
from .service import DiaryService, default_database_path
from .web import (
    PAGE as STATS_PAGE,
    XLSX_CONTENT_TYPE,
    xlsx_bytes,
    xlsx_workbook,
)


MOBILE_PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>个人管理系统</title>
<style>
  :root { color-scheme: light; font-family: "Segoe UI", "Microsoft YaHei", sans-serif; }
  * { box-sizing: border-box; }
  body { margin: 0; background: #f3f5f8; color: #202b3c; -webkit-tap-highlight-color: transparent; }
  main { max-width: 560px; margin: 0 auto; padding: 14px 14px 28px; }
  header { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 4px 2px 12px; }
  h1 { font-size: 18px; margin: 0; color: #192536; }
  #status { font-size: 20px; font-weight: 650; }
  #status[data-status="SCHEDULE"] { color: #4381d6; }
  #status[data-status="EXECUTE"] { color: #e0a12f; }
  #status[data-status="BIOLOGICAL"] { color: #55a868; }
  #status[data-status="CONSUMER"] { color: #a66cc1; }
  .panel { background: #fff; border: 1px solid #e1e6ed; border-radius: 12px; padding: 16px; margin-top: 12px; }
  .timer { font-size: 42px; font-weight: 650; letter-spacing: 1px; font-variant-numeric: tabular-nums; }
  .countdown { color: #9a6416; font-size: 14px; min-height: 18px; }
  .task-line { margin-top: 8px; color: #445268; font-size: 14px; white-space: pre-line; }
  .actions { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; margin-top: 12px; }
  button { min-height: 46px; border: 0; border-radius: 9px; background: #3269cc; color: #fff; font-size: 16px; font-weight: 600; }
  button.secondary { background: #e9eef5; color: #26364d; }
  button:active { filter: brightness(0.94); }
  label.field { display: grid; gap: 6px; font-size: 13px; color: #526071; }
  label.row { display: flex; align-items: center; gap: 8px; color: #445268; }
  input, textarea, select { width: 100%; min-height: 42px; border: 1px solid #cbd3dd; border-radius: 8px; padding: 8px 10px; font-size: 16px; background: #fff; color: #202b3c; }
  textarea { min-height: 72px; resize: vertical; }
  .muted { color: #647184; font-size: 13px; min-height: 18px; }
  #message { color: #a53d33; font-size: 13px; min-height: 18px; margin-top: 8px; }
  dialog { border: 0; border-radius: 14px; padding: 0; width: min(92vw, 440px); }
  dialog::backdrop { background: rgba(16, 24, 40, 0.45); }
  .dialog-body { padding: 16px; display: grid; gap: 10px; }
  .dialog-body h2 { margin: 0 0 4px; font-size: 18px; }
  .dialog-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 4px; }
  .rest-options { display: grid; gap: 8px; }
  .section-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
  .section-head h2 { margin: 0; font-size: 16px; }
  .weekly-score { color: #526071; font-size: 13px; }
  .weekly-score b { color: #3269cc; font-size: 16px; margin-left: 4px; }
  .weekly-list { display: grid; gap: 8px; margin-top: 10px; }
  .weekly-item { display: grid; gap: 4px; padding: 10px 12px; border: 1px solid #e1e6ed; border-radius: 10px; background: #fafbfd; }
  .weekly-item strong { color: #26364d; font-size: 14px; overflow-wrap: anywhere; }
  .weekly-item .meta { display: flex; flex-wrap: wrap; gap: 4px 14px; color: #647184; font-size: 13px; }
  .weekly-empty { color: #647184; font-size: 13px; }
  .health-form { display: grid; gap: 10px; margin-top: 10px; }
  .health-record .meta { display: flex; flex-wrap: wrap; gap: 4px 14px; color: #647184; font-size: 13px; }
  .stats-link { display: block; margin-top: 12px; min-height: 44px; line-height: 44px; border-radius: 9px; background: #e9eef5; color: #26364d; text-align: center; text-decoration: none; font-weight: 600; }
  .stats-link:active { filter: brightness(0.94); }
</style>
</head>
<body>
<main>
  <header>
    <h1>个人管理系统</h1>
    <span id="status" data-status="">加载中…</span>
  </header>
  <section class="panel">
    <div class="timer" id="timer">00:00:00</div>
    <div class="countdown" id="countdown"></div>
    <div class="task-line" id="task-info"></div>
  </section>
  <section class="panel" id="execute-panel" hidden>
    <label class="field">完成情况
      <textarea id="notes" maxlength="1000" placeholder="记录已完成内容或未完成原因"></textarea>
    </label>
    <label class="row"><input type="checkbox" id="done" style="width:auto;min-height:auto"> 任务已完成</label>
    <div class="muted" id="notes-status"></div>
  </section>
  <div class="actions" id="actions"></div>
  <div id="message" role="status"></div>
  <section class="panel" id="weekly-panel">
    <div class="section-head">
      <h2>本周目标</h2>
      <span class="weekly-score">本周分数 <b id="weekly-score">0.00</b></span>
    </div>
    <div class="weekly-list" id="weekly-list"></div>
  </section>
  <section class="panel" id="health-panel">
    <div class="section-head">
      <h2>健康</h2>
      <span class="weekly-score">今日健康分 <b id="health-score">0.00</b></span>
    </div>
    <div class="muted" id="health-summary"></div>
    <div class="health-form">
      <label class="field">项目
        <select id="health-item"></select>
      </label>
      <label class="field">数量
        <input id="health-quantity" type="number" min="0.01" step="0.1" inputmode="decimal" placeholder="按项目单位填写">
      </label>
      <label class="field">备注
        <input id="health-note" maxlength="200" placeholder="可选">
      </label>
      <button id="health-add" type="button">记录健康</button>
    </div>
    <div class="weekly-list" id="health-records"></div>
  </section>
  <a class="stats-link" href="/stats" target="_blank" rel="noopener">查看统计</a>
</main>

<dialog id="execute-dialog">
  <div class="dialog-body">
    <h2>开始执行</h2>
    <label class="field">任务名 *
      <input id="task-name" list="name-list" maxlength="50" placeholder="输入任务名称">
    </label>
    <datalist id="name-list"></datalist>
    <label class="field">具体描述
      <textarea id="task-desc" maxlength="500"></textarea>
    </label>
    <label class="field">相关计划
      <select id="plan"></select>
    </label>
    <label class="field">预计时间（分钟）
      <input id="task-estimate" type="number" min="0" max="1440" inputmode="numeric" placeholder="不设置">
    </label>
    <div class="dialog-actions">
      <button id="execute-cancel" class="secondary" type="button">返回</button>
      <button id="execute-ok" type="button">确定</button>
    </div>
  </div>
</dialog>

<dialog id="rest-dialog">
  <div class="dialog-body">
    <h2 id="rest-title">休息</h2>
    <div class="rest-options" id="rest-options"></div>
    <label class="field" id="rest-custom-wrap" hidden>自定义子项（填写后优先使用）
      <input id="rest-custom" maxlength="50">
    </label>
    <div class="dialog-actions">
      <button id="rest-cancel" class="secondary" type="button">返回</button>
      <button id="rest-ok" type="button">确定</button>
    </div>
  </div>
</dialog>

<script>
const labels = {SCHEDULE: "调度", EXECUTE: "执行", BIOLOGICAL: "生理起居", CONSUMER: "消费者"};
const $ = selector => document.querySelector(selector);
let state = null;
let currentTaskId = null;
let currentRestCategory = null;
let notesTimer = null;

function showError(message) {
  $("#message").textContent = message || "";
}

function hms(total) {
  const value = Math.max(0, Math.floor(total || 0));
  const h = Math.floor(value / 3600);
  const m = Math.floor((value % 3600) / 60);
  const s = value % 60;
  return [h, m, s].map(part => String(part).padStart(2, "0")).join(":");
}

function signed(value) {
  const number = Number(value || 0);
  return `${number >= 0 ? "+" : ""}${number.toFixed(2)}`;
}

async function api(path, options = {}) {
  const response = await fetch(path, {headers: {"Content-Type": "application/json"}, ...options});
  let data = {};
  try { data = await response.json(); } catch (error) { data = {}; }
  if (!response.ok) throw new Error(data.error || `请求失败（${response.status}）`);
  return data;
}

function render() {
  if (!state) return;
  const status = state.status;
  const statusText = status === "EXECUTE"
    ? `执行（${state.task_name || ""}）`
    : (status === "BIOLOGICAL" || status === "CONSUMER")
      ? `${state.rest_category || labels[status]}${state.rest_item ? `（${state.rest_item}）` : ""}`
      : labels[status];
  const statusElement = $("#status");
  statusElement.textContent = statusText;
  statusElement.dataset.status = status;
  $("#execute-panel").hidden = status !== "EXECUTE";
  $("#task-info").textContent = status === "EXECUTE"
    ? `任务：${state.task_name}\n具体描述：${state.description || "（无）"}\n相关计划：${state.plan || "（无）"}`
    : "";
  if (status === "EXECUTE") {
    if (state.task_id !== currentTaskId) {
      currentTaskId = state.task_id;
      $("#notes").value = state.completion_notes || "";
      $("#done").checked = Boolean(state.is_completed);
      $("#notes-status").textContent = "";
    }
  } else {
    currentTaskId = null;
  }
  const actions = [];
  if (status === "SCHEDULE") {
    actions.push(["执行", openExecute, ""]);
  } else {
    actions.push(["开始调度", () => transition("SCHEDULE"), ""]);
  }
  actions.push(["生理起居", () => openRest("生理起居"), status === "BIOLOGICAL" ? "" : "secondary"]);
  actions.push(["消费者", () => openRest("消费者"), status === "CONSUMER" ? "" : "secondary"]);
  $("#actions").replaceChildren(...actions.map(([text, handler, kind]) => {
    const button = document.createElement("button");
    button.textContent = text;
    button.type = "button";
    if (kind) button.className = kind;
    button.addEventListener("click", handler);
    return button;
  }));
  tick();
}

function tick() {
  if (!state) return;
  const started = new Date(state.started_at).getTime();
  $("#timer").textContent = hms((Date.now() - started) / 1000);
  if (state.status === "EXECUTE" && state.estimated_minutes != null && state.task_started_at) {
    const taskStarted = new Date(state.task_started_at).getTime();
    const remaining = Math.max(0, state.estimated_minutes * 60 - (Date.now() - taskStarted) / 1000);
    $("#countdown").textContent = remaining <= 0
      ? "倒计时：00:00:00（预计时间已到）"
      : `倒计时：${hms(remaining)}`;
  } else {
    $("#countdown").textContent = "";
  }
}

async function loadState() {
  try {
    state = await api("/api/state");
    showError("");
    render();
  } catch (error) {
    showError(`无法连接服务器：${error.message}`);
  }
}

function localDate() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

async function loadWeeklyGoals() {
  try {
    const goals = await api("/api/goals");
    const today = localDate();
    const weekly = goals.filter(goal =>
      goal.period === "周" && goal.start_date <= today && goal.end_date >= today
    );
    const total = weekly.reduce((sum, goal) => sum + Number(goal.earned_score || 0), 0);
    $("#weekly-score").textContent = total.toFixed(2);
    const list = $("#weekly-list");
    if (!weekly.length) {
      const empty = document.createElement("div");
      empty.className = "weekly-empty";
      empty.textContent = "本周暂无进行中的周目标";
      list.replaceChildren(empty);
      return;
    }
    list.replaceChildren(...weekly.map(goal => {
      const item = document.createElement("div");
      item.className = "weekly-item";
      const title = document.createElement("strong");
      title.textContent = goal.title;
      const meta = document.createElement("div");
      meta.className = "meta";
      const hours = document.createElement("span");
      hours.textContent = `累计工时 ${Number(goal.accumulated_hours || 0).toFixed(2)} 小时`;
      const score = document.createElement("span");
      score.textContent = `获得分数 ${Number(goal.earned_score || 0).toFixed(2)} 分`;
      meta.append(hours, score);
      item.append(title, meta);
      return item;
    }));
  } catch (error) {
    showError(`读取周目标失败：${error.message}`);
  }
}

async function transition(target, extra = {}) {
  try {
    await api("/api/transitions", {
      method: "POST",
      body: JSON.stringify({target, completion_notes: $("#notes").value, ...extra}),
    });
    showError("");
    await loadState();
    await loadWeeklyGoals();
  } catch (error) {
    showError(error.message);
  }
}

async function openExecute() {
  try {
    const [names, goals] = await Promise.all([
      api("/api/incomplete-task-names"),
      api("/api/goals"),
    ]);
    $("#name-list").replaceChildren(...names.map(name => new Option(name)));
    $("#plan").replaceChildren(
      new Option("不关联目标", ""),
      ...goals.map(goal => new Option(`[${goal.period}] ${goal.title}`, goal.id)),
    );
    $("#task-name").value = "";
    $("#task-desc").value = "";
    $("#task-estimate").value = "";
    $("#execute-dialog").showModal();
  } catch (error) {
    showError(error.message);
  }
}

async function submitExecute() {
  const payload = {
    name: $("#task-name").value.trim(),
    description: $("#task-desc").value,
    plan: "",
    estimated_minutes: Number($("#task-estimate").value) || null,
    goal_id: $("#plan").value || null,
  };
  try {
    await api("/api/tasks", {method: "POST", body: JSON.stringify(payload)});
    $("#execute-dialog").close();
    showError("");
    await loadState();
    await loadWeeklyGoals();
  } catch (error) {
    showError(error.message);
  }
}

async function openRest(category) {
  try {
    const items = await api(`/api/rest-items?category=${encodeURIComponent(category)}`);
    const filtered = state && state.rest_category === category && state.status !== "SCHEDULE"
      ? items.filter(item => item !== state.rest_item)
      : items;
    currentRestCategory = category;
    $("#rest-title").textContent = category;
    $("#rest-options").replaceChildren(...filtered.map((item, index) => {
      const label = document.createElement("label");
      label.className = "row";
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = "rest-item";
      radio.value = item;
      radio.style.width = "auto";
      radio.style.minHeight = "auto";
      if (index === 0) radio.checked = true;
      label.append(radio, document.createTextNode(item));
      return label;
    }));
    $("#rest-custom-wrap").hidden = category !== "消费者";
    $("#rest-custom").value = "";
    $("#rest-dialog").showModal();
  } catch (error) {
    showError(error.message);
  }
}

async function submitRest() {
  const category = currentRestCategory;
  let item = document.querySelector('input[name="rest-item"]:checked')?.value || "";
  if (category === "消费者" && $("#rest-custom").value.trim()) {
    item = $("#rest-custom").value.trim();
  }
  $("#rest-dialog").close();
  await transition(category === "生理起居" ? "BIOLOGICAL" : "CONSUMER", {
    rest_category: category,
    rest_item: item,
  });
}

$("#execute-ok").addEventListener("click", submitExecute);
$("#execute-cancel").addEventListener("click", () => $("#execute-dialog").close());
$("#rest-ok").addEventListener("click", submitRest);
$("#rest-cancel").addEventListener("click", () => $("#rest-dialog").close());

$("#notes").addEventListener("input", () => {
  $("#notes-status").textContent = "正在保存…";
  window.clearTimeout(notesTimer);
  notesTimer = window.setTimeout(async () => {
    if (!state || state.status !== "EXECUTE" || !state.task_id) return;
    try {
      await api(`/api/tasks/${state.task_id}/completion`, {
        method: "PATCH",
        body: JSON.stringify({completion_notes: $("#notes").value}),
      });
      $("#notes-status").textContent = "完成情况已自动保存";
    } catch (error) {
      $("#notes-status").textContent = `保存失败：${error.message}`;
    }
  }, 700);
});

$("#done").addEventListener("change", async () => {
  if (!state || state.status !== "EXECUTE" || !state.task_id) return;
  try {
    await api(`/api/tasks/${state.task_id}/completed`, {
      method: "PATCH",
      body: JSON.stringify({is_completed: $("#done").checked}),
    });
  } catch (error) {
    $("#done").checked = !$("#done").checked;
    showError(error.message);
  }
});

let healthItems = [];

async function loadHealth() {
  try {
    const today = localDate();
    const tzOffset = -new Date().getTimezoneOffset();
    const [itemsData, daily] = await Promise.all([
      api("/api/health/items"),
      api(`/api/health/daily?date=${today}&tz_offset=${tzOffset}`),
    ]);
    healthItems = itemsData.items || [];
    const select = $("#health-item");
    const selected = select.value;
    select.replaceChildren(...healthItems.map(item => new Option(
      `[${item.kind === "reward" ? "加分" : "减分"}] ${item.name}（每 ${item.unit_factor} ${item.unit_label} 得 ${item.unit_points} 分）`,
      item.id
    )));
    if (selected && healthItems.some(item => item.id === selected)) {
      select.value = selected;
    }
    $("#health-add").disabled = healthItems.length === 0;
    $("#health-score").textContent = signed(daily.score);
    $("#health-summary").textContent =
      `加分 ${signed(daily.reward_points)}　` +
      `减分 ${signed(daily.penalty_points)}　` +
      `记录 ${daily.record_count || 0} 条`;
    const list = $("#health-records");
    if (!daily.records.length) {
      const empty = document.createElement("div");
      empty.className = "weekly-empty";
      empty.textContent =
        healthItems.length === 0
          ? "暂无健康项目，请先在桌面端“健康管理”中添加。"
          : "今天还没有健康记录。";
      list.replaceChildren(empty);
      return;
    }
    list.replaceChildren(...daily.records.slice().reverse().map(record => {
      const item = document.createElement("div");
      item.className = "weekly-item health-record";
      const title = document.createElement("strong");
      title.textContent = `${record.item_name} ${Number(record.quantity).toLocaleString()} ${record.unit_label}`;
      const meta = document.createElement("div");
      meta.className = "meta";
      const time = document.createElement("span");
      time.textContent = record.occurred_at.slice(11, 16);
      const points = document.createElement("span");
      points.textContent = `${signed(record.points)} 分`;
      meta.append(time, points);
      item.append(title, meta);
      return item;
    }));
  } catch (error) {
    showError(`读取健康数据失败：${error.message}`);
  }
}

async function addHealthRecord() {
  const itemId = $("#health-item").value;
  if (!itemId) {
    showError("请选择健康项目");
    return;
  }
  const quantity = Number($("#health-quantity").value);
  if (!Number.isFinite(quantity) || quantity <= 0) {
    showError("请输入大于 0 的数量");
    return;
  }
  try {
    await api("/api/health/records", {
      method: "POST",
      body: JSON.stringify({
        item_id: itemId,
        quantity,
        occurred_at: new Date().toISOString(),
        note: $("#health-note").value,
      }),
    });
    $("#health-quantity").value = "";
    $("#health-note").value = "";
    showError("");
    await loadHealth();
  } catch (error) {
    showError(error.message);
  }
}

$("#health-add").addEventListener("click", addHealthRecord);

window.setInterval(tick, 1000);
window.setInterval(() => { if (!document.hidden) loadState(); }, 2000);
window.setInterval(() => { if (!document.hidden) loadWeeklyGoals(); }, 30000);
loadState();
loadWeeklyGoals();
loadHealth();
window.setInterval(() => { if (!document.hidden) loadHealth(); }, 60000);
</script>
</body>
</html>
"""


class DiaryServer:
    def __init__(
        self,
        service: DiaryService,
        host: str = "0.0.0.0",
        port: int = 8080,
    ):
        self.service = service
        self.host = host
        self.port = port
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        port = self.server.server_port if self.server is not None else self.port
        return f"http://{self.host}:{port}/"

    def start(self) -> str:
        service = self.service

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self._handle(self._get)

            def do_POST(self) -> None:
                self._handle(self._post)

            def do_PUT(self) -> None:
                self._handle(self._put)

            def do_PATCH(self) -> None:
                self._handle(self._patch)

            def do_DELETE(self) -> None:
                self._handle(self._delete)

            def _handle(self, action: Any) -> None:
                try:
                    action()
                except ValueError as error:
                    self._send_json(400, {"error": str(error)})
                except RuntimeError as error:
                    self._send_json(409, {"error": str(error)})
                except sqlite3.Error as error:
                    self._send_json(500, {"error": f"数据库错误：{error}"})
                except Exception as error:  # noqa: BLE001
                    traceback.print_exc()
                    self._send_json(500, {"error": f"服务器内部错误：{error}"})

            def _get(self) -> None:
                parsed = urlparse(self.path)
                parts = [part for part in parsed.path.split("/") if part]
                query = parse_qs(parsed.query)
                if not parts:
                    self._send_html(200, MOBILE_PAGE)
                elif parts == ["stats"]:
                    self._send_html(200, STATS_PAGE)
                elif parts == ["api", "state"]:
                    self._send_json(200, service.current_state())
                elif parts == ["api", "logs"]:
                    start = (
                        date.fromisoformat(query["start"][0])
                        if "start" in query
                        else None
                    )
                    end = (
                        date.fromisoformat(query["end"][0])
                        if "end" in query
                        else None
                    )
                    limit_text = query.get("limit", [""])[0]
                    limit = int(limit_text) if limit_text else None
                    self._send_json(200, service.logs(start, end, limit))
                elif parts == ["api", "goals"]:
                    include = query.get("include_archived", ["0"])[0] in {
                        "1",
                        "true",
                        "True",
                    }
                    self._send_json(
                        200, service.goals(include_archived=include)
                    )
                elif parts == ["api", "rest-items"]:
                    category = query.get("category", [""])[0]
                    self._send_json(200, service.rest_items(category))
                elif parts == ["api", "incomplete-task-names"]:
                    self._send_json(
                        200, service.incomplete_task_names_for_today()
                    )
                elif parts == ["api", "settings"]:
                    key = query.get("key", [""])[0]
                    default = query.get("default", [""])[0]
                    self._send_json(
                        200, {"value": service.get_setting(key, default)}
                    )
                elif parts == ["api", "stats"]:
                    start = date.fromisoformat(
                        query.get("start", [date.today().isoformat()])[0]
                    )
                    end = date.fromisoformat(
                        query.get("end", [date.today().isoformat()])[0]
                    )
                    tz_text = query.get("tz_offset", [""])[0]
                    tz_offset = int(tz_text) if tz_text else None
                    self._send_json(
                        200, service.statistics(start, end, tz_offset)
                    )
                elif parts == ["api", "timeline"]:
                    day = date.fromisoformat(
                        query.get("date", [date.today().isoformat()])[0]
                    )
                    tz_text = query.get("tz_offset", [""])[0]
                    tz_offset = int(tz_text) if tz_text else None
                    self._send_json(200, service.timeline(day, tz_offset))
                elif parts == ["api", "weekly"]:
                    iso = date.today().isocalendar()
                    default_week = f"{iso[0]}-W{iso[1]:02d}"
                    start = query.get("start", [default_week])[0]
                    end = query.get("end", [start])[0]
                    self._send_json(
                        200, service.weekly_statistics(start, end)
                    )
                elif parts == ["api", "weekly", "export"]:
                    iso = date.today().isocalendar()
                    default_week = f"{iso[0]}-W{iso[1]:02d}"
                    start = query.get("start", [default_week])[0]
                    end = query.get("end", [start])[0]
                    rows = service.weekly_export_rows(start, end)
                    filename = f"周目标完成情况_{start}_{end}.xlsx"
                    self._send_file(
                        200,
                        xlsx_bytes(rows),
                        XLSX_CONTENT_TYPE,
                        filename,
                    )
                elif parts == ["api", "health", "items"]:
                    include_archived = query.get(
                        "include_archived", ["0"]
                    )[0] in {"1", "true", "True"}
                    self._send_json(
                        200,
                        {"items": service.health_items(include_archived)},
                    )
                elif parts == ["api", "health", "records"]:
                    start_text = query.get("start", [""])[0]
                    end_text = query.get("end", [""])[0]
                    start = (
                        date.fromisoformat(start_text)
                        if start_text
                        else None
                    )
                    end = date.fromisoformat(end_text) if end_text else None
                    tz_text = query.get("tz_offset", [""])[0]
                    tz_offset = int(tz_text) if tz_text else None
                    item_id = query.get("item_id", [""])[0] or None
                    self._send_json(
                        200,
                        {
                            "records": service.health_records(
                                start, end, tz_offset, item_id
                            )
                        },
                    )
                elif parts == ["api", "health", "daily"]:
                    day = date.fromisoformat(
                        query.get("date", [date.today().isoformat()])[0]
                    )
                    tz_text = query.get("tz_offset", [""])[0]
                    tz_offset = int(tz_text) if tz_text else None
                    self._send_json(
                        200, service.health_daily(day, tz_offset)
                    )
                elif parts == ["api", "health", "weekly"]:
                    iso = date.today().isocalendar()
                    default_week = f"{iso[0]}-W{iso[1]:02d}"
                    start = query.get("start", [default_week])[0]
                    end = query.get("end", [start])[0]
                    tz_text = query.get("tz_offset", [""])[0]
                    tz_offset = int(tz_text) if tz_text else None
                    self._send_json(
                        200,
                        service.health_weekly(start, end, tz_offset),
                    )
                elif parts == ["api", "health", "report"]:
                    start = date.fromisoformat(
                        query.get("start", [date.today().isoformat()])[0]
                    )
                    end = date.fromisoformat(
                        query.get("end", [start.isoformat()])[0]
                    )
                    tz_text = query.get("tz_offset", [""])[0]
                    tz_offset = int(tz_text) if tz_text else None
                    sheets = service.health_report_sheets(
                        start, end, tz_offset
                    )
                    filename = (
                        f"健康报告_{start.isoformat()}_"
                        f"{end.isoformat()}.xlsx"
                    )
                    self._send_file(
                        200,
                        xlsx_workbook(sheets),
                        XLSX_CONTENT_TYPE,
                        filename,
                    )
                else:
                    self._send_json(404, {"error": "未找到接口"})

            def _post(self) -> None:
                parsed = urlparse(self.path)
                parts = [part for part in parsed.path.split("/") if part]
                payload = self._read_json()
                if parts == ["api", "transitions"]:
                    service.transition(
                        str(payload.get("target", "")),
                        payload.get("completion_notes"),
                        payload.get("rest_category"),
                        payload.get("rest_item"),
                    )
                    self._send_json(200, {"ok": True})
                elif parts == ["api", "tasks"]:
                    service.start_task(
                        str(payload.get("name", "")),
                        str(payload.get("description", "")),
                        str(payload.get("plan", "")),
                        payload.get("estimated_minutes"),
                        payload.get("goal_id"),
                    )
                    self._send_json(200, {"ok": True})
                elif parts == ["api", "goals"]:
                    goal_id = service.create_goal(**self._goal_kwargs(payload))
                    self._send_json(200, {"id": goal_id})
                elif parts == ["api", "settings"]:
                    settings = payload.get("settings")
                    if not isinstance(settings, dict):
                        raise ValueError("settings 必须是对象")
                    service.set_settings(
                        {str(key): str(value) for key, value in settings.items()}
                    )
                    self._send_json(200, {"ok": True})
                elif parts == ["api", "health", "items"]:
                    item_id = service.create_health_item(
                        str(payload.get("name", "")),
                        str(payload.get("kind", "")),
                        str(payload.get("unit", "")),
                        payload.get("unit_amount", 0),
                        payload.get("unit_points", 0),
                        str(payload.get("note", "") or ""),
                        int(payload.get("sort_order", 0) or 0),
                    )
                    self._send_json(200, {"id": item_id})
                elif parts == ["api", "health", "records"]:
                    record_id = service.add_health_record(
                        str(payload.get("item_id", "")),
                        payload.get("quantity"),
                        payload.get("occurred_at"),
                        str(payload.get("note", "") or ""),
                    )
                    self._send_json(200, {"id": record_id})
                else:
                    self._send_json(404, {"error": "未找到接口"})

            def _put(self) -> None:
                parsed = urlparse(self.path)
                parts = [part for part in parsed.path.split("/") if part]
                payload = self._read_json()
                if len(parts) == 3 and parts[:2] == ["api", "goals"]:
                    service.update_goal(
                        parts[2], **self._goal_kwargs(payload)
                    )
                    self._send_json(200, {"ok": True})
                elif parts == ["api", "timeline", "boundary"]:
                    timeline = service.adjust_segment_boundary(
                        str(payload.get("before_id", "")),
                        str(payload.get("after_id", "")),
                        str(payload.get("at", "")),
                        payload.get("tz_offset"),
                    )
                    self._send_json(200, {"timeline": timeline})
                elif len(parts) == 4 and parts[:3] == ["api", "health", "items"]:
                    fields = {
                        key: payload[key]
                        for key in (
                            "name",
                            "kind",
                            "unit",
                            "unit_points",
                            "note",
                            "sort_order",
                            "archived",
                        )
                        if payload.get(key) is not None
                    }
                    service.update_health_item(parts[3], **fields)
                    self._send_json(200, {"ok": True})
                elif len(parts) == 4 and parts[:3] == ["api", "health", "records"]:
                    fields = {
                        key: payload[key]
                        for key in ("quantity", "occurred_at", "note")
                        if payload.get(key) is not None
                    }
                    service.update_health_record(parts[3], **fields)
                    self._send_json(200, {"ok": True})
                else:
                    self._send_json(404, {"error": "未找到接口"})

            def _patch(self) -> None:
                parsed = urlparse(self.path)
                parts = [part for part in parsed.path.split("/") if part]
                payload = self._read_json()
                if len(parts) == 4 and parts[:2] == ["api", "tasks"]:
                    task_id, action = parts[2], parts[3]
                    if action == "completion":
                        service.update_completion_notes(
                            task_id,
                            str(payload.get("completion_notes", "")),
                        )
                    elif action == "completed":
                        service.update_task_completed(
                            task_id, bool(payload.get("is_completed"))
                        )
                    else:
                        self._send_json(404, {"error": "未找到接口"})
                        return
                    self._send_json(200, {"ok": True})
                else:
                    self._send_json(404, {"error": "未找到接口"})

            def _delete(self) -> None:
                parsed = urlparse(self.path)
                parts = [part for part in parsed.path.split("/") if part]
                if len(parts) == 3 and parts[:2] == ["api", "goals"]:
                    service.delete_goal(parts[2])
                    self._send_json(200, {"ok": True})
                elif len(parts) == 4 and parts[:3] == ["api", "health", "items"]:
                    service.delete_health_item(parts[3])
                    self._send_json(200, {"ok": True})
                elif len(parts) == 4 and parts[:3] == ["api", "health", "records"]:
                    service.delete_health_record(parts[3])
                    self._send_json(200, {"ok": True})
                else:
                    self._send_json(404, {"error": "未找到接口"})

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length <= 0:
                    return {}
                raw = self.rfile.read(length)
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as error:
                    raise ValueError("请求数据不是有效的 JSON") from error
                if not isinstance(payload, dict):
                    raise ValueError("请求数据必须是 JSON 对象")
                return payload

            def _goal_kwargs(self, payload: dict[str, Any]) -> dict[str, Any]:
                data = dict(payload)
                for key in ("created_date", "start_date", "end_date"):
                    if key not in data:
                        raise ValueError(f"缺少字段：{key}")
                    data[key] = date.fromisoformat(str(data[key]))
                return data

            def _send_json(self, status: int, payload: Any) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _send_html(self, status: int, html: str) -> None:
                body = html.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _send_file(
                self,
                status: int,
                payload: bytes,
                content_type: str,
                filename: str,
            ) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(payload)))
                self.send_header(
                    "Content-Disposition",
                    'attachment; filename="weekly-goals.xlsx"; '
                    f"filename*=UTF-8''{quote(filename)}",
                )
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: Any) -> None:
                return

        self.server = ThreadingHTTPServer((self.host, self.port), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True
        )
        self.thread.start()
        return self.url

    def serve_forever(self) -> None:
        if self.server is None:
            self.start()
        if self.thread is not None:
            self.thread.join()

    def stop(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        if self.thread is not None:
            self.thread.join(timeout=3)
            self.thread = None


def main() -> int:
    if hasattr(time, "tzset"):
        os.environ.setdefault(
            "TZ", os.environ.get("DIARY_TZ", "Asia/Shanghai")
        )
        time.tzset()
    database_path = Path(
        os.environ.get("DIARY_DB_PATH", str(default_database_path()))
    )
    host = os.environ.get("DIARY_HOST", "0.0.0.0")
    port = int(os.environ.get("DIARY_PORT", "8080"))
    service = DiaryService(Database(database_path))
    server = DiaryServer(service, host, port)
    url = server.start()
    print(f"服务监听 {host}:{port}")
    if host in {"0.0.0.0", ""}:
        print(f"手机浏览器打开：http://<Linux 局域网 IP>:{port}/")
    else:
        print(f"手机浏览器打开：{url}")
    print(f"数据库：{database_path}")
    print("统计页面：/stats")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
