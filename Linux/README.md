# 个人管理系统 · Linux 服务端

本目录是可直接部署到 Linux 主机的服务端，包含数据库、HTTP API 和手机状态切换页面。桌面端（`APP/`）通过 HTTP 访问这里的数据；手机浏览器直接打开服务地址即可操作。

服务端只使用 Python 标准库，不需要安装任何第三方依赖。

## 目录结构

```text
Linux/
  serve.py            # 启动入口
  sync_shared.py      # 开发机用：从 APP/diary 同步共享模块（部署时不需要）
  README.md
  diary/
    __init__.py
    server.py         # HTTP 服务、API、手机页面
    database.py       # SQLite 数据访问与迁移（与 APP 共享）
    service.py        # 业务逻辑（与 APP 共享）
    web.py            # 统计页 HTML（与 APP 共享）
```

`server.py` 只存在于本目录；`database.py`、`service.py`、`web.py`、`__init__.py` 与 `APP/diary` 中的同名文件保持一致。在开发机上修改共享模块后，运行一次：

```bash
python Linux/sync_shared.py
```

服务端和桌面端的集成测试位于 `APP/tests/test_server.py`，在仓库开发环境中运行；部署到 Linux 时不需要测试文件。

## 环境要求

- Linux（x86_64/ARM64 均可），Python 3.10 或更高版本。
- 局域网内可访问的固定 IP 或 DHCP 保留地址。
- 无需 pip 安装依赖。

## 快速部署

1. 把整个 `Linux` 目录复制到目标主机，例如 `/opt/personal-diary/Linux`。
2. 准备数据库目录：

```bash
sudo mkdir -p /opt/personal-diary /var/lib/personal-diary
sudo cp -r Linux /opt/personal-diary/
```

3. 启动服务（前台试运行）：

```bash
cd /opt/personal-diary/Linux
TZ=Asia/Shanghai \
DIARY_DB_PATH=/var/lib/personal-diary/diary.sqlite3 \
DIARY_HOST=0.0.0.0 \
DIARY_PORT=8080 \
python3 serve.py
```

4. 手机浏览器打开 `http://<Linux 局域网 IP>:8080/`；统计页面是 `http://<Linux 局域网 IP>:8080/stats`。

## 配置项

| 环境变量 | 说明 | 默认值 |
|---|---|---|
| `DIARY_DB_PATH` | SQLite 数据库文件路径 | `Linux/diary.sqlite3` |
| `DIARY_HOST` | 监听地址；`0.0.0.0` 表示允许局域网访问 | `0.0.0.0` |
| `DIARY_PORT` | 监听端口 | `8080` |
| `DIARY_TZ` | 未设置 `TZ` 时使用的服务端默认时区 | `Asia/Shanghai` |

服务启动时如果既没有设置 `TZ` 也没有设置 `DIARY_TZ`，会默认使用 `Asia/Shanghai`，避免服务器使用 UTC 时日志时间与手机时区不一致。统计页面的自然日边界按访问设备（浏览器）的时区计算，不受服务器时区影响。

数据库首次启动时自动创建表并执行版本迁移；启动后启用 WAL 模式，适合桌面端和手机端同时读写。

## 数据迁移

1. 关闭 Windows 桌面程序，确认没有进程占用数据库。
2. 把 `APP/diary.sqlite3` 复制到 Linux，例如：

```bash
scp APP/diary.sqlite3 user@linux:/var/lib/personal-diary/diary.sqlite3
```

3. 用上面的 `DIARY_DB_PATH` 启动服务；旧数据库会被自动迁移到当前结构（版本 9），原有任务、日志和目标保留。
4. 保留一份旧数据库副本，确认无误后再删除。

## systemd 常驻

**1. 确认解释器路径**

```
which python3
```

下面按 `/usr/bin/python3` 写；如果项目使用了虚拟环境，就把 `ExecStart` 改为 `/home/kickpi/Software/PersonalDiarySystemLinux/venv/bin/python`。

**2. 创建服务文件**

```bash
sudo tee /etc/systemd/system/personal-diary.service > /dev/null <<'EOF'
[Unit]
Description=Personal Diary System
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=kickpi
Group=kickpi
WorkingDirectory=/home/kickpi/Software/PersonalDiarySystemLinux
Environment=DIARY_DB_PATH=/home/kickpi/Software/PersonalDiarySystemLinux/diary.sqlite3
Environment=DIARY_HOST=0.0.0.0
Environment=DIARY_PORT=8080
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 serve.py
Restart=always
RestartSec=3
TimeoutStopSec=15

[Install]
WantedBy=multi-user.target
EOF
```

以下两点需要注意：

- 原命令用 `serve.py` 这种相对路径，因此必须设置 `WorkingDirectory`；否则启动时找的是 `/`，会报 “文件不存在”。
- `User=kickpi` 要加上。默认会以 root 运行，而 `diary.sqlite3` 属于 kickpi，root 运行会把数据库文件权限改成 root，之后再手动跑就写不进去。

