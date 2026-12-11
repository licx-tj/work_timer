"""时间工具：窗口计算、工作日判断、对点唤醒计算、弹性下班计算"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable, Optional

from .config import Config
from .logging_util import get_today_checkin_time


def parse_hm(text: str) -> tuple[int, int]:
    h, m = text.split(":")
    return int(h), int(m)


def today_at(now: datetime, hm: str, second: int = 0) -> datetime:
    h, m = parse_hm(hm)
    return now.replace(hour=h, minute=m, second=second, microsecond=0)


def is_workday(cfg: Config, now: datetime) -> bool:
    date_str = now.strftime("%Y-%m-%d")
    if date_str in cfg.extra_workdays:
        return True
    if date_str in cfg.holidays:
        return False
    return now.isoweekday() in cfg.workdays


def compute_window(cfg: Config, now: datetime) -> tuple[datetime, datetime, datetime]:
    """返回 (pre_start, win_start, win_end)"""
    win_start = today_at(now, cfg.work_window.start, second=0)
    win_end = today_at(now, cfg.work_window.end, second=59)
    pre_start = win_start - timedelta(minutes=cfg.listener_pre_start_minutes)
    return pre_start, win_start, win_end


def compute_actual_off_time(cfg: Config, now: datetime) -> datetime:
    """窗口内打卡正常下班；超出窗口结束时间打卡时，按超出分钟数顺延下班。"""
    base_off_time = today_at(now, cfg.off_work_time, second=0)

    checkin_time = get_today_checkin_time(cfg.log_file, now)
    if not checkin_time:
        return base_off_time

    # 以窗口结束时刻（如 09:30:00）为基准；窗口内打卡（含 09:30:59）均为 0 分钟
    win_end = today_at(now, cfg.work_window.end, second=0)
    overrun_minutes = int((checkin_time - win_end).total_seconds() // 60)
    if overrun_minutes <= 0:
        return base_off_time
    return base_off_time + timedelta(minutes=overrun_minutes)


def seconds_to_next_checkpoint(
    now: datetime, checkpoints: Iterable[datetime]
) -> Optional[float]:
    """返回距下一个未来时间点的最小秒数；没有则返回 None"""
    deltas = [(cp - now).total_seconds() for cp in checkpoints if cp > now]
    return min(deltas) if deltas else None