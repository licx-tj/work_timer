#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打包脚本：用 PyInstaller 生成 onedir 版本的可执行程序。

用法：
    python build_exe.py

产物：
    dist/WorkTimer/WorkTimer.exe
    dist/WorkTimer/img/托盘图标.ico
    dist/WorkTimer/_internal/...（依赖）

说明：
    - 使用 --windowed（GUI 子系统），双击启动不会弹出黑色控制台窗口；
      程序输出会写入 %APPDATA%/WorkTimer/app.log。
    - config.json 不再随包分发，程序首次运行时自动在
      %APPDATA%/WorkTimer/ 下生成，无需手动复制。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist" / "WorkTimer"
ICON = ROOT / "img" / "托盘图标.ico"

HIDDEN_IMPORTS = [
    "pynput",
    "pynput.keyboard",
    "pynput.mouse",
    "pystray",
    "pystray._win32",
    "worktimer.makeup",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
]


def main() -> int:
    if not ICON.is_file():
        print(f"❌ 缺少图标文件: {ICON}")
        return 1

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--name", "WorkTimer",
        # GUI 子系统：启动时不再创建/附着控制台窗口（消除黑框）
        "--windowed",
        "--icon", str(ICON),
        # 图标资源放到 exe 同目录的 img/ 下，供 tray.py 加载
        "--add-data", f"{ROOT / 'img'}{os.pathsep}img",
    ]
    for module in HIDDEN_IMPORTS:
        cmd.extend(["--hidden-import", module])
    cmd.append(str(ROOT / "work_timer.py"))

    print("打包命令:")
    print(" ".join(cmd))
    result = subprocess.run(cmd, cwd=str(ROOT), check=False)
    if result.returncode != 0:
        print(f"❌ 打包失败，退出码 {result.returncode}")
        return result.returncode

    exe = DIST / "WorkTimer.exe"
    if not exe.is_file():
        print(f"❌ 未找到产物: {exe}")
        return 1

    print(f"\n✅ 打包完成: {exe}")
    print(f"   产物目录: {DIST}")
    print("   配置文件将在首次运行时生成于 %APPDATA%/WorkTimer/config.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
