#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""上下班打卡计时器 · 入口"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from pathlib import Path

# Windows 控制台默认 GBK，print emoji 会抛 UnicodeEncodeError。
#  1) 有控制台（源码运行 / console 打包）：强制 UTF-8 + errors=replace；
#  2) 无控制台（--windowed 打包）：sys.stdout/stderr 为 None，改为写入
#     %APPDATA%/WorkTimer/app.log，既能排障又不会弹黑色控制台窗口。
if sys.stdout is None or sys.stderr is None:
    try:
        _log_dir = Path(os.environ.get("APPDATA") or str(Path.home())) / "WorkTimer"
        _log_dir.mkdir(parents=True, exist_ok=True)
        _log_path = _log_dir / "app.log"
        # 超过 1 MB 轮转一次，避免日志无限增长
        if _log_path.is_file() and _log_path.stat().st_size > 1024 * 1024:
            _old = _log_dir / "app.log.old"
            if _old.is_file():
                _old.unlink()
            _log_path.replace(_old)
        _log_stream = open(
            _log_path, "a", encoding="utf-8", errors="replace", buffering=1
        )
        _log_stream.write(f"\n=== WorkTimer 启动 {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
        sys.stdout = sys.stderr = _log_stream
    except OSError:
        # 写不了日志也不影响主流程：CPython 中 print 到 None 是静默的
        pass
else:
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass

FROZEN = getattr(sys, "frozen", False)
# 源码模式：基于脚本目录定位 worktimer 包与图标资源；
# 打包模式：资源随 exe 一起安装，包路径由 PyInstaller 处理。
BASE_DIR = (
    Path(sys.executable).resolve().parent if FROZEN
    else Path(__file__).resolve().parent
)
if not FROZEN and str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from worktimer.actions import do_checkin_cli, do_checkout_cli
from worktimer.config import default_config_path, ensure_config_file, load_config

LOCK_PORT = 45678


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="上下班打卡计时器")
    parser.add_argument("--checkin", action="store_true", help="立即记录上班")
    parser.add_argument("--checkout", action="store_true", help="立即弹出下班提示（测试用）")
    parser.add_argument("--force", action="store_true", help="忽略时间/工作日/重复校验")
    parser.add_argument("--at", metavar="HH:MM", help="配合 --checkin 指定补卡时间（F-44）")
    parser.add_argument("--no-tray", action="store_true", help="不启用托盘图标")
    parser.add_argument("--config-editor", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--makeup-editor", action="store_true", help=argparse.SUPPRESS)
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    # GUI 子进程入口：Qt 必须在自己的主线程运行，用完即退。
    # 统一使用 %APPDATA%/WorkTimer/config.json；首次运行自动创建/迁移。
    config_path = ensure_config_file(legacy_path=BASE_DIR / "config.json")
    if args.config_editor:
        from worktimer.config_editor import open_config_editor

        open_config_editor(config_path)
        return 0
    if args.makeup_editor:
        from worktimer.config_editor import open_makeup_editor

        open_makeup_editor(config_path)
        return 0

    try:
        cfg = load_config(config_path)
    except (FileNotFoundError, ValueError) as e:
        print(f"❌ {e}")
        return 1

    # ---- CLI 模式：只依赖 actions，不加载 listener / popup 以外的东西 ----
    if args.checkin:
        if args.at:
            # F-44：指定时刻补卡（已有记录则按 F-43 追加补卡修正）
            from worktimer.makeup import make_up_checkin

            ok, msg = make_up_checkin(cfg, args.at)
        else:
            ok, msg = do_checkin_cli(cfg, force=args.force)
        print(("✅ " if ok else "ℹ️ ") + msg)
        return 0 if ok else 1

    if args.checkout:
        from worktimer.popup import show_fullscreen_popup
        ok, msg = do_checkout_cli(cfg, force=args.force, popup_fn=show_fullscreen_popup)
        print(("✅ " if ok else "ℹ️ ") + msg)
        return 0 if ok else 1

    # ---- 守护进程模式：加载所有依赖 ----
    try:
        import pynput  # noqa: F401
    except ImportError:
        print("❌ 未安装 pynput，请先执行: pip install pynput")
        return 1

    from worktimer.daemon import run_daemon
    from worktimer.listener import ActivityListener
    from worktimer.popup import show_fullscreen_popup
    from worktimer.system import acquire_single_instance_lock, get_idle_seconds

    lock = acquire_single_instance_lock(LOCK_PORT)
    if lock is None:
        print("ℹ️ 已有实例在运行，本次退出")
        return 0

    stop_event = threading.Event()
    daemon_thread = None

    try:
        if args.no_tray:
            # 无托盘：守护进程直接跑在主线程（Ctrl+C 退出）
            listener = ActivityListener(cfg)
            run_daemon(
                cfg, listener, show_fullscreen_popup, get_idle_seconds,
                config_path=config_path,
            )
        else:
            # 托盘模式：守护进程放后台线程，主线程跑托盘消息循环
            from worktimer.tray import TrayController

            tray = TrayController()
            gui_process: dict[str, object] = {"config": None, "makeup": None}

            def spawn_gui(kind: str) -> None:
                # Qt GUI 必须在独立进程的主线程运行：托盘消息循环在主线程，
                # 若在同一进程后台线程创建 QApplication 会卡死。
                # 独立进程还能天然做到同类窗口单实例去重。
                import subprocess

                proc = gui_process[kind]
                if proc is not None and proc.poll() is None:  # type: ignore[union-attr]
                    return

                flag = "--config-editor" if kind == "config" else "--makeup-editor"
                label = "配置窗口" if kind == "config" else "补卡窗口"
                try:
                    if FROZEN:
                        # 打包模式：启动自身 exe，走隐藏的 GUI 子进程入口。
                        gui_process[kind] = subprocess.Popen([sys.executable, flag])
                    else:
                        # 源码模式：用 pythonw 直接跑脚本，避免控制台黑框。
                        pythonw = Path(sys.executable).with_name("pythonw.exe")
                        exe = pythonw if pythonw.exists() else Path(sys.executable)
                        editor_script = BASE_DIR / "worktimer" / "config_editor.py"
                        cmd = [str(exe), str(editor_script), str(config_path)]
                        if kind == "makeup":
                            cmd.append("--makeup")
                        gui_process[kind] = subprocess.Popen(cmd, cwd=str(BASE_DIR))
                except OSError as e:
                    print(f"⚠️ 无法打开{label}: {e}")

            def on_open_config() -> None:
                spawn_gui("config")

            def on_makeup() -> None:
                spawn_gui("makeup")

            def on_exit() -> None:
                stop_event.set()
                # GUI 窗口都是独立进程，主程序退出时一并关闭
                for proc in gui_process.values():
                    if proc is not None and proc.poll() is None:  # type: ignore[union-attr]
                        proc.terminate()  # type: ignore[union-attr]
                tray.stop()

            daemon_thread = threading.Thread(
                target=run_daemon,
                args=(
                    cfg,
                    ActivityListener(cfg),
                    show_fullscreen_popup,
                    get_idle_seconds,
                ),
                kwargs={
                    "config_path": config_path,
                    "stop_event": stop_event,
                    "on_tick": tray.set_summary,
                },
                daemon=True,
            )
            daemon_thread.start()

            try:
                tray.create(on_open_config, on_makeup, on_exit)
                tray.run()
            except KeyboardInterrupt:
                stop_event.set()
                tray.stop()
            finally:
                stop_event.set()
                if daemon_thread.is_alive():
                    daemon_thread.join(timeout=3)
    finally:
        try:
            lock.close()
        except Exception:
            pass

    return 0


if __name__ == "__main__":
    sys.exit(main())
