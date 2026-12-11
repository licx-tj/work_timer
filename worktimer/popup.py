"""全屏弹窗（tkinter 只在此模块 import）"""
from __future__ import annotations


def show_fullscreen_popup(message: str, duration_seconds: int) -> None:
    """黑底白字全屏提示，N 秒后自动关闭，ESC 可提前关闭。tkinter 不可用时降级到控制台。"""
    try:
        import tkinter as tk
    except ImportError:
        print(f"[弹窗降级] {message}")
        return

    try:
        root = tk.Tk()
        root.attributes("-fullscreen", True)
        root.attributes("-topmost", True)
        root.configure(bg="black")
        root.bind("<Escape>", lambda e: root.destroy())

        label = tk.Label(
            root,
            text=message,
            font=("Microsoft YaHei", 48, "bold"),
            fg="white",
            bg="black",
            wraplength=root.winfo_screenwidth() - 200,
            justify="center",
        )
        label.pack(expand=True, fill="both")
        root.after(int(duration_seconds * 1000), root.destroy)
        root.mainloop()
    except Exception as e:
        print(f"[弹窗异常: {e}] {message}")