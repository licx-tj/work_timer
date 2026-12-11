"""系统相关：空闲时长、单实例锁"""
from __future__ import annotations

import ctypes
import os
import socket
from ctypes import wintypes
from typing import Optional


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def get_idle_seconds() -> float:
    """距上次键鼠输入的秒数。非 Windows 环境返回 0.0（视为活跃）。"""
    if os.name != "nt":
        return 0.0
    try:
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        tick = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        millis = (tick - lii.dwTime) & 0xFFFFFFFF
        return millis / 1000.0
    except Exception:
        return 0.0


def acquire_single_instance_lock(port: int) -> Optional[socket.socket]:
    """绑定本地端口实现单实例锁。成功返回 socket，失败返回 None。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        s.listen(1)
        return s
    except OSError:
        try:
            s.close()
        except Exception:
            pass
        return None