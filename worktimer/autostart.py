"""开机自启管理：Windows 注册表 Run 键（仅 Windows，其他平台优雅降级）"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

APP_NAME = "WorkTimer"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _launch_command() -> Optional[str]:
    """返回写入注册表的启动命令；源码模式用 pythonw，冻结模式用 exe 自身。"""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        return f'"{exe}"'

    script = Path(__file__).resolve().parent.parent / "work_timer.py"
    if not script.exists():
        return None
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{interpreter}" "{script}"'


def is_auto_start() -> bool:
    """查询当前是否已配置开机自启。"""
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(value)
    except (OSError, ImportError):
        return False


def set_auto_start(enabled: bool) -> tuple[bool, str]:
    """启用 / 关闭开机自启。返回 (是否成功, 说明)。"""
    if os.name != "nt":
        return False, "开机自启仅支持 Windows"

    try:
        import winreg
    except ImportError:
        return False, "缺少 winreg 模块"

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                command = _launch_command()
                if not command:
                    return False, "无法确定启动命令"
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
                return True, "已启用开机自启"
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
            return True, "已关闭开机自启"
    except OSError as e:
        return False, f"设置开机自启失败: {e}"
