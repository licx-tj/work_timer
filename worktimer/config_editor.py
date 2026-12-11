"""配置编辑窗口（PySide6 只在此模块 import）
macOS 设置面板风格：左侧导航栏、右侧内容卡片、自绘开关、自定义时间选择器。
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QBuffer, QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

# 兼容两种运行方式：作为包导入（work_timer.py 引用）与作为脚本独立运行
from datetime import datetime

if __package__:
    from . import autostart, tray
    from .config import default_config_path, ensure_config_file, load_config
    from .logging_util import get_today_checkin_time
    from .makeup import make_up_checkin
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from worktimer import autostart, tray
    from worktimer.config import default_config_path, ensure_config_file, load_config
    from worktimer.logging_util import get_today_checkin_time
    from worktimer.makeup import make_up_checkin


def _side_icon_pixmap(size: int) -> Optional[QPixmap]:
    """侧栏图标：ico 直接由 Qt 读取，避免为一张小图加载 Pillow 拖慢启动。"""
    try:
        path = tray._find_icon_path()
        if path is None:
            return None
        if path.suffix.lower() == ".ico":
            pixmap = QIcon(str(path)).pixmap(size, size)
            return None if pixmap.isNull() else pixmap

        # png 回退时才走托盘的裁切/透明化逻辑
        image = tray._load_icon_image().resize((size, size))
        buffer = QBuffer()
        buffer.open(QBuffer.WriteOnly)
        image.save(buffer, "PNG")
        pixmap = QPixmap()
        pixmap.loadFromData(QByteArray(buffer.data()))
        return pixmap if not pixmap.isNull() else None
    except Exception:
        return None

# ---------- 配色（macOS 设置风格）----------
BG = "#F7F7FB"
SIDEBAR_BG = "#ECECF1"
CARD = "#FFFFFF"
TEXT = "#1D1D1F"
SUBTEXT = "#6E6E73"
ACCENT = "#007AFF"
DIVIDER = "#E5E5EA"
FIELD_BG = "#F7F7FA"
BORDER = "#D7D7DC"

# 字段定义：(json 路径, 显示名, 类型, 必填, 分组)
# 类型: str / int / float / bool / hm / list_str / list_int / multiline
FIELDS = [
    ("work_window.start", "上班窗口开始", "hm", True, "工作时间"),
    ("work_window.end", "上班窗口结束", "hm", True, "工作时间"),
    ("off_work_time", "基准下班时间", "hm", True, "工作时间"),
    ("checkout_grace_minutes", "弹窗宽限 (分钟)", "int", False, "工作时间"),
    ("check_interval_seconds", "主循环间隔 (秒)", "int", False, "工作时间"),
    ("listener_pre_start_minutes", "监听预启动 (分钟)", "int", False, "监听设置"),
    ("listener_throttle_seconds", "事件节流 (秒)", "float", False, "监听设置"),
    ("listen_mouse_move", "监听鼠标移动", "bool", False, "监听设置"),
    ("popup_duration_seconds", "弹窗持续 (秒)", "int", False, "通知与提示"),
    ("popup_idle_max_seconds", "弹窗空闲阈值 (秒)", "int", False, "通知与提示"),
    ("messages", "提示语 (每行一条)", "multiline", True, "通知与提示"),
    ("log_file", "日志文件路径", "str", False, "通知与提示"),
    ("workdays", "工作日 (1=周一,逗号分隔)", "list_int", False, "工作日管理"),
    ("holidays", "节假日 (YYYY-MM-DD,逗号分隔)", "list_str", False, "工作日管理"),
    ("extra_workdays", "调休工作日 (YYYY-MM-DD,逗号分隔)", "list_str", False, "工作日管理"),
    ("auto_start", "开机自启动", "bool", False, "通用"),
]

GROUPS = ["工作时间", "监听设置", "通知与提示", "工作日管理", "通用"]

GROUP_DESCRIPTIONS = {
    "工作时间": "设定上班窗口、基准下班时间与主循环节奏。",
    "监听设置": "控制什么时候开始监听键鼠活动，以及事件节流策略。",
    "通知与提示": "配置下班提醒文案、弹窗时长与日志位置。",
    "工作日管理": "设置常规工作日、节假日和调休日期。",
    "通用": "管理系统行为，例如开机自启动。",
}

DEFAULT_RAW = {
    "work_window": {"start": "09:00", "end": "09:30"},
    "off_work_time": "18:00",
    "checkout_grace_minutes": 120,
    "popup_duration_seconds": 2,
    "messages": ["今天也辛苦啦，18 点咯，撤！"],
    "log_file": "worklog.log",
    "check_interval_seconds": 5,
    "workdays": [1, 2, 3, 4, 5],
    "holidays": [],
    "extra_workdays": [],
    "listener_pre_start_minutes": 5,
    "listener_throttle_seconds": 0.5,
    "listen_mouse_move": True,
    "popup_idle_max_seconds": 600,
    "auto_start": False,
}


def _get_path(data: dict, path: str):
    cur = data
    for part in path.split("."):
        cur = cur[part]
    return cur


def _set_path(data: dict, path: str, value) -> None:
    parts = path.split(".")
    cur = data
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = value


def _to_text(value, kind: str) -> str:
    if kind in ("list_int", "list_str"):
        return ",".join(str(v) for v in value)
    if kind == "multiline":
        return "\n".join(str(v) for v in value)
    if kind == "bool":
        return "1" if value else "0"
    return str(value)


def _normalize_hm(text: str) -> str:
    text = str(text).strip()
    parts = text.split(":")
    try:
        h, m = int(parts[0]), int(parts[1])
    except (ValueError, IndexError):
        return "09:00"
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return "09:00"
    return f"{h:02d}:{m:02d}"


def _parse_hm(text: str) -> Optional[str]:
    text = text.strip()
    parts = text.split(":")
    if len(parts) != 2:
        return None
    try:
        h, m = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return f"{h:02d}:{m:02d}"


def _parse_value(text: str, kind: str, required: bool):
    """返回 (值, 错误信息)。"""
    if kind == "hm":
        v = _parse_hm(text)
        return (v, None) if v else (None, "时间格式应为 HH:MM，且范围合法")
    if kind == "str":
        v = text.strip()
        return (v, None) if (v or not required) else (None, "不能为空")
    if kind == "int":
        try:
            return int(text.strip()), None
        except ValueError:
            return None, "必须是整数"
    if kind == "float":
        try:
            return float(text.strip()), None
        except ValueError:
            return None, "必须是数字"
    if kind == "bool":
        return text.strip() == "1", None
    if kind == "list_int":
        raw = [s.strip() for s in text.split(",") if s.strip()]
        try:
            return [int(s) for s in raw], None
        except ValueError:
            return None, "只能用逗号分隔的整数"
    if kind == "list_str":
        return [s.strip() for s in text.split(",") if s.strip()], None
    if kind == "multiline":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        return (lines, None) if (lines or not required) else (None, "至少写一条提示语")
    return None, f"未知类型 {kind}"


def _load_raw(config_path: Path) -> dict:
    """读取配置并合并默认值，兼容缺字段的旧配置。"""
    loaded = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError("配置文件根节点必须是 JSON 对象")

    raw = copy.deepcopy(DEFAULT_RAW)
    for key, value in loaded.items():
        if isinstance(value, dict) and isinstance(raw.get(key), dict):
            raw[key].update(value)
        else:
            raw[key] = value
    return raw


class ToggleSwitch(QAbstractButton):
    """macOS 风格自绘 Toggle 开关。"""

    def __init__(self, checked: bool = False, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(bool(checked))
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:
        return QSize(52, 30)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt 回调命名
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        track = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        radius = track.height() / 2
        path = QPainterPath()
        path.addRoundedRect(track, radius, radius)
        painter.fillPath(path, QColor(ACCENT if self.isChecked() else BORDER))

        diameter = track.height() - 6
        x = track.right() - diameter - 3 if self.isChecked() else track.left() + 3
        knob = QRectF(x, track.top() + 3, diameter, diameter)
        painter.setPen(QPen(Qt.NoPen))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(knob)


class WheelColumn(QWidget):
    """macOS 风格滚轮列：中间行高亮，上下渐隐，可滚轮/点击切换。"""

    ROW_H = 38
    VISIBLE = 5  # 奇数，中间为选中行

    def __init__(self, values: list[str], current: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.values = list(values)
        self._index = self.values.index(current) if current in self.values else 0
        self.setFixedSize(72, self.ROW_H * self.VISIBLE)
        self.setCursor(Qt.PointingHandCursor)

    def value(self) -> str:
        return self.values[self._index]

    def setValue(self, text: str) -> None:  # noqa: N802
        if text in self.values:
            self._index = self.values.index(text)
            self.update()

    def _step(self, delta: int) -> None:
        self._index = (self._index + delta) % len(self.values)
        self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta:
            self._step(-1 if delta > 0 else 1)
            event.accept()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        center = self.VISIBLE // 2
        row = int(event.position().y() // self.ROW_H)
        if row < center:
            self._step(-1)
        elif row > center:
            self._step(1)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        row_h = self.ROW_H
        center_y = self.height() // 2

        # 中间选中行的圆角高亮条
        sel = QRectF(5, center_y - row_h / 2 + 1, self.width() - 10, row_h - 2)
        path = QPainterPath()
        path.addRoundedRect(sel, 9, 9)
        painter.fillPath(path, QColor("#FFFFFF"))

        base_font = QFont(self.font())
        for offset in range(-self.VISIBLE // 2, self.VISIBLE // 2 + 1):
            idx = (self._index + offset) % len(self.values)
            y = center_y + offset * row_h
            alpha = 255 if offset == 0 else max(55, 255 - abs(offset) * 80)
            color = QColor(TEXT)
            color.setAlpha(alpha)
            painter.setPen(color)

            font = QFont(base_font)
            font.setPointSize(17 if offset == 0 else 14)
            font.setBold(offset == 0)
            painter.setFont(font)
            painter.drawText(
                QRectF(0, y - row_h / 2, self.width(), row_h),
                Qt.AlignCenter,
                self.values[idx],
            )

        # 上下渐隐遮罩，营造滚轮纵深
        fade = int(self.height() * 0.30)
        top = QLinearGradient(0, 0, 0, fade)
        top.setColorAt(0, QColor(FIELD_BG))
        top.setColorAt(1, QColor(247, 247, 250, 0))
        painter.fillRect(QRectF(0, 0, self.width(), fade), top)

        bottom = QLinearGradient(0, self.height() - fade, 0, self.height())
        bottom.setColorAt(0, QColor(247, 247, 250, 0))
        bottom.setColorAt(1, QColor(FIELD_BG))
        painter.fillRect(QRectF(0, self.height() - fade, self.width(), fade), bottom)


class ContentScrollArea(QScrollArea):
    """macOS 风格内容区：不显示滚动条，内容超出时用滚轮/触控板滚动。"""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("ScrollArea")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def _scroll_by(self, delta: int) -> bool:
        """滚动 delta 像素；返回是否真的发生了滚动。"""
        bar = self.verticalScrollBar()
        if bar.maximum() <= bar.minimum():
            return False
        bar.setValue(bar.value() - delta)
        return True

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt 回调命名
        delta = event.pixelDelta().y()
        if delta == 0:
            # 鼠标滚轮一格通常是 120 个角度单位，换算成约 60px
            delta = int(event.angleDelta().y() * 0.5)
        if delta and self._scroll_by(delta):
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt 回调命名
        key = event.key()
        bar = self.verticalScrollBar()
        if key == Qt.Key_Home:
            bar.setValue(bar.minimum())
            event.accept()
        elif key == Qt.Key_End:
            bar.setValue(bar.maximum())
            event.accept()
        elif key in (Qt.Key_PageDown, Qt.Key_Down):
            self._scroll_by(-60)
            event.accept()
        elif key in (Qt.Key_PageUp, Qt.Key_Up):
            self._scroll_by(60)
            event.accept()
        else:
            super().keyPressEvent(event)


class TimePickerDialog(QDialog):
    """macOS 风格滚轮式时间选择弹窗。"""

    def __init__(self, initial: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("选择时间")
        self.setModal(True)
        self.setFixedSize(340, 320)
        self.setObjectName("TimePickerDialog")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(14)

        hint = QLabel("选择时间")
        hint.setObjectName("DialogHint")
        hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(hint)

        # 滚轮容器：浅灰底 + 中间白色高亮条
        wheel_box = QFrame()
        wheel_box.setObjectName("WheelBox")
        wheel_layout = QHBoxLayout(wheel_box)
        wheel_layout.setContentsMargins(16, 6, 16, 6)
        wheel_layout.setSpacing(4)
        wheel_layout.addStretch(1)

        initial = _normalize_hm(initial)
        hour_str, minute_str = initial.split(":")
        self.hour_wheel = WheelColumn([f"{h:02d}" for h in range(24)], hour_str)
        self.minute_wheel = WheelColumn([f"{m:02d}" for m in range(60)], minute_str)
        wheel_layout.addWidget(self.hour_wheel)

        colon = QLabel(":")
        colon.setObjectName("WheelColon")
        colon.setFixedWidth(18)
        colon.setAlignment(Qt.AlignCenter)
        wheel_layout.addWidget(colon)
        wheel_layout.addWidget(self.minute_wheel)
        wheel_layout.addStretch(1)
        layout.addWidget(wheel_box)

        # 快捷时间
        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        for preset in ("09:00", "10:00", "12:00", "18:00"):
            button = QPushButton(preset)
            button.setObjectName("PresetButton")
            button.clicked.connect(lambda _checked=False, p=preset: self.set_value(p))
            preset_row.addWidget(button)
        layout.addLayout(preset_row)

        button_row = QHBoxLayout()
        button_row.addStretch(1)

        cancel = QPushButton("取消")
        cancel.setObjectName("SecondaryButton")
        cancel.clicked.connect(self.reject)
        button_row.addWidget(cancel)

        confirm = QPushButton("完成")
        confirm.setObjectName("PrimaryButton")
        confirm.clicked.connect(self.accept)
        button_row.addWidget(confirm)

        layout.addLayout(button_row)

    def set_value(self, text: str) -> None:  # noqa: N802
        hour_str, minute_str = _normalize_hm(text).split(":")
        self.hour_wheel.setValue(hour_str)
        self.minute_wheel.setValue(minute_str)

    def value(self) -> str:
        return f"{self.hour_wheel.value()}:{self.minute_wheel.value()}"


class TimePickerButton(QPushButton):
    """表单中的时间按钮，点击后弹出 TimePickerDialog。"""

    def __init__(self, initial: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("TimePicker")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(38)
        self._value = _normalize_hm(initial)
        self.setText(f"{self._value}   ▾")
        self.clicked.connect(self._open_picker)

    def value(self) -> str:
        return self._value

    def setValue(self, text: str) -> None:  # noqa: N802 - Qt 风格命名
        self._value = _normalize_hm(text)
        self.setText(f"{self._value}   ▾")

    def _open_picker(self) -> None:
        dialog = TimePickerDialog(self._value, self)
        if dialog.exec() == QDialog.Accepted:
            self.setValue(dialog.value())


class NoticeDialog(QDialog):
    """macOS 风格提示弹窗，替代 Qt 原生 QMessageBox。"""

    def __init__(
        self,
        kind: str,
        title: str,
        message: str,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)

        card = QFrame()
        card.setObjectName("NoticeCard")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(30)
        shadow.setColor(QColor(0, 0, 0, 45))
        shadow.setOffset(0, 6)
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(28, 26, 28, 22)
        layout.setSpacing(10)

        icons = {
            "success": ("✓", "NoticeIconSuccess"),
            "warning": ("!", "NoticeIconWarning"),
            "error": ("!", "NoticeIconError"),
        }
        glyph, object_name = icons.get(kind, icons["success"])
        icon = QLabel(glyph)
        icon.setObjectName(object_name)
        icon.setFixedSize(46, 46)
        icon.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon, 0, Qt.AlignHCenter)

        title_label = QLabel(title)
        title_label.setObjectName("NoticeTitle")
        title_label.setAlignment(Qt.AlignHCenter)
        layout.addWidget(title_label)

        message_label = QLabel(message)
        message_label.setObjectName("NoticeMessage")
        message_label.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        message_label.setWordWrap(True)
        layout.addWidget(message_label)

        layout.addSpacing(8)
        button = QPushButton("好")
        button.setObjectName("PrimaryButton")
        button.setFixedWidth(104)
        button.clicked.connect(self.accept)
        button_row = QHBoxLayout()
        button_row.addStretch(1)
        button_row.addWidget(button)
        button_row.addStretch(1)
        layout.addLayout(button_row)

        self.setFixedWidth(380)

    @classmethod
    def show_notice(
        cls,
        kind: str,
        title: str,
        message: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        cls(kind, title, message, parent).exec()


class MakeupDialog(QDialog):
    """手动补卡弹窗：选择到岗时间 → 写日志 → 自动重算下班时间（F-41~F-43）。"""

    def __init__(self, cfg, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("手动补卡")
        self.setModal(True)
        self.setFixedSize(420, 292)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 22, 24, 18)
        outer.setSpacing(12)

        title = QLabel("手动补卡")
        title.setObjectName("NoticeTitle")
        outer.addWidget(title)

        desc = QLabel(
            "当天未运行程序导致漏记上班时，可在这里补记今天实际到岗时间。"
        )
        desc.setObjectName("NoticeMessage")
        desc.setWordWrap(True)
        outer.addWidget(desc)

        existing = get_today_checkin_time(self.cfg.log_file, datetime.now())
        status = QLabel(
            f"今天已记录上班 {existing.strftime('%H:%M')}，本次将修正为所选时间"
            if existing
            else "今天还没有上班记录"
        )
        status.setObjectName("PageSubtitle")
        status.setWordWrap(True)
        outer.addWidget(status)

        row = QHBoxLayout()
        row.setSpacing(12)
        row_label = QLabel("到岗时间")
        row_label.setObjectName("FieldLabel")
        row.addWidget(row_label)
        row.addStretch(1)
        initial = (
            existing.strftime("%H:%M") if existing else self.cfg.work_window.start
        )
        self.time_button = TimePickerButton(initial)
        row.addWidget(self.time_button)
        outer.addLayout(row)

        outer.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("SecondaryButton")
        cancel.setFixedHeight(38)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)

        confirm = QPushButton("确认补卡")
        confirm.setObjectName("PrimaryButton")
        confirm.setFixedHeight(38)
        confirm.clicked.connect(self._confirm)
        buttons.addWidget(confirm)
        outer.addLayout(buttons)

    def _confirm(self) -> None:
        ok, msg = make_up_checkin(self.cfg, self.time_button.value())
        if not ok:
            NoticeDialog.show_notice("warning", "补卡失败", msg, self)
            return
        NoticeDialog.show_notice("success", "补卡成功", msg, self)
        self.accept()


class ConfigEditor(QDialog):
    """PySide6 配置编辑窗口。"""

    def __init__(
        self,
        config_path: Path,
        on_saved: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.config_path = config_path
        self.on_saved = on_saved
        self.raw = _load_raw(config_path)
        self.widgets: dict[str, QWidget] = {}
        self.built_pages: set[str] = set()  # 分组按需构建，缩短首屏时间

        self.setWindowTitle("Work Timer")
        self.setMinimumSize(820, 560)
        # 默认高度可完整容纳所有分组，无需显示滚动条
        self.resize(920, 640)
        self.setModal(True)
        self._apply_icon()

        self._build_ui()
        self._center_on_screen()

    def _apply_icon(self) -> None:
        pixmap = _side_icon_pixmap(64)
        if pixmap is not None:
            self.setWindowIcon(QIcon(pixmap))

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        # 小屏幕上适当收缩，窗口变矮时仍可用滚轮浏览内容
        max_width = max(self.minimumWidth(), geometry.width() - 40)
        max_height = max(self.minimumHeight(), geometry.height() - 60)
        width = min(self.width(), max_width)
        height = min(self.height(), max_height)
        self.resize(width, height)
        self.move(
            geometry.center().x() - width // 2,
            geometry.center().y() - height // 2,
        )

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_sidebar(), 0)
        root.addWidget(self._build_content(), 1)

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(236)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(20, 22, 18, 18)
        layout.setSpacing(12)

        icon_label = QLabel()
        icon_label.setObjectName("AppIcon")
        icon_label.setAlignment(Qt.AlignCenter)
        pixmap = _side_icon_pixmap(48)
        if pixmap is not None:
            icon_label.setPixmap(pixmap)
        layout.addWidget(icon_label)

        app_name = QLabel("Work Timer")
        app_name.setObjectName("AppName")
        app_name.setAlignment(Qt.AlignCenter)
        layout.addWidget(app_name)

        app_desc = QLabel("上下班打卡计时器")
        app_desc.setObjectName("AppDesc")
        app_desc.setAlignment(Qt.AlignCenter)
        layout.addWidget(app_desc)

        layout.addSpacing(22)

        nav_caption = QLabel("偏好设置")
        nav_caption.setObjectName("NavCaption")
        layout.addWidget(nav_caption)

        self.nav_list = QListWidget()
        self.nav_list.setObjectName("NavList")
        self.nav_list.setFrameShape(QFrame.NoFrame)
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav_list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for group in GROUPS:
            item = QListWidgetItem(group)
            item.setSizeHint(QSize(188, 46))
            self.nav_list.addItem(item)
        self.nav_list.setSpacing(4)
        self.nav_list.setCurrentRow(0)
        layout.addWidget(self.nav_list, 1)

        version = QLabel("v1.5.3 · PySide6")
        version.setObjectName("Version")
        version.setAlignment(Qt.AlignCenter)
        layout.addWidget(version)

        return sidebar

    def _build_content(self) -> QWidget:
        content = QWidget()
        content.setObjectName("ContentWrap")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(28, 24, 28, 18)
        layout.setSpacing(16)

        header = QWidget()
        header.setObjectName("Header")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(4)

        self.page_title = QLabel(GROUPS[0])
        self.page_title.setObjectName("PageTitle")
        header_layout.addWidget(self.page_title)

        self.page_subtitle = QLabel(GROUP_DESCRIPTIONS[GROUPS[0]])
        self.page_subtitle.setObjectName("PageSubtitle")
        header_layout.addWidget(self.page_subtitle)

        layout.addWidget(header)

        self.stack = QStackedWidget()
        self.stack.setObjectName("PageStack")
        # 先放空占位，只在首次切换到某分组时才构建该页字段
        for _group in GROUPS:
            self.stack.addWidget(QWidget())
        layout.addWidget(self.stack, 1)
        self._ensure_page_built(0)
        # removeWidget/insertWidget 会打乱 QStackedWidget 的当前索引，显式归位
        self.stack.setCurrentIndex(0)

        self.nav_list.currentRowChanged.connect(self._on_nav_changed)

        footer = QFrame()
        footer.setObjectName("Footer")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(0, 10, 0, 0)
        footer_layout.addStretch(1)

        cancel_button = QPushButton("取消")
        cancel_button.setObjectName("SecondaryButton")
        cancel_button.setFixedHeight(38)
        cancel_button.clicked.connect(self.reject)
        footer_layout.addWidget(cancel_button)

        save_button = QPushButton("保存")
        save_button.setObjectName("PrimaryButton")
        save_button.setFixedHeight(38)
        save_button.clicked.connect(self._save)
        footer_layout.addWidget(save_button)

        layout.addWidget(footer)
        return content

    def _build_group_page(self, group: str) -> QScrollArea:
        page = QWidget()
        page.setObjectName("Page")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 8, 8)
        page_layout.setSpacing(14)

        card = QFrame()
        card.setObjectName("Card")
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(24)
        shadow.setColor(QColor(0, 0, 0, 18))
        shadow.setOffset(0, 5)
        card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(22, 16, 22, 16)
        card_layout.setSpacing(0)

        fields = [f for f in FIELDS if f[4] == group]
        for index, (path, label, kind, required, _) in enumerate(fields):
            value = _get_path(self.raw, path)
            widget = self._make_widget(kind, value)

            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(16)

            label_widget = QLabel(label)
            label_widget.setObjectName("FieldLabel")
            label_widget.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            label_widget.setWordWrap(True)
            row_layout.addWidget(label_widget)

            # macOS 设置风格：标题靠左，输入控件统一靠右。
            row_layout.addStretch(1)
            if kind == "multiline":
                widget.setFixedWidth(260)
            elif kind not in ("bool", "hm"):
                widget.setFixedWidth(180)
            row_layout.addWidget(widget, 0, Qt.AlignRight | Qt.AlignVCenter)

            card_layout.addWidget(row)
            if index < len(fields) - 1:
                card_layout.addSpacing(10)
                divider = QFrame()
                divider.setObjectName("Divider")
                divider.setFixedHeight(1)
                card_layout.addWidget(divider)
                card_layout.addSpacing(10)

            self.widgets[path] = widget

        page_layout.addWidget(card)
        if group == "工作时间":
            page_layout.addWidget(self._build_makeup_card())
        page_layout.addStretch(1)

        scroll = ContentScrollArea()
        scroll.setWidget(page)
        return scroll

    def _build_makeup_card(self) -> QFrame:
        """「工作时间」页内的第二个补卡入口（F-42）。"""
        card = QFrame()
        card.setObjectName("Card")
        card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(24)
        shadow.setColor(QColor(0, 0, 0, 18))
        shadow.setOffset(0, 5)
        card.setGraphicsEffect(shadow)

        layout = QHBoxLayout(card)
        layout.setContentsMargins(22, 14, 22, 14)
        layout.setSpacing(16)

        label = QLabel("手动补卡")
        label.setObjectName("FieldLabel")
        layout.addWidget(label)
        layout.addStretch(1)

        button = QPushButton("手动补卡…")
        button.setObjectName("SecondaryButton")
        button.setFixedHeight(36)
        button.clicked.connect(self._open_makeup_dialog)
        layout.addWidget(button, 0, Qt.AlignRight | Qt.AlignVCenter)
        return card

    def _open_makeup_dialog(self) -> None:
        try:
            cfg = load_config(self.config_path)
        except Exception as e:
            NoticeDialog.show_notice("error", "无法补卡", f"配置读取失败：{e}", self)
            return
        MakeupDialog(cfg, self).exec()

    def _ensure_page_built(self, index: int) -> None:
        """首次进入某分组时才构建它的字段，避免启动时一次性画 5 页。"""
        if not 0 <= index < len(GROUPS):
            return
        group = GROUPS[index]
        if group in self.built_pages:
            return
        page = self._build_group_page(group)
        placeholder = self.stack.widget(index)
        self.stack.removeWidget(placeholder)
        self.stack.insertWidget(index, page)
        placeholder.deleteLater()
        self.built_pages.add(group)

    def _on_nav_changed(self, index: int) -> None:
        if 0 <= index < len(GROUPS):
            group = GROUPS[index]
            self.page_title.setText(group)
            self.page_subtitle.setText(GROUP_DESCRIPTIONS[group])
            self._ensure_page_built(index)
            self.stack.setCurrentIndex(index)

    def _make_widget(self, kind: str, value) -> QWidget:
        if kind == "bool":
            return ToggleSwitch(bool(value))

        if kind == "hm":
            return TimePickerButton(str(value))

        if kind == "multiline":
            widget = QPlainTextEdit()
            widget.setObjectName("TextEdit")
            widget.setPlainText(_to_text(value, kind))
            widget.setFixedHeight(84)
            return widget

        widget = QLineEdit()
        widget.setObjectName("TextEdit")
        widget.setText(_to_text(value, kind))
        widget.setFixedHeight(38)
        return widget

    def _widget_value(self, widget: QWidget, kind: str) -> str:
        if kind == "bool":
            return "1" if widget.isChecked() else "0"
        if kind == "hm":
            return widget.value()
        if kind == "multiline":
            return widget.toPlainText()
        return widget.text()

    def _save(self) -> None:
        new_raw = copy.deepcopy(self.raw)

        for path, label, kind, required, _ in FIELDS:
            widget = self.widgets.get(path)
            if widget is None:
                # 该分组尚未打开：保留原值，写回时 load_config 仍会整体校验
                continue
            text = self._widget_value(widget, kind)
            value, error = _parse_value(text, kind, required)
            if error:
                NoticeDialog.show_notice("warning", "配置校验失败", f"{label}：{error}", self)
                return
            _set_path(new_raw, path, value)

        content = json.dumps(new_raw, ensure_ascii=False, indent=2)
        tmp_path = self.config_path.with_name(self.config_path.name + ".tmp")
        try:
            tmp_path.write_text(content, encoding="utf-8")
            load_config(tmp_path)  # 写回前先验证
            tmp_path.replace(self.config_path)
        except Exception as e:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
            NoticeDialog.show_notice("error", "保存失败", str(e), self)
            return

        messages = ["配置已保存，将自动生效"]
        try:
            want_auto = bool(new_raw.get("auto_start", False))
            if autostart.is_auto_start() != want_auto:
                ok, msg = autostart.set_auto_start(want_auto)
                if not ok:
                    messages.append(f"开机自启设置失败：{msg}")
        except Exception as e:
            messages.append(f"开机自启设置异常：{e}")

        if self.on_saved:
            self.on_saved()

        NoticeDialog.show_notice("success", "成功", "\n".join(messages), self)
        self.accept()


STYLE_SHEET = """
QDialog {
    background: #F7F7FB;
    color: #1D1D1F;
    font-family: "Microsoft YaHei", "Segoe UI";
    font-size: 10pt;
}
QFrame#Sidebar {
    background: #ECECF1;
    border-right: 1px solid #DEDEE3;
}
QLabel#AppIcon {
    background: transparent;
}
QLabel#AppName {
    color: #1D1D1F;
    font-size: 15pt;
    font-weight: 700;
    background: transparent;
}
QLabel#AppDesc, QLabel#Version {
    color: #8E8E93;
    font-size: 9pt;
    background: transparent;
}
QLabel#NavCaption {
    color: #8E8E93;
    font-size: 9pt;
    font-weight: 600;
    padding-left: 8px;
    background: transparent;
}
QListWidget#NavList {
    background: transparent;
    border: none;
    outline: none;
    padding: 2px;
}
QListWidget#NavList::item {
    height: 46px;
    padding-left: 14px;
    border-radius: 9px;
    color: #3A3A3C;
    font-size: 11pt;
}
QListWidget#NavList::item:hover {
    background: #F7F7FA;
}
QListWidget#NavList::item:selected {
    background: #FFFFFF;
    color: #007AFF;
    font-weight: 600;
}
QWidget#ContentWrap {
    background: #F7F7FB;
}
QWidget#Header, QWidget#Page {
    background: transparent;
}
QLabel#PageTitle {
    color: #1D1D1F;
    font-size: 22pt;
    font-weight: 700;
}
QLabel#PageSubtitle {
    color: #6E6E73;
    font-size: 10pt;
}
QScrollArea#ScrollArea {
    background: transparent;
    border: none;
}
QFrame#Card {
    background: #FFFFFF;
    border: 1px solid #E5E5EA;
    border-radius: 16px;
}
QFrame#Divider {
    background: #ECECF1;
    border: none;
}
QLabel#FieldLabel {
    color: #3A3A3C;
    background: transparent;
}
QLineEdit#TextEdit,
QPlainTextEdit#TextEdit {
    background: #F7F7FA;
    color: #1D1D1F;
    border: 1px solid #D7D7DC;
    border-radius: 9px;
    padding: 7px 10px;
    selection-background-color: #007AFF;
    selection-color: #FFFFFF;
}
QLineEdit#TextEdit:focus,
QPlainTextEdit#TextEdit:focus {
    border: 1px solid #007AFF;
    background: #FFFFFF;
}
QPushButton#TimePicker {
    background: #F7F7FA;
    color: #1D1D1F;
    border: 1px solid #D7D7DC;
    border-radius: 9px;
    padding: 7px 12px;
    text-align: left;
    font-weight: 600;
}
QPushButton#TimePicker:hover {
    background: #FFFFFF;
    border: 1px solid #B7B7BE;
}
QFrame#Footer {
    background: transparent;
    border-top: 1px solid #E5E5EA;
}
QPushButton#PrimaryButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0A84FF, stop:1 #0062CC);
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 8px 22px;
    font-weight: 700;
}
QPushButton#PrimaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2A93FF, stop:1 #0062CC);
}
QPushButton#SecondaryButton {
    background: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid #D7D7DC;
    border-radius: 10px;
    padding: 8px 20px;
    font-weight: 600;
}
QPushButton#SecondaryButton:hover {
    background: #F7F7FA;
}
QDialog#TimePickerDialog {
    background: #F7F7FB;
}
QLabel#DialogHint {
    color: #6E6E73;
    font-size: 10pt;
    font-weight: 600;
}
QFrame#WheelBox {
    background: #F7F7FA;
    border: 1px solid #E5E5EA;
    border-radius: 14px;
}
QLabel#WheelColon {
    color: #3A3A3C;
    background: transparent;
    font-size: 20pt;
    font-weight: 600;
}
QPushButton#PresetButton {
    background: #FFFFFF;
    color: #3A3A3C;
    border: 1px solid #D7D7DC;
    border-radius: 8px;
    padding: 6px 4px;
}
QPushButton#PresetButton:hover {
    background: #EAF4FF;
    color: #007AFF;
    border: 1px solid #9CC9FF;
}
QFrame#NoticeCard {
    background: #FFFFFF;
    border: 1px solid #E5E5EA;
    border-radius: 18px;
}
QLabel#NoticeIconSuccess,
QLabel#NoticeIconWarning,
QLabel#NoticeIconError {
    color: #FFFFFF;
    border-radius: 23px;
    font-size: 22pt;
    font-weight: 700;
}
QLabel#NoticeIconSuccess { background: #34C759; }
QLabel#NoticeIconWarning { background: #FF9500; }
QLabel#NoticeIconError { background: #FF3B30; }
QLabel#NoticeTitle {
    color: #1D1D1F;
    font-size: 14pt;
    font-weight: 700;
}
QLabel#NoticeMessage {
    color: #6E6E73;
    font-size: 11pt;
}
"""


def _ensure_qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE_SHEET)
    return app


def open_config_editor(
    config_path: Path,
    on_saved: Optional[Callable[[], None]] = None,
) -> None:
    """打开配置编辑窗口（阻塞，调用方应在独立进程中调用）。"""
    _ensure_qt_app()
    editor = ConfigEditor(config_path, on_saved=on_saved)
    editor.exec()


def open_makeup_editor(config_path: Path) -> None:
    """打开手动补卡弹窗（阻塞，调用方应在独立进程中调用）。"""
    _ensure_qt_app()
    MakeupDialog(load_config(config_path)).exec()


def main() -> int:
    """脚本独立运行入口（源码模式）；冻结模式由 work_timer.py 分发。"""
    args = sys.argv[1:]
    makeup_mode = "--makeup" in args
    paths = [a for a in args if not a.startswith("--")]
    path = Path(paths[0]) if paths else ensure_config_file(default_config_path())
    if not path.exists():
        ensure_config_file(path)
    if makeup_mode:
        open_makeup_editor(path)
    else:
        open_config_editor(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
