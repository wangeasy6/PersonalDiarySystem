from __future__ import annotations

import io
import json
import sqlite3
import threading
import zipfile
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from .service import DiaryService

PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>个人管理系统 - 统计</title>
  <style>
    :root { color-scheme: light; font-family: "Segoe UI", "Microsoft YaHei", sans-serif; }
    body { margin: 0; background: #f3f5f8; color: #202633; }
    main { max-width: 1080px; margin: 32px auto; padding: 0 20px; }
    h1 { margin: 0 0 20px; font-size: 26px; }
    .filters, .card { background: white; border: 1px solid #e1e5eb; border-radius: 12px; }
    .filters { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; padding: 16px; }
    .mode { display: flex !important; grid-template-columns: none !important; gap: 8px !important; align-items: center; flex-direction: row; }
    .mode select { min-height: 36px; }
    label { display: grid; gap: 6px; color: #526071; font-size: 13px; }
    input, button { min-height: 36px; border: 1px solid #cbd3dd; border-radius: 7px; padding: 0 10px; }
    button { background: #245caa; border-color: #245caa; color: white; cursor: pointer; }
    .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin: 16px 0; }
    .card { padding: 18px; }
    .caption { color: #647184; font-size: 13px; }
    .value { margin-top: 8px; font-size: 24px; font-weight: 650; }
    section { margin-top: 16px; }
    h2 { font-size: 18px; }
    table { width: 100%; border-collapse: collapse; background: white; border-radius: 10px; overflow: hidden; }
    th, td { padding: 11px 12px; border-bottom: 1px solid #e7eaf0; text-align: left; }
    th { color: #526071; font-size: 13px; }
    #daily { overflow-x: auto; overflow-y: hidden; padding: 4px 2px 12px; scroll-behavior: smooth; }
    .daily-grid { display: flex; gap: 12px; width: max-content; }
    .day-chart { display: grid; grid-template-columns: 220px 132px; gap: 18px; align-items: center; flex: 0 0 392px; min-height: 210px; box-sizing: border-box; background: #fafbfd; border: 1px solid #dfe4ec; border-radius: 12px; padding: 14px; }
    .legend { display: grid; gap: 8px; }
    .legend-item { display: flex; align-items: center; gap: 8px; color: #526071; font-size: 13px; }
    .legend-dot { width: 12px; height: 12px; border-radius: 3px; flex: 0 0 auto; }
    .pie { width: 132px; height: 132px; border-radius: 50%; border: 1px solid #dfe4ec; }
    .total-row { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; border-top: 2px solid #dfe4ec; padding-top: 14px; margin-top: 14px; }
    .total-row strong { display: block; margin-top: 5px; font-size: 18px; }
    #message { color: #a53d33; margin: 12px 0; }
    .note { color: #647184; font-size: 13px; }
    .week-picker { display: inline-flex; gap: 6px; align-items: center; }
    .week-picker select { min-height: 36px; }
    .week-hint { color: #647184; font-size: 12px; align-self: center; max-width: 460px; }
    #weekly-export { background: #3f7d4a; border-color: #3f7d4a; }
    .weekly-toolbar { display: flex; align-items: center; gap: 12px; margin: 10px 0; }
    .weekly-chart { overflow-x: auto; padding-bottom: 8px; }
    .pie { cursor: pointer; }
    .pie:focus-visible { outline: 3px solid #245caa; outline-offset: 3px; }
    .timeline-overlay { position: fixed; inset: 0; z-index: 30; display: flex; justify-content: flex-end; background: rgba(16, 24, 40, 0.45); }
    .timeline-overlay[hidden] { display: none; }
    .timeline-panel { width: min(960px, 100%); height: 100%; display: flex; flex-direction: column; background: #f7f9fc; box-shadow: -10px 0 30px rgba(16, 24, 40, 0.2); }
    .timeline-header { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; padding: 14px 18px; background: white; border-bottom: 1px solid #e1e5eb; }
    .timeline-header h2 { margin: 0; font-size: 18px; }
    .timeline-header .note { margin-right: auto; }
    .timeline-header button { min-height: 32px; }
    .timeline-header button.secondary { background: white; color: #245caa; border-color: #cbd3dd; }
    .timeline-header button:disabled { color: #9aa8bd; border-color: #dfe4ec; cursor: default; }
    .timeline-body { flex: 1; overflow: auto; padding: 8px 18px 20px; }
    .timeline-axis-row, .timeline-row { display: grid; grid-template-columns: 92px 1fr 148px; gap: 10px; align-items: center; grid-template-areas: "time track title"; }
    .timeline-axis-row { grid-template-columns: 92px 1fr 148px; grid-template-areas: "spacer track spacer2"; padding: 2px 0 4px; }
    .timeline-axis { grid-area: track; position: relative; height: 18px; color: #8a97a8; font-size: 11px; }
    .timeline-axis span { position: absolute; transform: translateX(-50%); }
    .timeline-axis span:first-child { transform: none; }
    .timeline-axis span:last-child { transform: translateX(-100%); }
    .timeline-time { grid-area: time; color: #526071; font-size: 12px; line-height: 1.35; }
    .timeline-time strong { display: block; color: #202633; font-weight: 600; }
    .timeline-track { grid-area: track; position: relative; height: 30px; border-radius: 7px; background: #eef2f8; background-image: repeating-linear-gradient(90deg, #dfe5ee 0 1px, transparent 1px calc(100% / 24)); }
    .timeline-bar { position: absolute; top: 4px; bottom: 4px; border-radius: 5px; min-width: 4px; }
    .timeline-handle { position: absolute; top: -6px; bottom: -6px; width: 14px; min-height: 0; padding: 0; border: 1px solid #9aa8bd; border-radius: 5px; background: white; cursor: ew-resize; touch-action: none; }
    .timeline-handle.start { left: -7px; }
    .timeline-handle.end { right: -7px; }
    .timeline-handle:active { background: #eef4ff; }
    .timeline-title { grid-area: title; font-size: 13px; line-height: 1.35; }
    .timeline-title strong { display: block; font-size: 14px; }
    .timeline-title span { color: #647184; font-size: 12px; }
    .timeline-empty { color: #647184; padding: 24px 0; text-align: center; }
    .timeline-hint { margin: 6px 0 10px 102px; }
    @media (max-width: 640px) {
      .timeline-axis-row { display: none; }
      .timeline-row { grid-template-columns: 70px 1fr; grid-template-areas: "time track" "title title"; }
      .timeline-title { padding-left: 80px; }
      .timeline-hint { margin-left: 80px; }
      .timeline-handle { width: 20px; }
      .timeline-handle.start { left: -10px; }
      .timeline-handle.end { right: -10px; }
    }
  </style>
</head>
<body>
<main>
  <h1>个人管理系统 · 统计</h1>
  <div class="filters">
    <label class="mode">查询方式
      <select id="mode">
        <option value="day">单日查询</option>
        <option value="range">起止日期查询</option>
        <option value="week">单周查询</option>
        <option value="week_range">起止周查询</option>
      </select>
    </label>
    <label id="start-label">开始日期<input id="start" type="date"></label>
    <label id="end-label">结束日期<input id="end" type="date"></label>
    <label id="week-start-label">起始周
      <span class="week-picker">
        <select id="week-start-year"></select>
        <select id="week-start-number"></select>
      </span>
    </label>
    <label id="week-end-label">结束周
      <span class="week-picker">
        <select id="week-end-year"></select>
        <select id="week-end-number"></select>
      </span>
    </label>
    <button id="refresh">查询</button>
    <button id="weekly-export" type="button" hidden>导出周目标 Excel</button>
    <button id="health-export" type="button" hidden>导出健康报告</button>
    <span id="week-hint" class="week-hint"></span>
  </div>
  <div id="message" role="status"></div>
  <div id="totals" class="cards"></div>
  <section class="card" id="daily-section">
    <h2>每日状态时长</h2>
    <div id="daily"></div>
  </section>
  <section class="card" id="weekly-section" hidden>
    <h2>周目标完成情况</h2>
    <div id="weekly-summary" class="cards"></div>
    <div id="weekly-range" class="note"></div>
    <table>
      <thead><tr><th>目标题目</th><th>类别</th><th>进度</th><th>完成情况</th><th>累计工时</th><th>获得分数</th></tr></thead>
      <tbody id="weekly-goals"></tbody>
    </table>
    <div id="weekly-empty" class="note" hidden>该周没有周目标。</div>
  </section>
  <section class="card" id="weekly-chart-section" hidden>
    <h2>每周分数</h2>
    <div id="weekly-chart" class="weekly-chart"></div>
  </section>
  <section class="card" id="health-section" hidden>
    <h2>健康统计</h2>
    <div id="health-summary" class="cards"></div>
    <div id="health-range" class="note"></div>
    <table>
      <thead><tr><th>项目</th><th>次数</th><th>数量</th><th>得分</th></tr></thead>
      <tbody id="health-rows"></tbody>
    </table>
    <div id="health-empty" class="note" hidden>当天没有健康记录。</div>
  </section>
  <section class="card" id="health-chart-section" hidden>
    <h2>每周健康分</h2>
    <div id="health-range-week" class="note"></div>
    <div id="health-chart" class="weekly-chart"></div>
  </section>
  <section id="tasks-section">
    <h2>已保存任务</h2>
    <div id="task-count" class="note"></div>
    <table><thead><tr><th>任务名称</th><th>实际执行时间</th></tr></thead>
      <tbody id="tasks"></tbody></table>
  </section>
</main>
<div id="timeline" class="timeline-overlay" hidden>
  <div class="timeline-panel" role="dialog" aria-modal="true" aria-labelledby="timeline-heading">
    <header class="timeline-header">
      <h2 id="timeline-heading">流水账</h2>
      <span id="timeline-sub" class="note"></span>
      <button id="timeline-undo" class="secondary" type="button" disabled>撤销调整</button>
      <button id="timeline-close" class="secondary" type="button">关闭</button>
    </header>
    <div class="timeline-body">
      <div class="timeline-axis-row" aria-hidden="true">
        <div class="timeline-axis" id="timeline-axis"></div>
      </div>
      <div class="note timeline-hint">拖动色条两端调整时长；调整执行区间会同步任务实际时长、目标累计工时和日志。</div>
      <div id="timeline-list"></div>
    </div>
  </div>
</div>
<script>
const labels = {SCHEDULE: "调度", EXECUTE: "执行", BIOLOGICAL: "生理起居", CONSUMER: "消费者"};
const colors = {SCHEDULE: "#4381d6", EXECUTE: "#e0a12f", BIOLOGICAL: "#55a868", CONSUMER: "#a66cc1"};
const seconds = value => {
  const n = Math.max(0, Math.floor(value || 0));
  const h = Math.floor(n / 3600), m = Math.floor(n % 3600 / 60), s = n % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
};
const localDate = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
};
document.querySelector("#start").value = localDate();
document.querySelector("#end").value = localDate();
const modeInput = document.querySelector("#mode");
const weekStartYear = document.querySelector("#week-start-year");
const weekStartNumber = document.querySelector("#week-start-number");
const weekEndYear = document.querySelector("#week-end-year");
const weekEndNumber = document.querySelector("#week-end-number");
let currentWeekly = null;
let currentHealthRange = null;

const pad2 = value => String(value).padStart(2, "0");
const isoWeekStart = (year, week) => {
  const jan4 = new Date(Date.UTC(year, 0, 4));
  const weekday = jan4.getUTCDay() || 7;
  return new Date(Date.UTC(year, 0, 4 - weekday + 1 + (week - 1) * 7));
};
const weeksInIsoYear = year =>
  Math.round((isoWeekStart(year + 1, 1) - isoWeekStart(year, 1)) / 604800000);
const formatIsoDate = value =>
  `${value.getUTCFullYear()}-${pad2(value.getUTCMonth() + 1)}-${pad2(value.getUTCDate())}`;
const weekRange = (year, week) => {
  const start = isoWeekStart(year, week);
  const end = new Date(start);
  end.setUTCDate(start.getUTCDate() + 6);
  return {start: formatIsoDate(start), end: formatIsoDate(end)};
};
const isoWeekOfToday = () => {
  const now = new Date();
  const value = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
  const weekday = value.getUTCDay() || 7;
  value.setUTCDate(value.getUTCDate() + 4 - weekday);
  const year = value.getUTCFullYear();
  const yearStart = new Date(Date.UTC(year, 0, 1));
  return {year, week: Math.ceil((((value - yearStart) / 86400000) + 1) / 7)};
};
const currentYear = new Date().getFullYear();
for (const yearSelect of [weekStartYear, weekEndYear]) {
  for (let year = currentYear - 10; year <= currentYear + 2; year += 1) {
    const option = document.createElement("option");
    option.value = String(year);
    option.textContent = `${year} 年`;
    yearSelect.append(option);
  }
  yearSelect.value = String(currentYear);
}
const todayWeek = isoWeekOfToday();
function populateWeekSelect(yearSelect, weekSelect, preferredWeek) {
  const year = Number(yearSelect.value);
  const count = weeksInIsoYear(year);
  weekSelect.replaceChildren();
  for (let week = 1; week <= count; week += 1) {
    const option = document.createElement("option");
    option.value = String(week);
    option.textContent = `第${week}周`;
    weekSelect.append(option);
  }
  weekSelect.value = String(Math.min(Math.max(preferredWeek || 1, 1), count));
}
populateWeekSelect(weekStartYear, weekStartNumber, todayWeek.week);
populateWeekSelect(weekEndYear, weekEndNumber, todayWeek.week);
const selectedWeek = prefix => ({
  year: Number(document.querySelector(`#week-${prefix}-year`).value),
  week: Number(document.querySelector(`#week-${prefix}-number`).value),
});
const weekLabel = (year, week) => `${year}-W${pad2(week)}`;
const compareWeek = (left, right) => left.year - right.year || left.week - right.week;
function updateWeekHint() {
  const mode = modeInput.value;
  const hint = document.querySelector("#week-hint");
  if (mode !== "week" && mode !== "week_range") {
    hint.textContent = "";
    return;
  }
  const start = weekRange(Number(weekStartYear.value), Number(weekStartNumber.value));
  let text = `起始周：${start.start} ~ ${start.end}`;
  if (mode === "week_range") {
    const end = weekRange(Number(weekEndYear.value), Number(weekEndNumber.value));
    text += `；结束周：${end.start} ~ ${end.end}`;
  }
  hint.textContent = text;
}
function syncQueryMode() {
  const mode = modeInput.value;
  const isDay = mode === "day";
  const isRange = mode === "range";
  const isWeek = mode === "week";
  const isWeekRange = mode === "week_range";
  document.querySelector("#start-label").style.display = (isDay || isRange) ? "grid" : "none";
  document.querySelector("#end-label").style.display = isRange ? "grid" : "none";
  document.querySelector("#week-start-label").style.display = (isWeek || isWeekRange) ? "grid" : "none";
  document.querySelector("#week-end-label").style.display = isWeekRange ? "grid" : "none";
  document.querySelector("#weekly-export").hidden = !(isWeek || isWeekRange);
  if (isDay) {
    document.querySelector("#end").value = document.querySelector("#start").value;
  }
  if (!isWeek && !isWeekRange) {
    document.querySelector("#weekly-section").hidden = true;
    document.querySelector("#weekly-chart-section").hidden = true;
    currentWeekly = null;
  }
  updateWeekHint();
}
modeInput.addEventListener("change", syncQueryMode);
document.querySelector("#start").addEventListener("change", () => {
  if (modeInput.value === "day") document.querySelector("#end").value = document.querySelector("#start").value;
});
for (const yearSelect of [weekStartYear, weekEndYear]) {
  yearSelect.addEventListener("change", () => {
    const weekSelect = yearSelect === weekStartYear ? weekStartNumber : weekEndNumber;
    populateWeekSelect(yearSelect, weekSelect, Number(weekSelect.value));
    updateWeekHint();
  });
}
for (const weekSelect of [weekStartNumber, weekEndNumber]) {
  weekSelect.addEventListener("change", updateWeekHint);
}
syncQueryMode();
let wheelNavigating = false;
document.querySelector("#daily").addEventListener("wheel", event => {
  const daily = document.querySelector("#daily");
  if (Math.abs(event.deltaY) <= Math.abs(event.deltaX) || wheelNavigating) return;
  event.preventDefault();
  wheelNavigating = true;
  const card = daily.querySelector(".day-chart");
  const step = card ? card.getBoundingClientRect().width + 12 : 404;
  const direction = event.deltaY > 0 ? 1 : -1;
  daily.scrollBy({left: direction * step, behavior: "smooth"});
  window.setTimeout(() => { wheelNavigating = false; }, 450);
}, {passive: false});

function renderWeeklySummary(week) {
  document.querySelector("#weekly-range").textContent =
    `${week.label}：${week.start_date} ~ ${week.end_date}`;
  const summary = document.querySelector("#weekly-summary");
  summary.replaceChildren();
  for (const [caption, value] of [
    ["周分数", Number(week.score || 0).toFixed(2)],
    ["周目标数", String(week.goal_count || 0)],
    ["已完成", String(week.completed_count || 0)],
  ]) {
    const card = document.createElement("div");
    card.className = "card";
    const captionNode = document.createElement("div");
    captionNode.className = "caption";
    captionNode.textContent = caption;
    const valueNode = document.createElement("div");
    valueNode.className = "value";
    valueNode.textContent = value;
    card.append(captionNode, valueNode);
    summary.append(card);
  }
  const body = document.querySelector("#weekly-goals");
  body.replaceChildren();
  for (const goal of week.goals) {
    const row = document.createElement("tr");
    const cells = [
      goal.title,
      goal.category,
      `${goal.progress}%`,
      goal.is_completed ? "已完成" : "未完成",
      Number(goal.accumulated_hours || 0).toFixed(2),
      Number(goal.earned_score || 0).toFixed(2),
    ];
    for (const text of cells) {
      const cell = document.createElement("td");
      cell.textContent = text;
      row.append(cell);
    }
    body.append(row);
  }
  document.querySelector("#weekly-empty").hidden = week.goals.length > 0;
}

function renderWeeklyChart(weeks) {
  renderLineChart("weekly-chart", weeks, "#245caa");
}

function renderLineChart(containerId, weeks, color) {
  const container = document.querySelector(`#${containerId}`);
  container.replaceChildren();
  if (!weeks.length) {
    const note = document.createElement("div");
    note.className = "note";
    note.textContent = "没有可显示的周。";
    container.append(note);
    return;
  }
  const width = Math.max(640, weeks.length * 56);
  const height = 240;
  const left = 48;
  const right = 18;
  const top = 18;
  const bottom = 40;
  const innerWidth = width - left - right;
  const innerHeight = height - top - bottom;
  const maxScore = Math.max(1, ...weeks.map(week => Math.max(0, Number(week.score) || 0)));
  const minScore = Math.min(0, ...weeks.map(week => Number(week.score) || 0));
  const span = Math.max(1, maxScore - minScore);
  const step = weeks.length > 1 ? innerWidth / (weeks.length - 1) : 0;
  const x = index => left + index * step;
  const y = score => top + innerHeight - ((Number(score) || 0) - minScore) / span * innerHeight;
  const grid = [0, 0.25, 0.5, 0.75, 1].map(fraction => {
    const lineY = top + innerHeight - fraction * innerHeight;
    const value = (minScore + span * fraction).toFixed(1);
    return `<line x1="${left}" y1="${lineY.toFixed(1)}" x2="${width - right}" y2="${lineY.toFixed(1)}" stroke="#e1e5eb" stroke-width="1"/>` +
      `<text x="${left - 8}" y="${(lineY + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="#8a97a8">${value}</text>`;
  }).join("");
  const points = weeks.map((week, index) => `${x(index).toFixed(1)},${y(week.score).toFixed(1)}`).join(" ");
  const dots = weeks.map((week, index) =>
    `<circle cx="${x(index).toFixed(1)}" cy="${y(week.score).toFixed(1)}" r="3.5" fill="${color}">` +
    `<title>${week.label}：${Number(week.score || 0).toFixed(2)} 分</title></circle>`
  ).join("");
  const labelStep = Math.max(1, Math.ceil(weeks.length / 12));
  const labels = weeks.map((week, index) => {
    if (index % labelStep !== 0 && index !== weeks.length - 1) return "";
    return `<text x="${x(index).toFixed(1)}" y="${height - 14}" text-anchor="middle" font-size="10" fill="#526071">${week.label.slice(5)}</text>`;
  }).join("");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("width", String(width));
  svg.setAttribute("height", String(height));
  svg.innerHTML =
    grid +
    `<polyline points="${points}" fill="none" stroke="${color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>` +
    dots +
    labels;
  container.append(svg);
}

async function loadWeeklyQuery(message, mode) {
  const startWeek = selectedWeek("start");
  const endWeek = mode === "week" ? startWeek : selectedWeek("end");
  if (compareWeek(startWeek, endWeek) > 0) {
    message.textContent = "结束周不能早于开始周";
    return;
  }
  const startLabel = weekLabel(startWeek.year, startWeek.week);
  const endLabel = weekLabel(endWeek.year, endWeek.week);
  try {
    const params = new URLSearchParams({start: startLabel, end: endLabel});
    const response = await fetch(`/api/weekly?${params}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "周目标读取失败");
    currentWeekly = {start: data.start_week.label, end: data.end_week.label};
    if (mode === "week") {
      renderWeeklySummary(data.weeks[0]);
      document.querySelector("#weekly-section").hidden = false;
      document.querySelector("#weekly-chart-section").hidden = true;
    } else {
      renderWeeklyChart(data.weeks);
      document.querySelector("#weekly-section").hidden = true;
      document.querySelector("#weekly-chart-section").hidden = false;
    }
  } catch (error) {
    message.textContent = error.message;
  }
}

function hideHealthPanels() {
  document.querySelector("#health-section").hidden = true;
  document.querySelector("#health-chart-section").hidden = true;
}

const signedValue = value => {
  const number = Number(value || 0);
  return number >= 0 ? `+${number.toFixed(2)}` : number.toFixed(2);
};

function renderHealthDay(data) {
  document.querySelector("#health-range").textContent = `${data.date} 健康统计`;
  const summary = document.querySelector("#health-summary");
  summary.replaceChildren();
  for (const [caption, value] of [
    ["净分", signedValue(data.score)],
    ["加分", signedValue(data.reward_points)],
    ["减分", signedValue(data.penalty_points)],
  ]) {
    const card = document.createElement("div");
    card.className = "card";
    const captionNode = document.createElement("div");
    captionNode.className = "caption";
    captionNode.textContent = caption;
    const valueNode = document.createElement("div");
    valueNode.className = "value";
    valueNode.textContent = value;
    card.append(captionNode, valueNode);
    summary.append(card);
  }
  const body = document.querySelector("#health-rows");
  body.replaceChildren();
  for (const item of data.items) {
    const row = document.createElement("tr");
    for (const text of [
      item.name,
      String(item.count),
      `${Number(item.quantity).toLocaleString()} ${item.unit_label}`,
      signedValue(item.points),
    ]) {
      const cell = document.createElement("td");
      cell.textContent = text;
      row.append(cell);
    }
    body.append(row);
  }
  document.querySelector("#health-empty").hidden = data.items.length > 0;
  document.querySelector("#health-section").hidden = false;
  document.querySelector("#health-chart-section").hidden = true;
}

async function loadHealthDay(day) {
  try {
    const params = new URLSearchParams({
      date: day,
      tz_offset: String(-new Date().getTimezoneOffset()),
    });
    const response = await fetch(`/api/health/daily?${params}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "读取健康统计失败");
    renderHealthDay(data);
  } catch (error) {
    document.querySelector("#message").textContent = error.message;
  }
}

function renderHealthWeek(data) {
  const total = data.weeks.reduce(
    (sum, week) => sum + Number(week.score || 0),
    0
  );
  document.querySelector("#health-range-week").textContent =
    data.weeks.length === 1
      ? `${data.weeks[0].label} 健康分 ${signedValue(data.weeks[0].score)}`
      : `${data.start_week.label} ~ ${data.end_week.label}，合计 ${signedValue(total)} 分`;
  renderLineChart("health-chart", data.weeks, "#3f7d4a");
  document.querySelector("#health-section").hidden = true;
  document.querySelector("#health-chart-section").hidden = false;
}

async function loadHealthWeek(startLabel, endLabel) {
  try {
    const params = new URLSearchParams({
      start: startLabel,
      end: endLabel,
      tz_offset: String(-new Date().getTimezoneOffset()),
    });
    const response = await fetch(`/api/health/weekly?${params}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "读取健康周统计失败");
    renderHealthWeek(data);
  } catch (error) {
    document.querySelector("#message").textContent = error.message;
  }
}

async function load() {
  const message = document.querySelector("#message");
  message.textContent = "";
  const mode = modeInput.value;
  let start;
  let end;
  if (mode === "week" || mode === "week_range") {
    const startWeek = selectedWeek("start");
    const endWeek = mode === "week" ? startWeek : selectedWeek("end");
    if (compareWeek(startWeek, endWeek) > 0) {
      message.textContent = "结束周不能早于开始周";
      return;
    }
    start = weekRange(startWeek.year, startWeek.week).start;
    end = weekRange(endWeek.year, endWeek.week).end;
    document.querySelector("#start").value = start;
    document.querySelector("#end").value = end;
  } else {
    start = document.querySelector("#start").value;
    end = mode === "day" ? start : document.querySelector("#end").value;
  }
  currentHealthRange = {start: start, end: end};
  document.querySelector("#health-export").hidden = false;
  const params = new URLSearchParams({start, end, tz_offset: String(-new Date().getTimezoneOffset())});
  try {
    const response = await fetch(`/api/stats?${params}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "统计数据读取失败");
    const totals = document.querySelector("#totals");
    totals.replaceChildren();
    for (const key of ["SCHEDULE", "EXECUTE", "BIOLOGICAL", "CONSUMER"]) {
      const card = document.createElement("div");
      card.className = "card";
      const caption = document.createElement("div");
      caption.className = "caption";
      caption.textContent = `${labels[key]}累计时长`;
      const value = document.createElement("div");
      value.className = "value";
      value.textContent = seconds(data.totals_seconds[key]);
      card.append(caption, value);
      totals.append(card);
    }
    const daily = document.querySelector("#daily");
    daily.replaceChildren();
    const keys = ["SCHEDULE", "EXECUTE", "BIOLOGICAL", "CONSUMER"];
    const grid = document.createElement("div");
    grid.className = "daily-grid";
    for (const row of data.daily) {
      const chart = document.createElement("div");
      chart.className = "day-chart";
      const legend = document.createElement("div");
      legend.className = "legend";
      const dateTitle = document.createElement("strong");
      dateTitle.textContent = row.date;
      legend.append(dateTitle);

      const total = keys.reduce((sum, key) => sum + Math.max(0, row[key] || 0), 0);
      let offset = 0;
      const stops = [];
      for (const key of keys) {
        const duration = Math.max(0, row[key] || 0);
        const item = document.createElement("div");
        item.className = "legend-item";
        const dot = document.createElement("span");
        dot.className = "legend-dot";
        dot.style.background = colors[key];
        item.append(dot, document.createTextNode(`${labels[key]} ${seconds(duration)}`));
        legend.append(item);
        if (total > 0) {
          const startPercent = offset;
          offset += duration / total * 100;
          stops.push(`${colors[key]} ${startPercent}% ${offset}%`);
        }
      }
      const pie = document.createElement("div");
      pie.className = "pie";
      pie.tabIndex = 0;
      pie.setAttribute("role", "button");
      pie.setAttribute("aria-label", `${row.date} 状态时长饼图，点击查看当天流水账`);
      pie.title = "点击查看当天流水账";
      pie.style.background = total > 0 ? `conic-gradient(${stops.join(", ")})` : "#e8edf4";
      pie.addEventListener("click", () => openTimeline(row.date));
      pie.addEventListener("keydown", event => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          openTimeline(row.date);
        }
      });

      chart.append(legend, pie);
      grid.append(chart);
    }
    daily.append(grid);
    const tasks = document.querySelector("#tasks");
    tasks.replaceChildren();
    for (const task of data.tasks) {
      const tr = document.createElement("tr");
      const name = document.createElement("td");
      name.textContent = task.name;
      const duration = document.createElement("td");
      duration.textContent = seconds(task.actual_seconds);
      tr.append(name, duration);
      tasks.append(tr);
    }
    document.querySelector("#task-count").textContent =
      `任务数：${data.saved_task_count}；已保存任务总时长：${seconds(data.saved_task_seconds)}` +
      (data.has_live_estimate ? "；当前状态时长为实时估算。" : "");
    if (mode === "week" || mode === "week_range") {
      await loadWeeklyQuery(message, mode);
    } else {
      document.querySelector("#weekly-section").hidden = true;
      document.querySelector("#weekly-chart-section").hidden = true;
      currentWeekly = null;
    }
    if (mode === "day") {
      await loadHealthDay(start);
    } else if (mode === "week" || mode === "week_range") {
      const startWeek = selectedWeek("start");
      const endWeek = mode === "week" ? startWeek : selectedWeek("end");
      await loadHealthWeek(
        weekLabel(startWeek.year, startWeek.week),
        weekLabel(endWeek.year, endWeek.week)
      );
    } else {
      hideHealthPanels();
    }
  } catch (error) {
    message.textContent = error.message;
  }
}
const timelineMinute = 60000;
let timelineData = null;
let timelineUndo = null;
const timelineRowViews = new Map();

const clockText = value => {
  const moment = new Date(value);
  return `${String(moment.getHours()).padStart(2, "0")}:${String(moment.getMinutes()).padStart(2, "0")}`;
};
const durationText = milliseconds => {
  const totalMinutes = Math.max(0, Math.round(milliseconds / timelineMinute));
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  if (hours && minutes) return `${hours} 小时 ${minutes} 分`;
  if (hours) return `${hours} 小时`;
  return `${minutes} 分钟`;
};
const timelineTzOffset = () => -new Date().getTimezoneOffset();

async function fetchTimeline(day) {
  const response = await fetch(`/api/timeline?date=${encodeURIComponent(day)}&tz_offset=${timelineTzOffset()}`);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "读取流水账失败");
  return data;
}

async function openTimeline(day) {
  try {
    timelineData = await fetchTimeline(day);
    timelineUndo = null;
    document.querySelector("#timeline-undo").disabled = true;
    document.querySelector("#timeline-sub").textContent = "";
    document.querySelector("#timeline").hidden = false;
    renderTimeline();
    document.querySelector("#timeline-close").focus();
  } catch (error) {
    document.querySelector("#message").textContent = error.message;
  }
}

function renderTimeline() {
  if (!timelineData) return;
  const data = timelineData;
  document.querySelector("#timeline-heading").textContent = `${data.date} · 流水账`;
  const axis = document.querySelector("#timeline-axis");
  axis.replaceChildren();
  for (const hour of [0, 6, 12, 18, 24]) {
    const tick = document.createElement("span");
    tick.style.left = `${(hour / 24) * 100}%`;
    tick.textContent = `${String(hour).padStart(2, "0")}:00`;
    axis.append(tick);
  }
  const list = document.querySelector("#timeline-list");
  list.replaceChildren();
  timelineRowViews.clear();
  if (!data.segments.length) {
    const empty = document.createElement("div");
    empty.className = "timeline-empty";
    empty.textContent = "当天没有状态记录";
    list.append(empty);
    return;
  }
  const dayStart = new Date(data.day_start).getTime();
  const dayEnd = new Date(data.day_end).getTime();
  const dayMilliseconds = Math.max(1, dayEnd - dayStart);
  const boundaries = new Map();
  for (const boundary of data.boundaries || []) {
    boundaries.set(`${boundary.before_id}|${boundary.after_id}`, boundary);
  }
  data.segments.forEach((segment, index) => {
    const start = new Date(segment.display_start).getTime();
    const end = new Date(segment.display_end).getTime();
    const row = document.createElement("div");
    row.className = "timeline-row";
    const time = document.createElement("div");
    time.className = "timeline-time";
    const startLabel = document.createElement("strong");
    startLabel.textContent = clockText(segment.display_start);
    const endLabel = document.createElement("span");
    endLabel.textContent = segment.active ? "– 现在" : `– ${clockText(segment.display_end)}`;
    time.append(startLabel, endLabel);
    const track = document.createElement("div");
    track.className = "timeline-track";
    const bar = document.createElement("div");
    bar.className = "timeline-bar";
    bar.style.background = colors[segment.status];
    bar.style.left = `${((start - dayStart) / dayMilliseconds) * 100}%`;
    bar.style.width = `${Math.max(0.6, ((end - start) / dayMilliseconds) * 100)}%`;
    track.append(bar);
    const title = document.createElement("div");
    title.className = "timeline-title";
    const titleText = document.createElement("strong");
    titleText.textContent = segment.title;
    const meta = document.createElement("span");
    meta.textContent = `${labels[segment.status]} · ${durationText(end - start)}`;
    title.append(titleText, meta);
    timelineRowViews.set(segment.id, {
      segment,
      bar,
      startLabel,
      endLabel,
      meta,
    });
    if (index > 0) {
      const previous = data.segments[index - 1];
      const boundary = boundaries.get(`${previous.id}|${segment.id}`);
      if (boundary && boundary.editable) {
        bar.append(makeTimelineHandle("start", boundary, segment, track, dayStart));
      }
    }
    if (!segment.active && index + 1 < data.segments.length) {
      const next = data.segments[index + 1];
      const boundary = boundaries.get(`${segment.id}|${next.id}`);
      if (boundary && boundary.editable) {
        bar.append(makeTimelineHandle("end", boundary, segment, track, dayStart));
      }
    }
    row.append(time, track, title);
    list.append(row);
  });
}

function makeTimelineHandle(edge, boundary, segment, track, dayStart) {
  const handle = document.createElement("button");
  handle.type = "button";
  handle.className = `timeline-handle ${edge}`;
  handle.title = edge === "start" ? "拖动调整开始时间" : "拖动调整结束时间";
  handle.setAttribute("aria-label", handle.title);
  handle.addEventListener("pointerdown", event => {
    event.preventDefault();
    const dayEnd = new Date(timelineData.day_end).getTime();
    const dayMilliseconds = Math.max(1, dayEnd - dayStart);
    const lower = new Date(boundary.min_at).getTime();
    const upper = new Date(boundary.max_at).getTime();
    const original = new Date(boundary.at).getTime();
    const segmentStart = new Date(segment.display_start).getTime();
    const segmentEnd = new Date(segment.display_end).getTime();
    const currentView = timelineRowViews.get(segment.id);
    const otherId = edge === "start" ? boundary.before_id : boundary.after_id;
    let target = original;
    let moved = false;
    const position = value => `${Math.max(0, Math.min(100, ((value - dayStart) / dayMilliseconds) * 100))}%`;
    const width = milliseconds => `${Math.max(0, Math.min(100, (milliseconds / dayMilliseconds) * 100))}%`;
    const applyPreview = () => {
      const otherView = timelineRowViews.get(otherId);
      if (edge === "start") {
        currentView.bar.style.left = position(target);
        currentView.bar.style.width = width(segmentEnd - target);
        currentView.startLabel.textContent = clockText(target);
        currentView.meta.textContent = `${labels[segment.status]} · ${durationText(segmentEnd - target)}`;
        if (otherView) {
          const otherStart = new Date(otherView.segment.display_start).getTime();
          otherView.bar.style.width = width(target - otherStart);
          otherView.endLabel.textContent = `– ${clockText(target)}`;
          otherView.meta.textContent = `${labels[otherView.segment.status]} · ${durationText(target - otherStart)}`;
        }
      } else {
        currentView.bar.style.width = width(target - segmentStart);
        currentView.endLabel.textContent = `– ${clockText(target)}`;
        currentView.meta.textContent = `${labels[segment.status]} · ${durationText(target - segmentStart)}`;
        if (otherView) {
          const otherEnd = new Date(otherView.segment.display_end).getTime();
          otherView.bar.style.left = position(target);
          otherView.bar.style.width = width(otherEnd - target);
          otherView.startLabel.textContent = clockText(target);
          otherView.meta.textContent = `${labels[otherView.segment.status]} · ${durationText(otherEnd - target)}`;
        }
      }
    };
    const onMove = moveEvent => {
      const rect = track.getBoundingClientRect();
      if (rect.width <= 0) return;
      let candidate = dayStart + ((moveEvent.clientX - rect.left) / rect.width) * dayMilliseconds;
      candidate = Math.round(candidate / 1000) * 1000;
      candidate = Math.min(upper, Math.max(lower, candidate));
      if (candidate !== original) moved = true;
      target = candidate;
      applyPreview();
    };
    const finish = async () => {
      handle.removeEventListener("pointermove", onMove);
      handle.removeEventListener("pointerup", finish);
      handle.removeEventListener("pointercancel", finish);
      if (handle.hasPointerCapture(event.pointerId)) {
        handle.releasePointerCapture(event.pointerId);
      }
      if (!moved || target === original) {
        renderTimeline();
        return;
      }
      await saveTimelineBoundary(boundary, target, original);
    };
    handle.setPointerCapture(event.pointerId);
    handle.addEventListener("pointermove", onMove);
    handle.addEventListener("pointerup", finish);
    handle.addEventListener("pointercancel", finish);
  });
  return handle;
}

async function saveTimelineBoundary(boundary, targetAt, originalAt) {
  const status = document.querySelector("#timeline-sub");
  status.textContent = "保存中…";
  try {
    const response = await fetch("/api/timeline/boundary", {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        before_id: boundary.before_id,
        after_id: boundary.after_id,
        at: new Date(targetAt).toISOString(),
        tz_offset: timelineTzOffset(),
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "保存调整失败");
    timelineData = data.timeline;
    timelineUndo = {
      before_id: boundary.before_id,
      after_id: boundary.after_id,
      at: new Date(originalAt).toISOString(),
      tz_offset: timelineTzOffset(),
    };
    document.querySelector("#timeline-undo").disabled = false;
    status.textContent = "";
    renderTimeline();
  } catch (error) {
    status.textContent = error.message;
    try {
      timelineData = await fetchTimeline(timelineData.date);
      renderTimeline();
    } catch (refreshError) {
      status.textContent = `${error.message}；${refreshError.message}`;
    }
  }
}

async function undoTimelineBoundary() {
  if (!timelineUndo) return;
  const undo = timelineUndo;
  timelineUndo = null;
  document.querySelector("#timeline-undo").disabled = true;
  const status = document.querySelector("#timeline-sub");
  status.textContent = "撤销中…";
  try {
    const response = await fetch("/api/timeline/boundary", {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(undo),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "撤销失败");
    timelineData = data.timeline;
    status.textContent = "";
    renderTimeline();
  } catch (error) {
    timelineUndo = undo;
    document.querySelector("#timeline-undo").disabled = false;
    status.textContent = error.message;
  }
}

function closeTimeline() {
  if (document.querySelector("#timeline").hidden) return;
  document.querySelector("#timeline").hidden = true;
  timelineData = null;
  timelineUndo = null;
  timelineRowViews.clear();
  load();
}

document.querySelector("#timeline-close").addEventListener("click", closeTimeline);
document.querySelector("#timeline-undo").addEventListener("click", undoTimelineBoundary);
document.querySelector("#timeline").addEventListener("click", event => {
  if (event.target === event.currentTarget) closeTimeline();
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape") closeTimeline();
});

document.querySelector("#weekly-export").addEventListener("click", () => {
  if (!currentWeekly) return;
  const params = new URLSearchParams({start: currentWeekly.start, end: currentWeekly.end});
  window.location.assign(`/api/weekly/export?${params}`);
});
document.querySelector("#health-export").addEventListener("click", () => {
  if (!currentHealthRange) return;
  const params = new URLSearchParams({
    start: currentHealthRange.start,
    end: currentHealthRange.end,
    tz_offset: String(-new Date().getTimezoneOffset()),
  });
  window.location.assign(`/api/health/report?${params}`);
});
document.querySelector("#refresh").addEventListener("click", load);
load();
</script>
</body>
</html>
"""


XLSX_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


def xlsx_workbook(sheets: list[tuple[str, list[list[object]]]]) -> bytes:
    from xml.sax.saxutils import escape

    def column_name(index: int) -> str:
        name = ""
        index += 1
        while index:
            index, remainder = divmod(index - 1, 26)
            name = chr(65 + remainder) + name
        return name

    def sheet_xml(rows: list[list[object]]) -> str:
        sheet_rows: list[str] = []
        for row_index, row in enumerate(rows, start=1):
            cells: list[str] = []
            for column_index, value in enumerate(row):
                reference = f"{column_name(column_index)}{row_index}"
                if isinstance(value, bool):
                    value = "是" if value else "否"
                if isinstance(value, (int, float)):
                    cells.append(f'<c r="{reference}"><v>{value}</v></c>')
                else:
                    text = escape("" if value is None else str(value))
                    cells.append(
                        f'<c r="{reference}" t="inlineStr"><is>'
                        f'<t xml:space="preserve">{text}</t></is></c>'
                    )
            sheet_rows.append(f'<row r="{row_index}">{"".join(cells)}</row>')
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<cols>"
            '<col min="1" max="1" width="14" customWidth="1"/>'
            '<col min="2" max="3" width="14" customWidth="1"/>'
            '<col min="4" max="9" width="20" customWidth="1"/>'
            "</cols>"
            f'<sheetData>{"".join(sheet_rows)}</sheetData>'
            "</worksheet>"
        )

    used_names: set[str] = set()
    attribute_quotes = {'"': "&quot;"}
    worksheet_parts: list[tuple[str, str]] = []
    workbook_sheets: list[str] = []
    content_overrides: list[str] = []
    workbook_rels: list[str] = []
    for index, (name, rows) in enumerate(sheets, start=1):
        sheet_name = "".join(
            "_" if character in "[]:*?/\\" else character
            for character in (name or f"Sheet{index}").strip()
        )[:31] or f"Sheet{index}"
        base_name = sheet_name
        suffix = 1
        while sheet_name in used_names:
            suffix += 1
            sheet_name = f"{base_name[:28]}_{suffix}"
        used_names.add(sheet_name)
        worksheet_parts.append(
            (f"xl/worksheets/sheet{index}.xml", sheet_xml(rows))
        )
        workbook_sheets.append(
            f'<sheet name="{escape(sheet_name, attribute_quotes)}" '
            f'sheetId="{index}" r:id="rId{index}"/>'
        )
        content_overrides.append(
            f'<Override PartName="/xl/worksheets/sheet{index}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
        workbook_rels.append(
            f'<Relationship Id="rId{index}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{index}.xml"/>'
        )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        f'{"".join(content_overrides)}'
        "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{"".join(workbook_sheets)}</sheets>'
        "</workbook>"
    )
    workbook_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{"".join(workbook_rels)}'
        "</Relationships>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml)
        for path, xml in worksheet_parts:
            archive.writestr(path, xml)
    return buffer.getvalue()


def xlsx_bytes(rows: list[list[object]]) -> bytes:
    return xlsx_workbook([("周目标完成情况", rows)])


class StatisticsServer:
    def __init__(self, service: DiaryService):
        self.service = service
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None

    def start(self) -> str:
        service = self.service

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                if parsed.path == "/":
                    body = PAGE.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if parsed.path == "/api/stats":
                    try:
                        query = parse_qs(parsed.query)
                        start = date.fromisoformat(query.get("start", [date.today().isoformat()])[0])
                        end = date.fromisoformat(query.get("end", [date.today().isoformat()])[0])
                        tz_text = query.get("tz_offset", [""])[0]
                        tz_offset = int(tz_text) if tz_text else None
                        result = service.statistics(start, end, tz_offset)
                        self._send_json(200, result)
                    except (ValueError, TypeError) as error:
                        self._send_json(400, {"error": str(error)})
                    except sqlite3.Error as error:
                        self._send_json(500, {"error": f"读取统计数据失败：{error}"})
                    return
                if parsed.path == "/api/timeline":
                    try:
                        query = parse_qs(parsed.query)
                        day = date.fromisoformat(
                            query.get("date", [date.today().isoformat()])[0]
                        )
                        tz_text = query.get("tz_offset", [""])[0]
                        tz_offset = int(tz_text) if tz_text else None
                        self._send_json(200, service.timeline(day, tz_offset))
                    except (ValueError, TypeError) as error:
                        self._send_json(400, {"error": str(error)})
                    except sqlite3.Error as error:
                        self._send_json(
                            500, {"error": f"读取流水账失败：{error}"}
                        )
                    return
                if parsed.path == "/api/weekly":
                    try:
                        query = parse_qs(parsed.query)
                        iso = date.today().isocalendar()
                        default_week = f"{iso[0]}-W{iso[1]:02d}"
                        start = query.get("start", [default_week])[0]
                        end = query.get("end", [start])[0]
                        self._send_json(
                            200, service.weekly_statistics(start, end)
                        )
                    except (ValueError, TypeError) as error:
                        self._send_json(400, {"error": str(error)})
                    except sqlite3.Error as error:
                        self._send_json(
                            500, {"error": f"读取周目标失败：{error}"}
                        )
                    return
                if parsed.path == "/api/weekly/export":
                    try:
                        query = parse_qs(parsed.query)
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
                    except ValueError as error:
                        self._send_json(400, {"error": str(error)})
                    except sqlite3.Error as error:
                        self._send_json(
                            500, {"error": f"导出周目标失败：{error}"}
                        )
                    return
                parts = [part for part in parsed.path.split("/") if part]
                if parts[:2] == ["api", "health"]:
                    try:
                        query = parse_qs(parsed.query)
                        tz_text = query.get("tz_offset", [""])[0]
                        tz_offset = int(tz_text) if tz_text else None
                        if parts == ["api", "health", "items"]:
                            include_archived = query.get(
                                "include_archived", ["0"]
                            )[0] in {"1", "true", "True"}
                            self._send_json(
                                200,
                                {
                                    "items": service.health_items(
                                        include_archived
                                    )
                                },
                            )
                        elif parts == ["api", "health", "records"]:
                            start_text = query.get("start", [""])[0]
                            end_text = query.get("end", [""])[0]
                            start = (
                                date.fromisoformat(start_text)
                                if start_text
                                else None
                            )
                            end = (
                                date.fromisoformat(end_text)
                                if end_text
                                else None
                            )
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
                                query.get(
                                    "date", [date.today().isoformat()]
                                )[0]
                            )
                            self._send_json(
                                200, service.health_daily(day, tz_offset)
                            )
                        elif parts == ["api", "health", "weekly"]:
                            iso = date.today().isocalendar()
                            default_week = f"{iso[0]}-W{iso[1]:02d}"
                            start = query.get("start", [default_week])[0]
                            end = query.get("end", [start])[0]
                            self._send_json(
                                200,
                                service.health_weekly(
                                    start, end, tz_offset
                                ),
                            )
                        elif parts == ["api", "health", "report"]:
                            start = date.fromisoformat(
                                query.get(
                                    "start", [date.today().isoformat()]
                                )[0]
                            )
                            end = date.fromisoformat(
                                query.get("end", [start.isoformat()])[0]
                            )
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
                    except (ValueError, TypeError) as error:
                        self._send_json(400, {"error": str(error)})
                    except sqlite3.Error as error:
                        self._send_json(
                            500, {"error": f"读取健康数据失败：{error}"}
                        )
                    return
                self._send_json(404, {"error": "未找到页面"})

            def do_PUT(self) -> None:
                parsed = urlparse(self.path)
                parts = [part for part in parsed.path.split("/") if part]
                if parsed.path == "/api/timeline/boundary":
                    try:
                        payload = self._read_json()
                        timeline = service.adjust_segment_boundary(
                            str(payload.get("before_id", "")),
                            str(payload.get("after_id", "")),
                            str(payload.get("at", "")),
                            payload.get("tz_offset"),
                        )
                        self._send_json(200, {"timeline": timeline})
                    except ValueError as error:
                        self._send_json(400, {"error": str(error)})
                    except RuntimeError as error:
                        self._send_json(409, {"error": str(error)})
                    except sqlite3.Error as error:
                        self._send_json(
                            500, {"error": f"保存流水账调整失败：{error}"}
                        )
                    return
                if len(parts) == 4 and parts[:3] == ["api", "health", "items"]:
                    try:
                        payload = self._read_json()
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
                    except (ValueError, TypeError) as error:
                        self._send_json(400, {"error": str(error)})
                    except sqlite3.Error as error:
                        self._send_json(
                            500, {"error": f"保存健康项目失败：{error}"}
                        )
                    return
                if len(parts) == 4 and parts[:3] == ["api", "health", "records"]:
                    try:
                        payload = self._read_json()
                        fields = {
                            key: payload[key]
                            for key in ("quantity", "occurred_at", "note")
                            if payload.get(key) is not None
                        }
                        service.update_health_record(parts[3], **fields)
                        self._send_json(200, {"ok": True})
                    except (ValueError, TypeError) as error:
                        self._send_json(400, {"error": str(error)})
                    except sqlite3.Error as error:
                        self._send_json(
                            500, {"error": f"保存健康记录失败：{error}"}
                        )
                    return
                self._send_json(404, {"error": "未找到接口"})

            def do_POST(self) -> None:
                parsed = urlparse(self.path)
                parts = [part for part in parsed.path.split("/") if part]
                if parts[:2] != ["api", "health"]:
                    self._send_json(404, {"error": "未找到接口"})
                    return
                try:
                    payload = self._read_json()
                    if parts == ["api", "health", "items"]:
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
                except ValueError as error:
                    self._send_json(400, {"error": str(error)})
                except RuntimeError as error:
                    self._send_json(409, {"error": str(error)})
                except sqlite3.Error as error:
                    self._send_json(
                        500, {"error": f"保存健康数据失败：{error}"}
                    )

            def do_DELETE(self) -> None:
                parsed = urlparse(self.path)
                parts = [part for part in parsed.path.split("/") if part]
                if len(parts) != 4 or parts[:2] != ["api", "health"]:
                    self._send_json(404, {"error": "未找到接口"})
                    return
                try:
                    if parts[2] == "items":
                        service.delete_health_item(parts[3])
                    elif parts[2] == "records":
                        service.delete_health_record(parts[3])
                    else:
                        self._send_json(404, {"error": "未找到接口"})
                        return
                    self._send_json(200, {"ok": True})
                except (ValueError, TypeError) as error:
                    self._send_json(400, {"error": str(error)})
                except sqlite3.Error as error:
                    self._send_json(
                        500, {"error": f"删除健康数据失败：{error}"}
                    )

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

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return f"http://127.0.0.1:{self.server.server_port}/"

    def stop(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        if self.thread is not None:
            self.thread.join(timeout=3)
            self.thread = None
