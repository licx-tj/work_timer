"""业务动作：写日志 + CLI 校验。不依赖 tkinter / pynput。"""
from __future__ import annotations

import random
from datetime import datetime
from typing import Callable, Optional

from .config import Config
from .logging_util import today_has_record, write_log
from .timeutil import is_workday, today_at

PopupFn = Callable[[str, int], None]


def perform_checkin(cfg: Config, record_time: datetime, note: str) -> str:
    body = f"上班 {record_time.strftime('%H:%M:%S')} ({note})"
    write_log(cfg.log_file, body)
    return body


def perform_checkout_log(cfg: Config, now: datetime) -> str:
    body = f"下班 {now.strftime('%H:%M:%S')} (计划 {cfg.off_work_time})"
    write_log(cfg.log_file, body)
    return body


def perform_popup(cfg: Config, now: datetime, message: str) -> str:
    body = f"弹窗 {now.strftime('%H:%M:%S')} 提示: {message}"
    write_log(cfg.log_file, body)
    return body


def perform_missed(cfg: Config) -> str:
    body = (
        f"未检测到上班 (窗口 {cfg.work_window.start}~{cfg.work_window.end} 内无键鼠操作)"
    )
    write_log(cfg.log_file, body)
    return body


def do_checkin_cli(
    cfg: Config, force: bool = False, now: Optional[datetime] = None
) -> tuple[bool, str]:
    now = now or datetime.now()
    win_start = today_at(now, cfg.work_window.start, second=0)
    win_end = today_at(now, cfg.work_window.end, second=59)

    if not force and not is_workday(cfg, now):
        return False, "今天不是工作日（可加 --force）"
    if not force and not (win_start <= now <= win_end):
        return False, f"当前 {now.strftime('%H:%M')} 不在上班窗口内（可加 --force）"
    # F-23：--force 需同时忽略重复记录限制（此前漏了 force 条件）
    if not force and today_has_record(cfg.log_file, "上班"):
        return False, "今天已记录过上班时间"

    if force:
        note = "手动强制"
    else:
        minutes_in = int((now - win_start).total_seconds() // 60)
        note = f"窗口内第 {minutes_in} 分钟, 手动"
    body = perform_checkin(cfg, now, note)
    return True, f"已记录上班: {body}"


def do_checkout_cli(
    cfg: Config,
    force: bool = False,
    now: Optional[datetime] = None,
    popup_fn: Optional[PopupFn] = None,
) -> tuple[bool, str]:
    now = now or datetime.now()
    off_time = today_at(now, cfg.off_work_time, second=0)

    if not force and now < off_time:
        return False, f"还没到下班时间 {cfg.off_work_time}"
    if not force and today_has_record(cfg.log_file, "弹窗"):
        return False, "今天已弹过下班提示"

    message = random.choice(cfg.messages)
    body = perform_popup(cfg, now, message)
    if popup_fn is not None:
        popup_fn(message, cfg.popup_duration_seconds)
    return True, f"弹出下班提示: {body}"