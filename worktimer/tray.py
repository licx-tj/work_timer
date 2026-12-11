"""系统托盘图标（pystray / Pillow 只在此模块 import）"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, Optional

# 源码模式基于项目根目录，打包模式基于 exe 所在目录
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

# 优先使用 ico，其次是最新的 png，最后是旧图标
ICON_FILENAMES = ("托盘图标.ico", "托盘图标 (2).png", "托盘图标.png")
ICON_SIZE = 64  # 托盘图标渲染尺寸


def _icon_search_dirs() -> list[Path]:
    """图标搜索目录，按优先级排列。

    PyInstaller 6 的 onedir 会把 --add-data 放进 _internal/，
    而 sys.executable 在上一级，因此需要同时检查 sys._MEIPASS。
    """
    dirs = [BASE_DIR]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        resource_dir = Path(meipass)
        if resource_dir not in dirs:
            dirs.append(resource_dir)
    return dirs


def _find_icon_path() -> Optional[Path]:
    """在 img/ 与项目根目录下查找托盘图标（新图标优先）。"""
    for filename in ICON_FILENAMES:
        for base in _icon_search_dirs():
            for candidate in (
                base / "img" / filename,
                base / filename,
            ):
                if candidate.is_file():
                    return candidate
    return None


def _prepare_icon_image(img):
    """把原始 PNG 裁出主体并把边缘白底转透明，返回正方形 RGBA 图。"""
    from PIL import ImageChops, ImageDraw, ImageFilter

    # 用深色主体像素定位边界，避开右下角浅灰色的水印
    gray = img.convert("L")
    mask = gray.point(lambda v: 255 if v < 180 else 0)
    bbox = mask.getbbox()

    # 兜底：整图偏暗时退回非白像素边界
    if not bbox:
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bbox = ImageChops.difference(img.convert("RGB"), bg).getbbox()

    if bbox:
        x0, y0, x1, y1 = bbox
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        side = int(max(x1 - x0, y1 - y0) * 1.02)  # 留一点阴影余量
        side = min(side, img.width, img.height)
        half = side // 2
        # 以主体为中心裁正方形，并夹在原图范围内，避免出现负数偏移
        left = max(0, min(cx - half, img.width - side))
        top = max(0, min(cy - half, img.height - side))
        img = img.crop((left, top, left + side, top + side))

    # 把与四条边连通的浅色背景变透明；
    # 内部白色时钟被深色圆环包围、不与边缘连通，会被保留。
    light = img.convert("L").point(lambda v: 255 if v >= 200 else 0)
    w, h = light.size
    for seed in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        ImageDraw.floodfill(light, seed, 128, thresh=0)
    alpha = light.point(lambda v: 0 if v == 128 else 255)
    alpha = alpha.filter(ImageFilter.GaussianBlur(0.8))
    img.putalpha(alpha)
    return img


def _load_icon_image():
    """加载用户图标：ico 直接用，png 则裁切+透明化后缩放；失败用内置图标。"""
    from PIL import Image

    path = _find_icon_path()
    if path is not None:
        try:
            img = Image.open(path).convert("RGBA")
            # ico 已是处理好的透明多尺寸图，无需再做白底裁切
            if path.suffix.lower() != ".ico":
                img = _prepare_icon_image(img)
            return img.resize((ICON_SIZE, ICON_SIZE), Image.LANCZOS)
        except Exception:
            pass  # 图标损坏 / 读取失败 → 回退到内置图标

    # 回退：代码生成的简易时钟图标
    from PIL import ImageDraw

    img = Image.new("RGBA", (ICON_SIZE, ICON_SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), fill=(38, 118, 210, 255), outline="white", width=2)
    draw.line((32, 32, 32, 16), fill="white", width=4)
    draw.line((32, 32, 45, 32), fill="white", width=4)
    draw.ellipse((29, 29, 35, 35), fill="white")
    return img


class TrayController:
    """封装 pystray 图标的创建、tooltip 更新与生命周期。"""

    def __init__(self, base_title: str = "打卡计时器"):
        self._icon = None
        self._title = base_title

    def create(
        self,
        on_open_config: Callable[[], None],
        on_makeup: Callable[[], None],
        on_exit: Callable[[], None],
    ):
        import pystray

        self._icon = pystray.Icon(
            "work_timer",
            _load_icon_image(),
            self._title,
            menu=pystray.Menu(
                pystray.MenuItem("打开配置", lambda icon, item: on_open_config()),
                pystray.MenuItem("手动补卡…", lambda icon, item: on_makeup()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("退出", lambda icon, item: on_exit()),
            ),
        )
        # Windows 上 on_activated 对应左键单击
        self._icon.on_activated = lambda icon: on_open_config()
        return self._icon

    def set_summary(self, text: str) -> None:
        """更新悬浮提示内容（守护线程调用）。"""
        self._title = text
        icon = self._icon
        if icon is not None:
            try:
                icon.title = text
            except Exception:
                pass  # 托盘已销毁或平台不支持动态标题，忽略

    def run(self) -> None:
        """阻塞运行托盘消息循环（需在主线程调用）。"""
        if self._icon is not None:
            self._icon.run()

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
