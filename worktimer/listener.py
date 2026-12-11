"""键鼠事件监听器（pynput 只在此模块 import）"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Optional

from . import actions
from .config import Config
from .logging_util import today_has_record


class ActivityListener:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._kb = None
        self._ms = None
        self._running = False
        self._last_check = 0.0
        self._pre_start: Optional[datetime] = None
        self._win_start: Optional[datetime] = None
        self._win_end: Optional[datetime] = None

    @property
    def running(self) -> bool:
        return self._running

    @property
    def win_end(self) -> Optional[datetime]:
        return self._win_end

    def _throttled(self) -> bool:
        now = time.monotonic()
        if now - self._last_check < self.cfg.listener_throttle_seconds:
            return True
        self._last_check = now
        return False

    def _on_activity(self, *args) -> None:
        if not self._running:
            return
        if self._pre_start is None or self._win_start is None or self._win_end is None:
            return

        now = datetime.now()
        if not (self._pre_start <= now <= self._win_end):
            return
        if self._throttled():
            return
        if today_has_record(self.cfg.log_file, "上班"):
            self.stop()
            return

        try:
            if now < self._win_start:
                # 预启动期：记录时间固定为窗口开始整点（F-04）
                record_time = self._win_start
                note = f"预启动期 {now.strftime('%H:%M:%S')} 操作, 记为整点"
            else:
                # 窗口期：记录真实操作时刻（F-05）
                record_time = now
                minutes_in = int((now - self._win_start).total_seconds() // 60)
                note = f"窗口内第 {minutes_in} 分钟"

            body = actions.perform_checkin(self.cfg, record_time, note)
            print(f"✅ 记录上班 {record_time.strftime('%H:%M:%S')} "
                  f"(实际 {now.strftime('%H:%M:%S')}) | {body}")
        finally:
            # 记录成功后立即停止监听（F-06），异常也停避免死循环
            self.stop()

    def start(
        self,
        pre_start: datetime,
        win_start: datetime,
        win_end: datetime,
    ) -> None:
        if self._running:
            return
        try:
            from pynput import keyboard, mouse
        except ImportError:
            print("❌ 未安装 pynput，请先执行: pip install pynput")
            return

        self._pre_start = pre_start
        self._win_start = win_start
        self._win_end = win_end
        self._running = True
        self._last_check = 0.0

        self._kb = keyboard.Listener(on_press=self._on_activity)
        if self.cfg.listen_mouse_move:
            self._ms = mouse.Listener(
                on_click=self._on_activity,
                on_scroll=self._on_activity,
                on_move=self._on_activity,
            )
        else:
            self._ms = mouse.Listener(
                on_click=self._on_activity,
                on_scroll=self._on_activity,
            )
        self._kb.start()
        self._ms.start()
        print(f"👂 启动监听 {pre_start.strftime('%H:%M:%S')} (预启动) ~ "
              f"{win_end.strftime('%H:%M:%S')} (窗口结束)")

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        for l in (self._kb, self._ms):
            if l is not None:
                try:
                    l.stop()
                except Exception:
                    pass
        self._kb = None
        self._ms = None
        print("🔇 已停止监听")