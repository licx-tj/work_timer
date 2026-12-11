"""日志读写：追加、当天关键字查询、解析打卡时间"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Optional


def write_log(log_path: Path, text: str) -> None:
    """追加写一行日志；IO 失败时降级打印到控制台（N-06）。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{now}] {text}\n"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError as e:
        print(f"[日志写入失败] {line.strip()} (原因: {e})")


def today_has_record(log_path: Path, keyword: str) -> bool:
    """
    当天日志中是否存在以 `] {keyword} ` 开头的记录。
    使用 `] 关键字 ` 作为匹配标记，避免 `上班` 误匹配 `未检测到上班`。
    """
    if not log_path.exists():
        return False
    today = datetime.now().strftime("%Y-%m-%d")
    prefix = f"[{today}"
    marker = f"] {keyword} "
    try:
        with open(log_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith(prefix) and marker in line:
                    return True
    except OSError:
        return False
    return False


def get_today_checkin_time(log_path: Path, now: datetime) -> Optional[datetime]:
    """从今天的日志解析生效的上班时间（F-43）。

    取当天日志中最后一条「上班」或「补卡修正」记录（最后操作优先）。
    日志保持只追加、不改写，便于审计；手动补卡修正后，
    下班时间计算会立即以修正后的时间为准。
    """
    if not log_path.exists():
        return None
    prefix = f"[{now.strftime('%Y-%m-%d')}"
    checkin_re = re.compile(r"\] 上班 (\d{2}:\d{2}:\d{2})")
    fix_re = re.compile(r"\] 补卡修正 (\d{2}:\d{2}:\d{2})")
    chosen: Optional[str] = None

    try:
        with open(log_path, "r", encoding="utf-8") as f:
            for line in f:
                if not line.startswith(prefix):
                    continue
                match = fix_re.search(line) or checkin_re.search(line)
                if match:
                    chosen = match.group(1)
    except OSError:
        return None

    if not chosen:
        return None
    h, m, s = map(int, chosen.split(":"))
    return now.replace(hour=h, minute=m, second=s, microsecond=0)