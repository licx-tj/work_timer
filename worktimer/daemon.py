"""守护进程主循环：编排 listener / 弹窗 / 日志 / 调度 / 托盘"""
from __future__ import annotations

import random
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

from . import actions, autostart
from .config import Config, load_config
from .listener import ActivityListener
from .logging_util import (
    get_today_checkin_time,
    today_has_record,
    write_log,
)
from .timeutil import (
    compute_actual_off_time,  # 引入动态计算下班时间的函数
    compute_window,
    is_workday,
    seconds_to_next_checkpoint,
)

PopupFn = Callable[[str, int], None]
IdleFn = Callable[[], float]


def _handle_checkout_log(cfg: Config, now: datetime) -> None:
    """到点即写下班日志（与弹窗解耦，F-11）"""
    # 使用动态计算的下班时间
    actual_off_time = compute_actual_off_time(cfg, now)
    if now >= actual_off_time and not today_has_record(cfg.log_file, "下班"):
        body = actions.perform_checkout_log(cfg, now)
        print(f"📝 已记录下班: {body}")


def _handle_popup(cfg: Config, now: datetime, popup_fn: PopupFn, idle_fn: IdleFn) -> None:
    """下班宽限窗口内、人在电脑前才弹窗（F-12/13/14/15/17/18）"""
    # 使用动态计算的下班时间
    actual_off_time = compute_actual_off_time(cfg, now)

    in_grace = timedelta(0) <= (now - actual_off_time) <= timedelta(
        minutes=cfg.checkout_grace_minutes
    )
    if not in_grace:
        return
    if today_has_record(cfg.log_file, "弹窗"):
        return
    if idle_fn() > cfg.popup_idle_max_seconds:
        return

    message = random.choice(cfg.messages)
    body = actions.perform_popup(cfg, now, message)
    print(f"🌙 弹出下班提示: {body}")
    popup_fn(message, cfg.popup_duration_seconds)


def _build_tooltip(cfg: Config, now: datetime) -> str:
    """生成托盘悬浮摘要：上班 HH:MM／下班 HH:MM"""
    checkin = get_today_checkin_time(cfg.log_file, now)
    checkin_s = checkin.strftime("%H:%M") if checkin else "--:--"
    off_s = compute_actual_off_time(cfg, now).strftime("%H:%M")
    return f"上班 {checkin_s}／下班 {off_s}"


def _sleep_to_next(
    now: datetime,
    cfg: Config,
    checkpoints: list[datetime],
    stop_event: Optional[threading.Event],
) -> bool:
    """
    对点唤醒：临近关键时间点时用精确剩余秒数 sleep（F-33）。
    返回 True 表示收到停止信号，应退出主循环。
    """
    interval = cfg.check_interval_seconds

    def pause(seconds: float) -> bool:
        if stop_event is None:
            time.sleep(seconds)
            return False
        return stop_event.wait(seconds)

    to_next = seconds_to_next_checkpoint(now, checkpoints)
    if to_next is not None:
        return pause(min(interval, max(0.2, to_next)))

    if not checkpoints:
        # 今天的检查都已完成，睡到明天 pre_start，避免夜间空转
        tomorrow = now + timedelta(days=1)
        tomorrow_pre = compute_window(cfg, tomorrow)[0]
        delta = (tomorrow_pre - now).total_seconds()
        return pause(max(interval, min(3600, delta)))

    return pause(interval)


