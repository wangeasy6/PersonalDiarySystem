"""把 APP/diary 中与服务端共享的模块同步到 Linux/diary。

在开发机上修改 APP/diary/database.py、service.py、web.py 或 __init__.py 后运行一次：

    python Linux/sync_shared.py

部署到 Linux 时不需要该脚本；Linux 目录中的共享模块是独立副本。
"""
from __future__ import annotations

import shutil
from pathlib import Path

LINUX_DIR = Path(__file__).resolve().parent
SOURCE_DIR = LINUX_DIR.parent / "APP" / "diary"
TARGET_DIR = LINUX_DIR / "diary"
SHARED_FILES = ("__init__.py", "database.py", "service.py", "web.py")


def main() -> int:
    if not SOURCE_DIR.is_dir():
        print(f"未找到源目录：{SOURCE_DIR}")
        return 1
    for name in SHARED_FILES:
        source = SOURCE_DIR / name
        if not source.exists():
            print(f"跳过不存在的文件：{source}")
            continue
        shutil.copyfile(source, TARGET_DIR / name)
        print(f"已同步：{name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
