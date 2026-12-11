"""手动补卡：指定时间补记 / 修正当天的上班记录。

对齐需求文档：
  F-44 / F-45  托盘与设置窗口的补卡入口
  F-46 / F-47  补卡写标准日志；当天已有记录时追加「补卡修正」，
               生效上班时间取当天最后一条记录
  F-48         CLI `--checkin --at HH:MM`
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from .config import Config
from .logging_util import get_today_checkin_time, write_log
from .timeutil import compute_actual_off_time


def parse_hhmm(text: str) -> tuple[int, int]:
    """解析 HH:MM（也接受 HH:MM:SS），非法则抛 ValueError。"""
    parts = text.strip().split(":")
    if len(parts) not in (2, 3):
        raise ValueError("时间格式应为 HH:mm")
    try:
        h, m = int(parts[0]), int(parts[1])
        s = int(parts[2]) if len(parts) == 3 else 0
    except ValueError as e:
        raise ValueError("时间格式应为 HH:mm") from e
    if not (0 <= h <= 23 and 0 <= m <= 59 and 0 <= s <= 59):
        raise ValueError("时间超出范围（00:00 ~ 23:59）")
    return h, m


def make_up_checkin(
    cfg: Config, at_text: str, now: Optional[datetime] = None
) -> tuple[bool, str]:
    """补记今天的上班时间；已有记录则追加「补卡修正」覆盖生效值。

    补卡写入标准日志格式，使 get_today_checkin_time() 能识别，
    从而让 compute_actual_off_time() 按超出上班窗口的分钟数重算下班时间。
    """
    now = now or datetime.now()
    try:
        h, m = parse_hhmm(at_text)
    except ValueError as e:
        return False, str(e)

    at = now.replace(hour=h, minute=m, second=0, microsecond=0)
    previous = get_today_checkin_time(cfg.log_file, now)
    new_s = at.strftime("%H:%M:%S")

    if previous:
        old_s = previous.strftime("%H:%M:%S")
        body = f"补卡修正 {new_s} (手动补卡, 原记录 {old_s})"
        action = "已修正"
    else:
        body = f"上班 {new_s} (手动补卡)"
        action = "已补卡"

    write_log(cfg.log_file, body)
    off_time = compute_actual_off_time(cfg, now).strftime("%H:%M")
    return True, f"{action}上班 {at.strftime('%H:%M')}｜预计下班 {off_time}"