def run_daemon(
    cfg: Config,
    listener: ActivityListener,
    popup_fn: PopupFn,
    idle_fn: IdleFn,
    config_path: Optional[Path] = None,
    stop_event: Optional[threading.Event] = None,
    on_tick: Optional[Callable[[str], None]] = None,
) -> None:
    print("🚀 守护进程启动")
    print(f"   上班窗口: {cfg.work_window.start} ~ {cfg.work_window.end}"
          f" (预启动 {cfg.listener_pre_start_minutes} 分钟)")
    print(f"   基准下班: {cfg.off_work_time} (窗口外打卡顺延)")
    print(f"   弹窗: {cfg.popup_duration_seconds} 秒 | 检查间隔: {cfg.check_interval_seconds} 秒")
    print("   Ctrl+C 退出")

    last_mtime = config_path.stat().st_mtime if config_path and config_path.exists() else 0.0

    try:
        while stop_event is None or not stop_event.is_set():
            try:
                now = datetime.now()

                # ⓪ 热重载配置：检测 config.json 变更（配置窗口保存 / 外部修改）
                if config_path and config_path.exists():
                    mtime = config_path.stat().st_mtime
                    if mtime != last_mtime:
                        last_mtime = mtime
                        try:
                            cfg = load_config(config_path)
                            listener.cfg = cfg
                            if autostart.is_auto_start() != cfg.auto_start:
                                autostart.set_auto_start(cfg.auto_start)
                            print("⚙️ 配置已热更新")
                        except Exception as e:
                            last_mtime = 0.0
                            write_log(cfg.log_file, f"配置热更新失败: {type(e).__name__}: {e}")
                            print(f"⚠️ 配置热更新失败: {e}")

                # 托盘悬浮摘要
                if on_tick:
                    on_tick(_build_tooltip(cfg, now))

                # 非工作日：确保监听关闭
                if not is_workday(cfg, now):
                    if listener.running:
                        listener.stop()
                    if stop_event is not None:
                        if stop_event.wait(cfg.check_interval_seconds):
                            break
                    else:
                        time.sleep(cfg.check_interval_seconds)
                    continue

                pre_start, win_start, win_end = compute_window(cfg, now)

                # ① 预启动时刻 → 启动监听
                if (
                    not listener.running
                    and not today_has_record(cfg.log_file, "上班")
                    and pre_start <= now <= win_end
                ):
                    listener.start(pre_start, win_start, win_end)

                # ② 已记录（含手动 --checkin）→ 关闭监听（双保险）
                if listener.running and today_has_record(cfg.log_file, "上班"):
                    listener.stop()

                # ③ 窗口结束仍未记录 → 停止监听 + 写日志（F-07）
                if (
                    listener.running
                    and listener.win_end is not None
                    and now > listener.win_end
                ):
                    if not today_has_record(cfg.log_file, "上班"):
                        body = actions.perform_missed(cfg)
                        print(f"⚠️ 上班窗口结束，未检测到操作 | {body}")
                    listener.stop()

                # ④ 下班日志（到点即记）
                _handle_checkout_log(cfg, now)

                # ⑤ 下班弹窗（宽限内 + 人在电脑前）
                _handle_popup(cfg, now, popup_fn, idle_fn)

                # ⑥ 对点唤醒
                checkpoints: list[datetime] = []
                if not today_has_record(cfg.log_file, "上班"):
                    checkpoints.extend([pre_start, win_start, win_end])
                if (
                    not today_has_record(cfg.log_file, "下班")
                    or not today_has_record(cfg.log_file, "弹窗")
                ):
                    # 把动态计算的实际下班时间加入对点唤醒，保证一旦到达准点就能触发
                    checkpoints.append(compute_actual_off_time(cfg, now))
                if _sleep_to_next(now, cfg, checkpoints, stop_event):
                    break

            except Exception as e:
                # 异常自恢复（N-02）
                try:
                    write_log(cfg.log_file, f"异常: {type(e).__name__}: {e}")
                except Exception:
                    pass
                print(f"⚠️ 异常已捕获，继续运行: {e}")
                if stop_event is not None:
                    if stop_event.wait(cfg.check_interval_seconds):
                        break
                else:
                    time.sleep(cfg.check_interval_seconds)

    except KeyboardInterrupt:
        pass

    finally:
        listener.stop()
        print("\n👋 已退出守护进程")
