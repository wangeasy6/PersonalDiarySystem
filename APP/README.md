# 个人管理系统

## 环境

- Windows 11
- Python 3.10 或更高版本

## 安装和运行

```powershell
cd APP
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

在 Windows 资源管理器中，双击 `main.pyw` 可直接启动桌面程序且不显示命令行窗口。
若选择双击 `main.py`，Windows 通常会关联到普通 Python 解释器并显示命令行窗口；`main.pyw`
是无控制台窗口的推荐启动方式。

应用数据（SQLite 数据库）保存在程序目录下的 `diary.sqlite3`（开发运行时为 `APP\diary.sqlite3`）。
首次启动新版程序时，会将 `%LOCALAPPDATA%\PersonalDiarySystem\diary.sqlite3` 通过 SQLite 在线备份迁移到该位置，
并保留原数据库作为备份；如果目标位置已有未经本程序迁移的数据库，程序会提示冲突，不会覆盖数据。

桌面主窗口提供“查看统计”入口。统计页面通过本机回环地址提供，应用运行时自动使用默认浏览器打开。
统计页面支持单日查询和起止日期查询；每日状态时长以水平矩形卡片展示，每张卡片包含左侧图例、具体时长和右侧饼图，可通过鼠标滚轮左右浏览。
统计页面还支持单周查询和起止周查询：单周查询显示周分数与周目标完成情况，起止周查询显示每周分数折线图；周查询模式下可导出周目标完成情况 Excel 表。
点击每日饼图可打开当天流水账：按时间顺序显示起止时间、彩色长条和项目标题，拖动长条两端可调整相邻状态的时长；调整会同步任务实际时长、目标累计工时与相关日志，并支持撤销最近一次调整。
主窗口提供“健康管理”入口：可维护加分项和减分项（切换按钮选择类型），单位与单位量分开填写（如单位“公里”、单位量 5），记录得分为“数量 ÷ 单位量 × 每单位分值”；可查看每日健康统计、每周分数并导出健康报告 Excel。
主窗口顶部右侧以图标徽标显示当前数据源：远程服务器或本地数据库。

休息状态分为生理起居和消费者。生理起居以单选按钮提供吃喝、拉撒、睡、运动健康、家务子项；
消费者以单选按钮提供看书、电视电影、流媒体视频，下方输入框非空时优先使用输入内容，并在切换成功后自动保存新子项。
主界面中的执行、生理起居和消费者按钮会打开对应对话框，对话框提供“确定”和“返回”。

## Linux 服务器与手机访问

Linux 服务端已拆分到仓库根目录的 `Linux/`，部署说明（数据迁移、systemd、防火墙、备份）见 [`../Linux/README.md`](../Linux/README.md)。

- 把 `Linux` 目录复制到 Linux 主机，运行 `python3 serve.py`（可用 `DIARY_DB_PATH`、`DIARY_HOST`、`DIARY_PORT` 配置）。
- 手机浏览器打开 `http://<Linux 局域网 IP>:8080/`；统计页面是 `/stats`。
- 桌面端远程模式：复制 `client.json.example` 为 `client.json`，把 `server_url` 改成服务器地址；也可以设置环境变量 `DIARY_SERVER_URL`。未配置时桌面端仍使用本地数据库。
- 远程模式不提供登录密码和 HTTPS，请只在可信局域网内使用。

## 测试

`test_service` 仅使用 Python 标准库；`test_server`、`test_window` 需要 PySide6，可在无显示环境下用 `QT_QPA_PLATFORM=offscreen` 运行。`test_server` 是服务端与桌面端的集成测试，需要仓库中的 `Linux/` 目录。运行全部测试：

```powershell
$env:QT_QPA_PLATFORM='offscreen'
python -m unittest discover -s tests -v
```

## 项目结构

```text
APP/                        Windows 桌面端
  diary/
    assets/
      logo.svg
    database.py
    remote.py
    service.py
    web.py
    window.py
  tests/
    test_server.py
    test_service.py
    test_window.py
  client.json.example
  main.py
  main.pyw
  requirements.txt

Linux/                      Linux 服务端（可单独复制部署）
  diary/
    __init__.py
    database.py
    server.py
    service.py
    web.py
  serve.py
  sync_shared.py
  README.md
```