**3. 启用并启动**

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now personal-diary.service
```

**4. 验证**

```bash
systemctl status personal-diary.service --no-pager
journalctl -u personal-diary.service -n 50 --no-pager
curl -I http://127.0.0.1:8080
```

在 `status` 里看到 `active (running)`，并且 curl 有响应，就说明配置好了。其余访问机器可以通过 `http://<板子IP>:8080` 访问。

**日常运维**

```bash
sudo systemctl restart personal-diary.service   # 改代码后重启
sudo systemctl stop personal-diary.service
sudo systemctl disable personal-diary.service   # 取消开机自启
journalctl -u personal-diary.service -f         # 实时看日志
```

几个容易出错的地方：

- **环境变量不要写进 wrapper shell 脚本**：`Environment=` 已足够。若把变量都写进一个 `.sh`，再用 `sh -c` 启动，`Restart=always` 重启的是 shell；而 Python 进程变成 “孤儿子进程”，会出现多占端口、`kill` 不掉的问题。
- **数据库路径建议用绝对路径**：现在两个路径都指向同一目录，但如果改成相对路径（比如 `DIARY_DB_PATH=diary.sqlite3`），就要保证 `WorkingDirectory` 设置正确，否则每次开机都会新建一个空库。
- **端口冲突**：如果开机后 `status` 显示 failed，并且日志里有 `Address already in use`，多半有另一个进程（比如之前手动 `nohup` 启动的进程）占用着 8080，先用 `sudo lsof -i:8080` 清掉。
- **确认是 systemd 系统**：执行 `ps -p 1 -o comm=`，输出 `systemd` 即可用上面的方案；如果输出 `init`，说明是旧版 sysvinit，需要改用 `/etc/rc.local` 里写那行命令（后面加 `&`），或 `crontab -e` 加 `@reboot`。

另外提醒一句：`serve.py` 如果是 Flask 自带的开发服务器，直接绑 `0.0.0.0` 暴露到局域网问题不大，但不要映射到公网；需要外网访问的话，建议前面套 nginx 或换 gunicorn。

## 防火墙

只允许局域网访问 8080 端口，不要映射到公网。例如：

```bash
# ufw
sudo ufw allow from 192.168.0.0/16 to any port 8080 proto tcp

# firewalld
sudo firewall-cmd --permanent --add-port=8080/tcp
sudo firewall-cmd --reload
```

## 桌面端连接

在 Windows 桌面端 `APP` 目录下新建 `client.json`（可从 `client.json.example` 复制）：

```json
{
  "server_url": "http://192.168.1.10:8080"
}
```

也可以设置环境变量 `DIARY_SERVER_URL`。桌面端启动后不再使用本地数据库，状态、日志、目标、设置和统计都读写本服务；未配置时仍保持本地单机模式。

## 手机端功能

当前版本支持：

- 查看当前状态、正计时、执行倒计时和当前任务信息。
- 调度 → 执行 / 生理起居 / 消费者。
- 执行 / 生理起居 / 消费者 → 开始调度。
- 执行表单：任务名、具体描述、相关计划、预计时间。
- 生理起居子项选择；消费者子项选择或自定义输入。
- 执行中的完成情况自动保存、任务已完成勾选自动保存。
- 页面下方展示本周进行中的周目标：题目、累计工时、获得分数，以及本周分数合计。
- 页面底部“查看统计”按钮可打开 `/stats` 统计页。
- 统计页支持单周查询、起止周查询与每周分数折线图，周查询模式下可导出周目标完成情况 Excel 表。
- 统计页点击每日饼图可打开当天流水账，拖动色条两端即可调整相邻状态的时长；调整保存后同步任务、目标与日志，手机浏览器同样可用。
- 手机页提供健康记录录入区：选择健康项目、填写数量和备注即可提交，并显示当天健康分（正负号）和记录列表。
- 统计页单日查询显示健康统计，单周/起止周查询显示每周健康分折线图，并可导出健康报告 Excel 表。

目标管理、日志列表的移动端页面可以后续增加；统计页面已经可以通过“查看统计”在手机浏览器打开。

## 备份

SQLite 使用 WAL 模式，建议用 SQLite 自带的备份命令，避免直接复制正在写入的文件：

```bash
sqlite3 /var/lib/personal-diary/diary.sqlite3 \
  ".backup '/var/backups/diary-$(date +%F).sqlite3'"
```

可以放进 cron 或 systemd timer，建议保留 7～30 天。

## 更新

1. 停止服务：`sudo systemctl stop personal-diary`。
2. 用新的 `Linux` 目录替换旧目录（数据库在 `DIARY_DB_PATH`，不要覆盖）。
3. 启动服务：`sudo systemctl start personal-diary`。

如果本次更新修改了数据库结构，服务启动时会自动执行迁移。

## 限制与注意

- 按需求不提供登录密码和 HTTPS，**只能部署在可信局域网**，并配合防火墙限制来源。
- 服务器不可达时，桌面端和手机端都不能写入数据；本方案不做离线同步。
- 服务端是单进程多线程，SQLite 写操作串行化；个人单用户场景足够，不建议多人同时高频写入。
- 不要把数据库放到 SMB/NFS 网络盘上让其他机器直接打开。
