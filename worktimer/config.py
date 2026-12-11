"""配置加载：JSON → Config dataclass"""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


APP_DIR_NAME = "WorkTimer"
CONFIG_FILENAME = "config.json"

# 内置默认配置：打包后无项目根目录 config.json 时首次运行写入。
# 内容与当前项目根目录 config.json 保持一致，保证打包前后行为一致。
BUILTIN_DEFAULT_CONFIG = {
    "work_window": {"start": "09:00", "end": "10:00"},
    "off_work_time": "18:00",
    "checkout_grace_minutes": 120,
    "popup_duration_seconds": 2,
    "messages": ["下班了！！！"],
    "log_file": "worklog.log",
    "check_interval_seconds": 5,
    "workdays": [1, 2, 3, 4, 5],
    "holidays": [],
    "extra_workdays": [],
    "listener_pre_start_minutes": 5,
    "listener_throttle_seconds": 0.5,
    "listen_mouse_move": True,
    "popup_idle_max_seconds": 600,
    "auto_start": True,
}


def get_config_dir() -> Path:
    """返回用户配置目录。

    Windows: %APPDATA%/WorkTimer
    其他平台: ~/.config/WorkTimer
    """
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / APP_DIR_NAME
    return Path.home() / ".config" / APP_DIR_NAME


def default_config_path() -> Path:
    """返回默认配置文件路径。"""
    return get_config_dir() / CONFIG_FILENAME


def ensure_config_file(
    path: Optional[Path] = None,
    legacy_path: Optional[Path] = None,
) -> Path:
    """确保配置文件存在，不存在时创建。

    - path: 目标路径，默认 %APPDATA%/WorkTimer/config.json
    - legacy_path: 旧的项目根目录 config.json。首次运行时若存在，
      复制过去完成迁移，避免用户已有设置丢失。
    """
    target = path or default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        return target
    if legacy_path and legacy_path.is_file():
        shutil.copyfile(legacy_path, target)
    else:
        target.write_text(
            json.dumps(BUILTIN_DEFAULT_CONFIG, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    return target


DEFAULT_MESSAGES = [
    "下班啦！收拾收拾回家吧～",
    "今天也辛苦啦，18 点咯，撤！",
    "叮！下班时间到，早点回家吃饭！",
    "工作再忙也要按时下班，走起～",
]


@dataclass
class WorkWindow:
    start: str
    end: str


@dataclass
class Config:
    work_window: WorkWindow
    off_work_time: str
    messages: list[str]
    log_file: Path
    checkout_grace_minutes: int = 120
    popup_duration_seconds: int = 2
    check_interval_seconds: int = 5
    workdays: list[int] = field(default_factory=lambda: [1, 2, 3, 4, 5])
    holidays: list[str] = field(default_factory=list)
    extra_workdays: list[str] = field(default_factory=list)
    listener_pre_start_minutes: int = 5
    listener_throttle_seconds: float = 0.5
    listen_mouse_move: bool = True
    popup_idle_max_seconds: int = 600
    auto_start: bool = False


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def load_config(path: Path) -> Config:
    if not path.exists():
        raise FileNotFoundError(f"配置文件不存在: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"配置文件 JSON 解析失败: {e}") from e

    ww_raw = raw.get("work_window") or {}
    work_window = WorkWindow(
        start=str(ww_raw.get("start", "09:00")),
        end=str(ww_raw.get("end", "09:30")),
    )

    log_file_raw = raw.get("log_file", "worklog.log")
    log_file = Path(log_file_raw)
    if not log_file.is_absolute():
        log_file = path.parent / log_file

    messages_raw = raw.get("messages")
    if not isinstance(messages_raw, list) or not messages_raw:
        messages = list(DEFAULT_MESSAGES)
    else:
        messages = [str(m) for m in messages_raw]

    return Config(
        work_window=work_window,
        off_work_time=str(raw.get("off_work_time", "18:00")),
        messages=messages,
        log_file=log_file,
        checkout_grace_minutes=_as_int(raw.get("checkout_grace_minutes"), 120),
        popup_duration_seconds=_as_int(raw.get("popup_duration_seconds"), 2),
        check_interval_seconds=_as_int(raw.get("check_interval_seconds"), 5),
        workdays=list(raw.get("workdays") or [1, 2, 3, 4, 5]),
        holidays=list(raw.get("holidays") or []),
        extra_workdays=list(raw.get("extra_workdays") or []),
        listener_pre_start_minutes=_as_int(raw.get("listener_pre_start_minutes"), 5),
        listener_throttle_seconds=_as_float(raw.get("listener_throttle_seconds"), 0.5),
        listen_mouse_move=bool(raw.get("listen_mouse_move", True)),
        popup_idle_max_seconds=_as_int(raw.get("popup_idle_max_seconds"), 600),
        auto_start=bool(raw.get("auto_start", False)),
    )