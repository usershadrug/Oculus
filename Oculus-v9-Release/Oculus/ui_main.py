"""Oculus desktop interface (PyQt6) — Minimal iOS Liquid Glass UI with EN/RU toggle.

Top bar: Gemini-style minimal dark header with "Oculus", "=" language switcher (EN/RU),
and native Windows-style Minimize / Maximize / Close caption controls.
Window behavior: Opens windowed (not fullscreen), supports native Windows WM_NCHITTEST
resizing from all 8 edges/corners, Aero Snap, and Windows 11 rounded corners.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import re
import time
from pathlib import Path

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QCloseEvent,
    QColor,
    QFont,
    QFontDatabase,
    QIcon,
    QImage,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGraphicsObject,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from analyzer import TaskAnalyzer
from appearance import NEUTRAL_GLOW_QUATERNARY, NEUTRAL_GLOW_SECONDARY, NEUTRAL_GLOW_TERTIARY, PROVIDER_THEMES, design_values, stylesheet
from chat_engine import ChatEngine
from config import (
    ANALYZE_MINUTES,
    APP_NAME,
    BG,
    BRAND_DIR,
    DEFAULT_FPS,
    EMERGENCY_HOTKEY_QT,
    FONT_CANDIDATES,
    SPLASH_COUNT,
    SURFACE,
    TASKS_DIR,
    TEXT,
    TEXT_MUTED,
    log,
)
from context_tools import PrivacyGuard
from db_manager import DBManager
from i18n import tr
from live_assistant import CommandRunner, LiveAssistant
from player import EmergencyHotkey, SessionViewer, TaskPlayer
from qwen_vl import QwenVL
from recorder import BackgroundRecorder, FrameStore, MouseTracker, ScreenCaptureWorker
from settings import SettingsDialog, load_settings, save_settings


def load_app_icon() -> QIcon:
    """Build a crisp multi-resolution QIcon from the supplied Oculus logo."""
    icon = QIcon()
    for name in (
        "oculus-icon-32.png",
        "oculus-icon-64.png",
        "oculus-icon-128.png",
        "oculus-icon-256.png",
        "oculus-icon.png",
    ):
        path = BRAND_DIR / name
        if path.exists():
            icon.addFile(str(path))
    ico = BRAND_DIR / "oculus-icon.ico"
    if ico.exists() and icon.isNull():
        icon.addFile(str(ico))
    fallback = BRAND_DIR / "oculus-mark-source.png"
    if fallback.exists() and icon.isNull():
        icon.addFile(str(fallback))
    return icon


def _interactive(widget: QWidget) -> QWidget:
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


_SHORT_GREETINGS = {
    "ку", "ку ку", "куку", "привет", "приветик", "здравствуй", "здравствуйте",
    "доброе утро", "добрый день", "добрый вечер", "хай", "салют", "hello", "hi", "hey",
}


def _is_short_greeting(text: str) -> bool:
    normalized = re.sub(r"[^\w]+", " ", text.casefold(), flags=re.UNICODE).strip()
    return normalized in _SHORT_GREETINGS


def apply_theme(app: QApplication, design=None) -> None:
    design = design_values(design)
    app.setStyle("Fusion")
    families = set(QFontDatabase.families())
    family = next(
        (f for f in FONT_CANDIDATES if f in families),
        QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family(),
    )
    font = QFont(family)
    font.setPixelSize(design["font_size"])
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)
    pal = app.palette()
    for role, color in (
        (QPalette.ColorRole.Window, design["canvas_color"]),
        (QPalette.ColorRole.WindowText, TEXT),
        (QPalette.ColorRole.Base, SURFACE),
        (QPalette.ColorRole.Text, TEXT),
        (QPalette.ColorRole.Link, "#93C5FD"),
        (QPalette.ColorRole.LinkVisited, "#C4B5FD"),
        (QPalette.ColorRole.Button, SURFACE),
        (QPalette.ColorRole.ButtonText, TEXT),
        (QPalette.ColorRole.Highlight, design["accent_color"]),
        (QPalette.ColorRole.PlaceholderText, TEXT_MUTED),
    ):
        pal.setColor(role, QColor(color))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(design))


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        round(c1.red() + (c2.red() - c1.red()) * t),
        round(c1.green() + (c2.green() - c1.green()) * t),
        round(c1.blue() + (c2.blue() - c1.blue()) * t),
    )


def _enable_win11_rounded_corners(win_id: int) -> None:
    """Ask Windows 11 DWM to apply native smooth rounded corners to the frameless window."""
    if os.name != "nt" or not win_id:
        return
    try:
        from ctypes import wintypes
        dwmapi = ctypes.WinDLL("dwmapi")
        dwmapi.DwmSetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        DWMWA_WINDOW_CORNER_PREFERENCE = 33
        preference = ctypes.c_int(2)
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(int(win_id)),
            wintypes.DWORD(DWMWA_WINDOW_CORNER_PREFERENCE),
            ctypes.byref(preference),
            ctypes.sizeof(preference),
        )
    except Exception:
        pass


# =====================================================================
#  Animated Liquid Glass Ambient Background
# =====================================================================
class SplashBlob(QGraphicsObject):
    def __init__(self, radius: float, alpha: int, color: str = "#E2E5EC") -> None:
        super().__init__()
        self._radius = radius
        self._alpha = alpha
        self.color = color
        self._render_color = QColor(color)
        self._boost = 0.0

    def boundingRect(self) -> QRectF:
        r = self._radius * (1.0 + 0.28 * self._boost)
        return QRectF(-r, -r, 2 * r, 2 * r)

    def set_render_color(self, qcolor: QColor) -> None:
        self._render_color = QColor(qcolor)
        self.update()

    def set_boost(self, boost: float) -> None:
        self.prepareGeometryChange()
        self._boost = max(0.0, float(boost))
        self.update()

    def paint(self, painter: QPainter, option, widget=None) -> None:
        r = self._radius * (1.0 + 0.26 * self._boost)
        gradient = QRadialGradient(QPointF(0, 0), r)
        center = QColor(self._render_color)
        mid = QColor(self._render_color)
        edge = QColor(self._render_color)
        alpha = min(220, int(self._alpha * (1.0 + 1.35 * self._boost)))
        center.setAlpha(alpha)
        mid.setAlpha(int(alpha * 0.42))
        edge.setAlpha(0)
        gradient.setColorAt(0.0, center)
        gradient.setColorAt(0.5, mid)
        gradient.setColorAt(1.0, edge)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(gradient))
        painter.drawEllipse(QRectF(-r, -r, 2 * r, 2 * r))


class SplashBackground(QGraphicsView):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet("background: transparent; border: none;")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setInteractive(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)

        self.canvas_color = BG
        self._colors = [
            QColor("#EAECEF"),
            QColor(NEUTRAL_GLOW_SECONDARY),
            QColor(NEUTRAL_GLOW_TERTIARY),
            QColor(NEUTRAL_GLOW_QUATERNARY),
        ]
        self._phase = 0.0
        self._pulse_progress = 0.0
        self._pulse_active = False
        self._reduced_motion = os.environ.get("OCULUS_REDUCED_MOTION") == "1"
        self.pulse_count = 0
        self._color_anim: QVariantAnimation | None = None
        self._pulse_anim: QVariantAnimation | None = None

        self._blobs: list[SplashBlob] = []
        radii = (390.0, 355.0, 330.0, 345.0)
        init_colors = ("#EAECEF", NEUTRAL_GLOW_SECONDARY, NEUTRAL_GLOW_TERTIARY, NEUTRAL_GLOW_QUATERNARY)
        for i in range(SPLASH_COUNT):
            blob = SplashBlob(radius=radii[i % len(radii)], alpha=76, color=init_colors[i % len(init_colors)])
            self.scene().addItem(blob)
            self._blobs.append(blob)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(30)
        self._anim_timer.timeout.connect(self._tick_animation)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.scene().setSceneRect(0, 0, self.width(), self.height())
        self._position_blobs()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._position_blobs()
        if not self._reduced_motion and not self._anim_timer.isActive():
            self._anim_timer.start()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if self._anim_timer.isActive():
            self._anim_timer.stop()

    def _position_blobs(self) -> None:
        w = max(1.0, float(self.width()))
        h = max(1.0, float(self.height()))
        t = self._phase
        coords = (
            (0.20 + 0.19 * math.sin(t * 0.70), 0.76 + 0.17 * math.cos(t * 0.54)),
            (0.82 + 0.17 * math.cos(t * 0.62 + 1.2), 0.22 + 0.17 * math.sin(t * 0.50 + 0.7)),
            (0.26 + 0.21 * math.cos(t * 0.52 + 2.4), 0.24 + 0.18 * math.sin(t * 0.64 + 1.9)),
            (0.76 + 0.20 * math.sin(t * 0.58 + 3.6), 0.74 + 0.16 * math.cos(t * 0.48 + 2.7)),
        )
        for i, blob in enumerate(self._blobs):
            fx, fy = coords[i % len(coords)]
            blob.setPos(QPointF(w * fx, h * fy))

    def _tick_animation(self) -> None:
        self._phase += 0.015
        self._position_blobs()
        self.viewport().update()

    def set_design(
        self,
        values,
        secondary_color: str | None = None,
        tertiary_color: str | None = None,
        quaternary_color: str | None = None,
        animate: bool = False,
    ) -> None:
        d = design_values(values)
        self.canvas_color = d["canvas_color"]
        c0 = QColor(d["glow_color"])
        is_neutral = d["glow_color"] in ("#EAECEF", "#E2E5EC")
        c1 = QColor(secondary_color) if secondary_color else (QColor(NEUTRAL_GLOW_SECONDARY) if is_neutral else c0.lighter(118))
        c2 = QColor(tertiary_color) if tertiary_color else (QColor(NEUTRAL_GLOW_TERTIARY) if is_neutral else c0.darker(112))
        c3 = QColor(quaternary_color) if quaternary_color else (QColor(NEUTRAL_GLOW_QUATERNARY) if is_neutral else c1.darker(110))
        targets = [c0, c1, c2, c3]

        alpha = max(24, int(d["glow_strength"] * 3.8))
        for i, blob in enumerate(self._blobs):
            blob.color = d["glow_color"]
            blob._alpha = alpha if i < 2 else int(alpha * 0.86)

        if animate and not self._reduced_motion:
            starts = [QColor(c) for c in self._colors]
            if self._color_anim is not None:
                self._color_anim.stop()
            anim = QVariantAnimation(self)
            anim.setDuration(950)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

            def _on_step(val):
                cur = [_lerp_color(starts[i], targets[i], val) for i in range(4)]
                self._colors = cur
                for idx, blob in enumerate(self._blobs):
                    blob.set_render_color(cur[idx % 4])
                self.viewport().update()

            anim.valueChanged.connect(_on_step)
            self._color_anim = anim
            anim.start()
        else:
            self._colors = targets
            for idx, blob in enumerate(self._blobs):
                blob.set_render_color(targets[idx % 4])
            self.viewport().update()

    def pulse(self) -> None:
        """Dynamic dual-ring luminous ripple + glow bloom when an AI provider connects."""
        self.pulse_count += 1
        if self._reduced_motion:
            return
        if self._pulse_anim is not None:
            self._pulse_anim.stop()
        self._pulse_active = True
        anim = QVariantAnimation(self)
        anim.setDuration(1350)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _on_pulse(v):
            t = float(v)
            self._pulse_progress = t
            boost = math.sin(t * math.pi) * 1.15
            for blob in self._blobs:
                blob.set_boost(boost)
            self.viewport().update()

        def _on_done():
            self._pulse_active = False
            self._pulse_progress = 0.0
            for blob in self._blobs:
                blob.set_boost(0.0)
            self.viewport().update()

        anim.valueChanged.connect(_on_pulse)
        anim.finished.connect(_on_done)
        self._pulse_anim = anim
        anim.start()

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        base = QColor(self.canvas_color)
        painter.fillRect(rect, base)
        t = self._phase
        w = max(1.0, rect.width())
        h = max(1.0, rect.height())
        x0 = w * (0.10 + 0.18 * math.sin(t * 0.48))
        y0 = h * (0.08 + 0.14 * math.cos(t * 0.38))
        x1 = w * (0.90 + 0.14 * math.cos(t * 0.42))
        y1 = h * (0.92 + 0.12 * math.sin(t * 0.40))
        grad = QLinearGradient(QPointF(x0, y0), QPointF(x1, y1))
        stops = (0.0, 0.35, 0.68, 1.0)
        alphas = (28, 22, 22, 26)
        for st, col, al in zip(stops, self._colors, alphas):
            c = QColor(col)
            c.setAlpha(al)
            grad.setColorAt(st, c)
        painter.fillRect(rect, QBrush(grad))

    def drawForeground(self, painter: QPainter, rect: QRectF) -> None:
        if not self._pulse_active:
            return
        t = self._pulse_progress
        cx, cy = rect.center().x(), rect.center().y()
        max_r = math.hypot(rect.width(), rect.height()) * 0.66
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        r1 = max_r * t
        fade1 = max(0.0, 1.0 - t)
        ring1 = QColor(self._colors[0])
        ring1.setAlpha(int(145 * fade1 * fade1))
        painter.setPen(QPen(ring1, max(1.5, 18.0 * fade1)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), r1, r1)

        t2 = max(0.0, (t - 0.14) / 0.86)
        if t2 > 0.0:
            r2 = max_r * t2 * 0.92
            fade2 = max(0.0, 1.0 - t2)
            ring2 = QColor(self._colors[1])
            ring2.setAlpha(int(115 * fade2 * fade2))
            painter.setPen(QPen(ring2, max(1.0, 10.0 * fade2)))
            painter.drawEllipse(QPointF(cx, cy), r2, r2)

        wash = QRadialGradient(QPointF(cx, cy), max(1.0, r1))
        wcol = QColor(self._colors[2])
        wcol.setAlpha(int(56 * fade1 * fade1))
        wash.setColorAt(0.0, QColor(0, 0, 0, 0))
        wash.setColorAt(0.78, wcol)
        wash.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(wash))
        painter.drawEllipse(QPointF(cx, cy), r1, r1)
        painter.restore()


# =====================================================================
#  Crisp Vector Icons (UI + Windows Caption Controls + "=" Language Menu)
# =====================================================================
def make_icon(kind: str, size: int = 15, color: str = TEXT) -> QPixmap:
    dpr = 2
    pix = QPixmap(size * dpr, size * dpr)
    pix.fill(Qt.GlobalColor.transparent)
    pix.setDevicePixelRatio(dpr)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    s = float(size)
    c = s / 2
    if kind == "clock":
        p.drawEllipse(QRectF(1.5, 1.5, s - 3, s - 3))
        p.drawLine(QPointF(c, c), QPointF(c, 4.5))
        p.drawLine(QPointF(c, c), QPointF(c + 3, c + 1.5))
    elif kind == "segments":
        p.drawPolygon(QPolygonF([QPointF(c, 1.5), QPointF(s - 1.5, c), QPointF(c, s - 1.5), QPointF(1.5, c)]))
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(c, 5), QPointF(s - 5, c), QPointF(c, s - 5), QPointF(5, c)]))
    elif kind == "bolt":
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([
            QPointF(c + 2, 1), QPointF(3, c + 1), QPointF(c, c + 1),
            QPointF(c - 2, s - 1), QPointF(s - 3, c - 1.5), QPointF(c, c - 1.5),
        ]))
    elif kind == "gear":
        p.drawEllipse(QRectF(s * .23, s * .23, s * .54, s * .54))
        p.drawEllipse(QRectF(s * .4, s * .4, s * .2, s * .2))
        for angle in range(0, 360, 45):
            p.save()
            p.translate(c, c)
            p.rotate(angle)
            p.drawLine(QPointF(0, -s * .33), QPointF(0, -s * .44))
            p.restore()
    elif kind == "pip":
        p.drawRoundedRect(QRectF(1.5, 2.5, s - 3.0, s - 5.0), 2.5, 2.5)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(c + 0.5, c, s - c - 3.0, s - c - 4.0), 1.5, 1.5)
    elif kind == "send":
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(2, 2), QPointF(s - 1.5, c), QPointF(2, s - 2), QPointF(4.5, c)]))
    elif kind == "menu_eq":
        # Two crisp horizontal lines ("=") like Gemini's top-right menu icon
        pen.setWidthF(1.4)
        p.setPen(pen)
        p.drawLine(QPointF(2.5, c - 2.3), QPointF(s - 2.5, c - 2.3))
        p.drawLine(QPointF(2.5, c + 2.3), QPointF(s - 2.5, c + 2.3))
    elif kind == "win_min":
        pen.setWidthF(1.2)
        p.setPen(pen)
        p.drawLine(QPointF(3.0, c), QPointF(s - 3.0, c))
    elif kind == "win_max":
        pen.setWidthF(1.2)
        p.setPen(pen)
        p.drawRoundedRect(QRectF(3.0, 3.0, s - 6.0, s - 6.0), 1.5, 1.5)
    elif kind == "win_restore":
        pen.setWidthF(1.2)
        p.setPen(pen)
        p.drawRoundedRect(QRectF(2.5, 4.5, s - 7.5, s - 7.5), 1.2, 1.2)
        p.drawLine(QPointF(5.0, 2.5), QPointF(s - 2.5, 2.5))
        p.drawLine(QPointF(s - 2.5, 2.5), QPointF(s - 2.5, s - 5.0))
    elif kind == "win_close":
        pen.setWidthF(1.25)
        p.setPen(pen)
        p.drawLine(QPointF(3.2, 3.2), QPointF(s - 3.2, s - 3.2))
        p.drawLine(QPointF(s - 3.2, 3.2), QPointF(3.2, s - 3.2))
    p.end()
    return pix


# =====================================================================
#  Gemini-style Minimal Top Bar (Oculus  |  =  ─  □  ×)
# =====================================================================
class TitleBar(QFrame):
    language_changed = pyqtSignal(str)
    animation_test_requested = pyqtSignal(str)

    def __init__(self, parent: QWidget, lang: str = "en") -> None:
        super().__init__(parent)
        self.setObjectName("TitleBar")
        self.setFixedHeight(40)
        self.lang = lang
        self._drag_offset: QPoint | None = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 0, 0)
        lay.setSpacing(0)

        brand_group = QWidget(self)
        brand_group.setObjectName("TitleBrandGroup")
        brand_group.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        brand_layout = QHBoxLayout(brand_group)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(7)
        self.brand_icon = QLabel()
        self.brand_icon.setObjectName("TitleBrandIcon")
        self.brand_icon.setFixedSize(20, 20)
        self.brand_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_icon = load_app_icon()
        if not title_icon.isNull():
            self.brand_icon.setPixmap(title_icon.pixmap(QSize(20, 20)))
        brand_layout.addWidget(self.brand_icon)

        self.brand_label = QLabel(APP_NAME)
        self.brand_label.setObjectName("TitleBrand")
        brand_layout.addWidget(self.brand_label)
        lay.addWidget(brand_group)
        lay.addStretch(1)

        # "=" Language switcher button (EN / RU)
        self.lang_btn = _interactive(QPushButton())
        self.lang_btn.setObjectName("TitleMenuBtn")
        self.lang_btn.setFixedSize(46, 40)
        self.lang_btn.setIcon(QIcon(make_icon("menu_eq", 15, "#E5E7EB")))
        self.lang_btn.setIconSize(QSize(15, 15))
        self.lang_btn.clicked.connect(self._open_language_menu)
        lay.addWidget(self.lang_btn)

        # Native Windows-style caption buttons
        self.btn_min = _interactive(QPushButton())
        self.btn_min.setObjectName("WinCaptionBtn")
        self.btn_min.setFixedSize(46, 40)
        self.btn_min.setIcon(QIcon(make_icon("win_min", 14, "#E5E7EB")))
        self.btn_min.setIconSize(QSize(14, 14))
        self.btn_min.clicked.connect(parent.showMinimized)

        self.btn_max = _interactive(QPushButton())
        self.btn_max.setObjectName("WinCaptionBtn")
        self.btn_max.setFixedSize(46, 40)
        self.btn_max.setIcon(QIcon(make_icon("win_max", 14, "#E5E7EB")))
        self.btn_max.setIconSize(QSize(14, 14))
        self.btn_max.clicked.connect(self._toggle_maximize)

        self.btn_close = _interactive(QPushButton())
        self.btn_close.setObjectName("WinCloseBtn")
        self.btn_close.setFixedSize(46, 40)
        self.btn_close.setIcon(QIcon(make_icon("win_close", 14, "#E5E7EB")))
        self.btn_close.setIconSize(QSize(14, 14))
        self.btn_close.clicked.connect(parent.close)

        for btn in (self.btn_min, self.btn_max, self.btn_close):
            lay.addWidget(btn)

        self.retranslate(lang)

    def retranslate(self, lang: str) -> None:
        self.lang = lang
        self.lang_btn.setToolTip(tr(lang, "lang_tooltip"))
        self.lang_btn.setAccessibleName(tr(lang, "lang_tooltip"))
        self.btn_min.setToolTip(tr(lang, "win_min"))
        self.btn_min.setAccessibleName(tr(lang, "win_min"))
        self.btn_close.setToolTip(tr(lang, "win_close"))
        self.btn_close.setAccessibleName(tr(lang, "win_close"))
        self.sync_maximize_icon()

    def sync_maximize_icon(self) -> None:
        maximized = self.window().isMaximized()
        self.btn_max.setIcon(QIcon(make_icon("win_restore" if maximized else "win_max", 14, "#E5E7EB")))
        tip = tr(self.lang, "win_restore" if maximized else "win_max")
        self.btn_max.setToolTip(tip)
        self.btn_max.setAccessibleName(tip)

    def _open_language_menu(self) -> None:
        menu = QMenu(self)
        menu.setCursor(Qt.CursorShape.PointingHandCursor)

        act_en = QAction("EN  ·  English", menu)
        act_en.setCheckable(True)
        act_en.setChecked(self.lang == "en")
        act_en.triggered.connect(lambda: self.language_changed.emit("en"))

        act_ru = QAction("RU  ·  Русский", menu)
        act_ru.setCheckable(True)
        act_ru.setChecked(self.lang == "ru")
        act_ru.triggered.connect(lambda: self.language_changed.emit("ru"))

        menu.addAction(act_en)
        menu.addAction(act_ru)
        menu.addSeparator()

        anim_menu = menu.addMenu(tr(self.lang, "menu_test_anim"))
        anim_menu.setCursor(Qt.CursorShape.PointingHandCursor)
        for key, label, fname in (
            ("gemini", "Gemini", "gemini-source.png"),
            ("qwen", "Qwen", "qwen-source.png"),
            ("deepseek", "DeepSeek", "deepseek-source.png"),
            ("claude", "Claude", "claude-source.png"),
        ):
            act = QAction(QIcon(str(BRAND_DIR / fname)), label, anim_menu)
            act.triggered.connect(lambda _checked=False, p=key: self.animation_test_requested.emit(p))
            anim_menu.addAction(act)
        anim_menu.addSeparator()
        act_reset = QAction(tr(self.lang, "menu_test_neutral"), anim_menu)
        act_reset.triggered.connect(lambda _checked=False: self.animation_test_requested.emit("neutral"))
        anim_menu.addAction(act_reset)

        pos = self.lang_btn.mapToGlobal(QPoint(0, self.lang_btn.height() + 4))
        menu.exec(pos)

    def _toggle_maximize(self) -> None:
        win = self.window()
        if win.isMaximized():
            win.showNormal()
        else:
            win.showMaximized()
        self.sync_maximize_icon()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._toggle_maximize()
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            win = self.window()
            handle = win.windowHandle()
            if handle is not None and hasattr(handle, "startSystemMove") and handle.startSystemMove():
                event.accept()
                return
            self._drag_offset = event.globalPosition().toPoint() - win.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            win = self.window()
            if win.isMaximized():
                win.showNormal()
                self.sync_maximize_icon()
            win.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class StatusItem(QFrame):
    def __init__(self, icon: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusItem")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(11, 6, 13, 6)
        lay.setSpacing(7)
        ic = QLabel()
        ic.setPixmap(make_icon(icon))
        self.label = QLabel()
        lay.addWidget(ic)
        lay.addWidget(self.label)

    def setText(self, text: str) -> None:
        self.label.setText(text)


# =====================================================================
#  Live Video Preview
# =====================================================================
class VideoView(QWidget):
    RADIUS = 20
    MARGIN = 12

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(QSize(400, 225))
        self._image: QImage | None = None
        self._pixmap: QPixmap | None = None
        self._live = False
        self._fps: float | None = None
        self.placeholder = tr("en", "video_placeholder")

    def set_frame(self, image: QImage) -> None:
        self._image, self._pixmap = image, None
        self.update()

    def set_live(self, live: bool) -> None:
        self._live = live
        if not live:
            self._image, self._pixmap, self._fps = None, None, None
        self.update()

    def set_capture_fps(self, fps: float | None) -> None:
        self._fps = fps
        self.update()

    def resizeEvent(self, event) -> None:
        self._pixmap = None
        super().resizeEvent(event)

    def _scaled(self) -> QPixmap:
        if self._pixmap is None:
            dpr = self.devicePixelRatioF()
            target = self._image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            img = self._image.scaled(
                target * dpr,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._pixmap = QPixmap.fromImage(img)
            self._pixmap.setDevicePixelRatio(dpr)
        return self._pixmap

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.RADIUS, self.RADIUS)
        p.fillPath(path, QColor(12, 14, 20, 162))
        video = QRectF(self.rect())
        p.save()
        p.setClipPath(path)
        if self._image is not None and not self._image.isNull():
            pix = self._scaled()
            size = pix.deviceIndependentSize()
            video = QRectF(
                (self.width() - size.width()) / 2,
                (self.height() - size.height()) / 2,
                size.width(),
                size.height(),
            )
            p.drawPixmap(video, pix, QRectF(pix.rect()))
        else:
            f = QFont(self.font())
            f.setPixelSize(max(14, self.font().pixelSize()))
            p.setFont(f)
            p.setPen(QColor(210, 218, 232, 155))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.placeholder)
        if self._live:
            self._badge(p, video, "● LIVE", top_left=True)
            if self._fps is not None:
                self._badge(p, video, f"{self._fps:.1f} FPS", top_left=False)
        p.restore()
        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.drawPath(path)

    def _badge(self, p: QPainter, video: QRectF, text: str, top_left: bool) -> None:
        f = QFont(self.font())
        f.setBold(True)
        f.setPixelSize(12)
        p.setFont(f)
        w, h, m = p.fontMetrics().horizontalAdvance(text) + 22, 26, self.MARGIN
        rect = (
            QRectF(video.left() + m, video.top() + m, w, h)
            if top_left
            else QRectF(video.right() - m - w, video.bottom() - m - h, w, h)
        )
        p.setPen(QPen(QColor(255, 255, 255, 32), 1))
        p.setBrush(QColor(10, 12, 18, 185))
        p.drawRoundedRect(rect, 9, 9)
        p.setPen(QColor(TEXT))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


# =====================================================================
#  Assistant Chat Panel
# =====================================================================
class ChatPanel(QFrame):
    message_sent = pyqtSignal(str)
    cancel_requested = pyqtSignal()

    def __init__(self, model_text: str, lang: str = "en", parent=None) -> None:
        super().__init__(parent)
        self.lang = lang
        self.setObjectName("ChatPanel")
        self.setMinimumWidth(310)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        self.title_label = QLabel(tr(lang, "chat_title"))
        self.title_label.setObjectName("ChatTitle")
        self.cancel_button = _interactive(QPushButton(tr(lang, "btn_cancel")))
        self.cancel_button.setObjectName("GhostButton")
        self.cancel_button.setToolTip(tr(lang, "btn_cancel_tip"))
        self.cancel_button.hide()
        self.cancel_button.clicked.connect(self.cancel_requested.emit)
        self.model_label = QLabel(model_text)
        self.model_label.setObjectName("ChatModel")
        self.model_label.setWordWrap(True)
        header = QHBoxLayout()
        header.addWidget(self.title_label)
        header.addStretch()
        header.addWidget(self.cancel_button)
        lay.addLayout(header)
        lay.addWidget(self.model_label)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("ChatScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list = QWidget()
        self.list.setObjectName("ChatList")
        self.list_layout = QVBoxLayout(self.list)
        self.list_layout.setContentsMargins(0, 4, 4, 4)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch(1)
        self.scroll.setWidget(self.list)
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _lo, hi: self.scroll.verticalScrollBar().setValue(hi)
        )
        lay.addWidget(self.scroll, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.input = QLineEdit()
        self.input.setObjectName("ChatInput")
        self.input.setPlaceholderText(tr(lang, "chat_placeholder"))
        self.input.returnPressed.connect(self._send)
        self.send_button = _interactive(QPushButton())
        self.send_button.setIcon(QIcon(make_icon("send", 16, "#0A0B0F")))
        self.send_button.setObjectName("SendButton")
        self.send_button.setFixedSize(42, 42)
        self.send_button.setToolTip(tr(lang, "btn_send_tip"))
        self.send_button.setAccessibleName(tr(lang, "btn_send_tip"))
        self.send_button.clicked.connect(self._send)
        row.addWidget(self.input, 1)
        row.addWidget(self.send_button)
        lay.addLayout(row)
        self._bubbles: list[QLabel] = []
        self._mirrors: list[object] = []

    def retranslate(self, lang: str) -> None:
        self.lang = lang
        self.title_label.setText(tr(lang, "chat_title"))
        self.cancel_button.setText(tr(lang, "btn_cancel"))
        self.cancel_button.setToolTip(tr(lang, "btn_cancel_tip"))
        self.input.setPlaceholderText(tr(lang, "chat_placeholder"))
        self.send_button.setToolTip(tr(lang, "btn_send_tip"))

    def _send(self) -> None:
        text = self.input.text().strip()
        if not self.send_button.isEnabled():
            return
        if text:
            self.input.clear()
            self.message_sent.emit(text)

    def add_message(self, text: str, from_user: bool, pending: bool = False, alert: str = "") -> QLabel:
        text = text if isinstance(text, str) and text.strip() else tr(self.lang, "msg_no_reply")
        bubble = QLabel(text)
        bubble.setObjectName("UserBubble" if from_user else "AgentBubble")
        bubble.setProperty("pending", pending)
        if alert:
            bubble.setProperty("alert", alert)
        bubble.setWordWrap(True)
        bubble.setTextFormat(Qt.TextFormat.PlainText)
        bubble.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bubble.setMaximumWidth(self._bubble_width())
        bubble.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Minimum)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if from_user:
            row.addStretch(1)
        row.addWidget(bubble)
        if not from_user:
            row.addStretch(1)
        self.list_layout.addLayout(row)
        self._bubbles.append(bubble)
        if len(self._bubbles) > 160:
            old = self._bubbles.pop(0)
            item = self.list_layout.takeAt(1)
            if item is not None and item.layout() is not None:
                while item.layout().count():
                    child = item.layout().takeAt(0)
                    if child.widget():
                        child.widget().deleteLater()
            else:
                old.deleteLater()
        for mirror in list(self._mirrors):
            try:
                mirror.sync_add(bubble, text, from_user, pending, alert)
            except Exception:
                pass
        return bubble

    def update_bubble(self, bubble: QLabel, text: str, lang: str = "en") -> None:
        self.update_message(bubble, text, lang)
        for mirror in list(self._mirrors):
            try:
                mirror.sync_update(bubble, bubble.text())
            except Exception:
                pass

    @staticmethod
    def update_message(bubble: QLabel, text: str, lang: str = "en") -> None:
        text = text if isinstance(text, str) and text.strip() else tr(lang, "msg_empty")
        bubble.setText(text)
        bubble.setProperty("pending", False)
        bubble.style().unpolish(bubble)
        bubble.style().polish(bubble)

    def _bubble_width(self) -> int:
        return max(190, int(self.scroll.viewport().width() * 0.85))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        w = self._bubble_width()
        for b in self._bubbles:
            b.setMaximumWidth(w)



# =====================================================================
#  Spotify-style Floating Mini Chat Widget (Always on Top)
# =====================================================================
class MiniChatWidget(QWidget):
    message_sent = pyqtSignal(str)
    expand_requested = pyqtSignal()

    def __init__(self, chat_panel: ChatPanel, lang: str = "en", parent=None) -> None:
        super().__init__(parent)
        self.lang = lang
        self._chat_panel = chat_panel
        self._drag_offset: QPoint | None = None
        self._bubble_map: dict[int, QLabel] = {}

        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(f"{APP_NAME} Mini")
        app_icon = load_app_icon()
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)
        self.setMinimumSize(300, 320)
        self.resize(360, 440)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        self.card = QFrame()
        self.card.setObjectName("MiniCard")
        outer.addWidget(self.card)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(0, 0, 0, 12)
        lay.setSpacing(8)

        # Draggable mini header
        self.header = QFrame()
        self.header.setObjectName("MiniHeader")
        self.header.setFixedHeight(42)
        hlay = QHBoxLayout(self.header)
        hlay.setContentsMargins(14, 0, 10, 0)
        hlay.setSpacing(8)

        logo = QLabel()
        logo.setFixedSize(20, 20)
        if not app_icon.isNull():
            logo.setPixmap(app_icon.pixmap(QSize(20, 20)))
        hlay.addWidget(logo)

        self.title_lbl = QLabel(APP_NAME)
        self.title_lbl.setObjectName("MiniTitle")
        hlay.addWidget(self.title_lbl)
        hlay.addStretch(1)

        self.btn_expand = _interactive(QPushButton("↗"))
        self.btn_expand.setObjectName("MiniIconBtn")
        self.btn_expand.setFixedSize(26, 26)
        self.btn_expand.clicked.connect(self.expand_requested.emit)
        hlay.addWidget(self.btn_expand)

        self.btn_close = _interactive(QPushButton("×"))
        self.btn_close.setObjectName("MiniIconBtn")
        self.btn_close.setFixedSize(26, 26)
        self.btn_close.clicked.connect(self.hide)
        hlay.addWidget(self.btn_close)
        lay.addWidget(self.header)

        # Scrollable live message stream
        self.scroll = QScrollArea()
        self.scroll.setObjectName("ChatScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list = QWidget()
        self.list.setObjectName("ChatList")
        self.list_layout = QVBoxLayout(self.list)
        self.list_layout.setContentsMargins(12, 4, 12, 4)
        self.list_layout.setSpacing(7)
        self.list_layout.addStretch(1)
        self.scroll.setWidget(self.list)
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _lo, hi: self.scroll.verticalScrollBar().setValue(hi)
        )
        lay.addWidget(self.scroll, 1)

        # Input row
        in_row = QHBoxLayout()
        in_row.setContentsMargins(12, 0, 12, 0)
        in_row.setSpacing(7)
        self.input = QLineEdit()
        self.input.setObjectName("MiniInput")
        self.input.returnPressed.connect(self._send)
        self.send_btn = _interactive(QPushButton())
        self.send_btn.setObjectName("SendButton")
        self.send_btn.setIcon(QIcon(make_icon("send", 14, "#0A0B0F")))
        self.send_btn.setFixedSize(34, 34)
        self.send_btn.clicked.connect(self._send)
        in_row.addWidget(self.input, 1)
        in_row.addWidget(self.send_btn)
        lay.addLayout(in_row)

        self.retranslate(lang)
        self._populate_existing()
        self._position_corner()

    def _position_corner(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.move(avail.x() + avail.width() - self.width() - 24, avail.y() + avail.height() - self.height() - 24)

    def _populate_existing(self) -> None:
        for b in self._chat_panel._bubbles[-30:]:
            from_user = b.objectName() == "UserBubble"
            pending = bool(b.property("pending"))
            alert = str(b.property("alert") or "")
            self.sync_add(b, b.text(), from_user, pending, alert)

    def retranslate(self, lang: str) -> None:
        self.lang = lang
        self.btn_expand.setToolTip(tr(lang, "mini_expand"))
        self.btn_close.setToolTip(tr(lang, "mini_close"))
        self.input.setPlaceholderText(tr(lang, "mini_placeholder"))
        self.send_btn.setToolTip(tr(lang, "btn_send_tip"))

    def sync_add(self, source_bubble: QLabel, text: str, from_user: bool, pending: bool = False, alert: str = "") -> None:
        bubble = QLabel(text)
        bubble.setObjectName("UserBubble" if from_user else "AgentBubble")
        bubble.setProperty("pending", pending)
        if alert:
            bubble.setProperty("alert", alert)
        bubble.setWordWrap(True)
        bubble.setTextFormat(Qt.TextFormat.PlainText)
        bubble.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bubble.setMaximumWidth(max(180, self.width() - 64))
        bubble.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Minimum)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if from_user:
            row.addStretch(1)
        row.addWidget(bubble)
        if not from_user:
            row.addStretch(1)
        self.list_layout.addLayout(row)
        self._bubble_map[id(source_bubble)] = bubble

    def sync_update(self, source_bubble: QLabel, text: str) -> None:
        bubble = self._bubble_map.get(id(source_bubble))
        if bubble is not None:
            bubble.setText(text)
            bubble.setProperty("pending", False)
            bubble.style().unpolish(bubble)
            bubble.style().polish(bubble)

    def _send(self) -> None:
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.message_sent.emit(text)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self.header.geometry().contains(event.position().toPoint()):
                handle = self.windowHandle()
                if handle is not None and hasattr(handle, "startSystemMove") and handle.startSystemMove():
                    event.accept()
                    return
                self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

# =====================================================================
#  Main Window (Windowed by default, native Windows WM_NCHITTEST resize)
# =====================================================================
def ask_permission(parent, title, message, lang="en"):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Icon.Question)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(message)
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    box.setDefaultButton(QMessageBox.StandardButton.No)
    box.button(QMessageBox.StandardButton.Yes).setText(tr(lang, "allow"))
    box.button(QMessageBox.StandardButton.No).setText(tr(lang, "btn_cancel"))
    return QMessageBox.StandardButton(box.exec())


class MainWindow(QWidget):
    context_requested = pyqtSignal()
    emergency = pyqtSignal()
    RESIZE_MARGIN = 7

    def __init__(
        self,
        db: DBManager,
        qwen: QwenVL,
        source: str = "auto",
        monitor: int = 1,
        minutes: int = ANALYZE_MINUTES,
    ) -> None:
        super().__init__()
        self.setObjectName("MainRoot")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
        )
        self.setMouseTracking(True)

        self.db, self.qwen = db, qwen
        self.cfg = load_settings(db.data_dir)
        self.lang = self.cfg.get("language", "en")
        if self.lang not in ("en", "ru"):
            self.lang = "en"
        self.mode = self.cfg.get("mode", "copilot")
        self._session_id = None
        self._final_sessions = []
        self._local_only_final = set()
        self._ending_session = None
        self._deferred_hints = []
        self.task_template = {}
        self.session_goal = ""
        self.fps = DEFAULT_FPS
        self.design = design_values(self.cfg.get("design"))
        self._connected_provider = None
        self._request_clocks = {}
        self._settings_dialog = None
        self._mini_widget: MiniChatWidget | None = None
        self._last_security_title = ''
        self._settings_test_qid = None
        self.source, self.monitor = source, monitor
        self.store = FrameStore()
        self.mouse = MouseTracker()
        self.capture: ScreenCaptureWorker | None = None
        self.recorder: BackgroundRecorder | None = None
        self.analyzer: TaskAnalyzer | None = None
        self.player: TaskPlayer | None = None
        self.session_started: float | None = None
        self.session_elapsed = 0.0
        self.session_keyframes = 0
        self.status_text = tr(self.lang, "status_idle")
        self.analysis_text = ""
        self._pending: dict[int, QLabel] = {}
        self._live_pending = {}
        self._snapshot_pending = False
        self._retiring = []
        self._closing = False
        self._hint_pending = False
        self._hint_signature = None
        self._last_hint = ""
        self._next_hint = 0.0
        self._command = None
        self._last_plan = None
        self._auto_analysis = False

        self.setWindowTitle(APP_NAME)
        app_icon = load_app_icon()
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)

        self.setMinimumSize(840, 540)
        self.background = SplashBackground(self)
        self._build_ui(minutes)
        self.apply_appearance(self.design)

        # Comfortable windowed size (never fullscreen on startup) + generous resize range
        self.resize(1160, 740)
        self._center_on_screen()

        # Pure-Qt6 event filter for smooth 8-edge resizing across all child widgets
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.installEventFilter(self)

        self.chat = ChatEngine(db, qwen, self)
        self.chat.context_provider = self.store.rolling.snapshot
        self.chat.answer_ready.connect(self._on_chat_answer)
        self.chat.start()
        self.live = LiveAssistant(qwen, self)
        self.live.result.connect(self._on_live_result)
        self.live.context_provider = self.store.rolling.snapshot
        self.live.memory_provider = self._build_memory_context
        self.live.mode = self.mode
        self.live.start()
        self.background_live = LiveAssistant(qwen, self)
        self.background_live.result.connect(self._on_live_result)
        self.background_live.context_provider = self.store.rolling.snapshot
        self.background_live.mode = self.mode
        self.background_live.start()
        self.auto_timer = QTimer(self, interval=45000, timeout=self._automatic_analysis)
        self.hint_timer = QTimer(self, interval=5000, timeout=self._automatic_hint)
        self.hint_timer.start()

        if not self.mouse.start():
            log.warning("Mouse tracker unavailable (%s) — using timer and window triggers only", self.mouse.error)
        self.emergency.connect(self.emergency_stop)
        self.hotkey = EmergencyHotkey(self.emergency.emit)
        if not self.hotkey.start():
            log.warning("Global %s unavailable (%s) — works while window is focused", EMERGENCY_HOTKEY_QT, self.hotkey.error)
        shortcut = QShortcut(QKeySequence(EMERGENCY_HOTKEY_QT), self)
        shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        shortcut.activated.connect(self.emergency_stop)

        from config import CONTEXT_HOTKEY_QT
        self.context_requested.connect(self.open_context_chat)
        self.context_hotkey = EmergencyHotkey(self.context_requested.emit, context=True)
        if not self.context_hotkey.start():
            log.warning("Global context shortcut unavailable: %s", self.context_hotkey.error)
        self.context_shortcut = QShortcut(QKeySequence(CONTEXT_HOTKEY_QT), self)
        self.context_shortcut.activated.connect(self.open_context_chat)

        self.toast = QLabel(self)
        self.toast.setObjectName("Toast")
        self.toast.hide()
        self._toast_timer = QTimer(self, singleShot=True, timeout=self.toast.hide)

        self.tick = QTimer(self, interval=1000, timeout=self._refresh_status)
        self.tick.start()
        self._refresh_status()
        self._update_buttons()

        self.chat_panel.add_message(tr(self.lang, "hello"), from_user=False)
        restored = self.db.latest_restorer()
        if restored:
            card = restored["restorer"]
            self.chat_panel.add_message(
                "Checkpoint · "
                + (restored["goal"] or tr(self.lang, "sessions_no_goal"))
                + "\n"
                + card.get("file_line", "")
                + "\n"
                + card.get("problem", "")
                + "\nNext step: "
                + card.get("next_step", ""),
                False,
            )

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = min(self.width(), int(avail.width() * 0.88))
            h = min(self.height(), int(avail.height() * 0.86))
            self.resize(max(self.minimumWidth(), w), max(self.minimumHeight(), h))
            self.move(avail.x() + (avail.width() - self.width()) // 2, avail.y() + (avail.height() - self.height()) // 2)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        _enable_win11_rounded_corners(int(self.winId()))

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if hasattr(self, "title_bar"):
            self.title_bar.sync_maximize_icon()

    # ---------- pure-Qt6 8-edge window resizing (no unsafe ctypes nativeEvent) ----------
    def eventFilter(self, obj, event) -> bool:
        try:
            etype = event.type()
            if etype in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress) and self.isVisible() and not self.isMaximized():
                if isinstance(obj, QWidget) and (obj is self or self.isAncestorOf(obj)):
                    gpos = event.globalPosition().toPoint()
                    local = self.mapFromGlobal(gpos)
                    edges = self._resize_edges(local)
                    if etype == QEvent.Type.MouseMove and not event.buttons():
                        if edges:
                            self._apply_resize_cursor(edges)
                        elif self.cursor().shape() in (
                            Qt.CursorShape.SizeHorCursor,
                            Qt.CursorShape.SizeVerCursor,
                            Qt.CursorShape.SizeFDiagCursor,
                            Qt.CursorShape.SizeBDiagCursor,
                        ):
                            self.unsetCursor()
                    elif etype == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton and edges:
                        handle = self.windowHandle()
                        if handle is not None and hasattr(handle, "startSystemResize"):
                            handle.startSystemResize(edges)
                            return True
        except Exception:
            pass
        return super().eventFilter(obj, event)

    def _apply_resize_cursor(self, edges: Qt.Edge) -> None:
        if edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edges in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeVerCursor)

    # ---------- cross-platform fallback edge resizing (Linux/Wayland) ----------
    def _resize_edges(self, pos: QPoint) -> Qt.Edge:
        edges = Qt.Edge(0)
        if self.isMaximized():
            return edges
        m = self.RESIZE_MARGIN
        if pos.x() <= m:
            edges |= Qt.Edge.LeftEdge
        elif pos.x() >= self.width() - m:
            edges |= Qt.Edge.RightEdge
        if pos.y() <= m:
            edges |= Qt.Edge.TopEdge
        elif pos.y() >= self.height() - m:
            edges |= Qt.Edge.BottomEdge
        return edges

    def mouseMoveEvent(self, event) -> None:
        edges = self._resize_edges(event.position().toPoint())
        if edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edges in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            edges = self._resize_edges(event.position().toPoint())
            if edges:
                handle = self.windowHandle()
                if handle is not None and hasattr(handle, "startSystemResize"):
                    handle.startSystemResize(edges)
                    event.accept()
                    return
        super().mousePressEvent(event)

    # ---------- language switching (EN / RU) ----------
    def set_language(self, lang: str) -> None:
        if lang not in ("en", "ru") or lang == self.lang:
            return
        self.lang = lang
        self.cfg["language"] = lang
        try:
            save_settings(self.db.data_dir, self.cfg)
        except OSError:
            pass
        self._apply_language()

    def simulate_provider_connection(self, provider: str) -> None:
        """Preview the smooth ambient color shift and luminous pulse for any AI model."""
        if provider == "neutral" or provider not in PROVIDER_THEMES:
            self._connected_provider = None
            eff = self._effective_appearance()
            apply_theme(QApplication.instance(), eff)
            self.background.set_design(eff, animate=True)
            self.show_toast(tr(self.lang, "toast_anim_neutral"))
            return
        self._connected_provider = provider
        theme = PROVIDER_THEMES[provider]
        eff = self._effective_appearance()
        apply_theme(QApplication.instance(), eff)
        self.background.set_design(
            eff,
            secondary_color=theme.get("glow_secondary"),
            tertiary_color=theme.get("glow_tertiary"),
            quaternary_color=theme.get("glow_quaternary"),
            animate=True,
        )
        self.background.pulse()
        self.show_toast(tr(self.lang, "toast_anim_preview", label=theme["label"]))

    def _apply_language(self) -> None:
        L = self.lang
        self.title_bar.retranslate(L)
        self.chat_panel.retranslate(L)
        if not self.capture:
            self.video.placeholder = tr(L, "video_placeholder")
            self.status_text = tr(L, "status_idle")
            self.auto_label.setText(tr(L, "auto_idle"))
        self.btn_start.setText(tr(L, "btn_start"))
        self.btn_stop.setText(tr(L, "btn_stop"))
        self.btn_stop.setToolTip(tr(L, "btn_stop_tip"))
        self.goal_button.setText(tr(L, "btn_edit_goal") if self.session_goal else tr(L, "btn_add_goal"))
        self.goal_button.setToolTip(self.session_goal or tr(L, "btn_goal_tip"))
        self.settings_button.setToolTip(tr(L, "btn_settings_tip"))
        self.mini_button.setToolTip(tr(L, "btn_mini_tip"))
        if self._mini_widget is not None:
            self._mini_widget.retranslate(L)
        self.sessions_button.setText(tr(L, "btn_sessions"))
        self.hints_enabled.setText(tr(L, "chk_hints"))
        self.on_top.setText(tr(L, "chk_on_top"))
        self.plan_mode.setText(tr(L, "chk_plan"))
        self.allow_terminal.setText(tr(L, "chk_terminal"))
        self.allow_terminal.setToolTip(tr(L, "chk_terminal_tip"))
        self._refresh_status()
        self.video.update()

    # ---------- UI construction ----------
    def _build_ui(self, minutes: int) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.title_bar = TitleBar(self, lang=self.lang)
        self.title_bar.language_changed.connect(self.set_language)
        self.title_bar.animation_test_requested.connect(self.simulate_provider_connection)
        outer.addWidget(self.title_bar)

        self.content_container = QWidget()
        self.content_layout = QHBoxLayout(self.content_container)
        self.content_layout.setContentsMargins(20, 16, 20, 20)
        self.content_layout.setSpacing(18)
        outer.addWidget(self.content_container, 1)

        self.workspace_layout = QVBoxLayout()
        left = self.workspace_layout
        left.setSpacing(12)

        self.video = VideoView()
        self.video.placeholder = tr(self.lang, "video_placeholder")
        left.addWidget(self.video, 1)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.st_time, self.st_analyzed, self.st_state = (StatusItem(k) for k in ("clock", "segments", "bolt"))
        for item in (self.st_time, self.st_analyzed, self.st_state):
            status_row.addWidget(item)
        status_row.addStretch()
        left.addLayout(status_row)

        bar = QFrame()
        bar.setObjectName("ControlBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 10, 12, 10)
        bl.setSpacing(10)

        self.btn_start = _interactive(QPushButton(tr(self.lang, "btn_start")))
        self.btn_start.setObjectName("PrimaryButton")
        self.btn_start.clicked.connect(self.start_recording)

        self.btn_stop = _interactive(QPushButton(tr(self.lang, "btn_stop")))
        self.btn_stop.setObjectName("StopButton")
        self.btn_stop.clicked.connect(lambda _=False: self.stop_all())
        self.btn_stop.setToolTip(tr(self.lang, "btn_stop_tip"))

        self.goal_button = _interactive(QPushButton(tr(self.lang, "btn_add_goal")))
        self.goal_button.setObjectName("GoalButton")
        self.goal_button.setToolTip(tr(self.lang, "btn_goal_tip"))
        self.goal_button.clicked.connect(self.edit_session_goal)

        self.settings_button = _interactive(QPushButton())
        self.settings_button.setObjectName("SettingsButton")
        self.settings_button.setAccessibleName("Settings")
        self.settings_button.setIcon(QIcon(make_icon("gear", 20)))
        self.settings_button.setIconSize(QSize(20, 20))
        self.settings_button.setFixedSize(42, 42)
        self.settings_button.setToolTip(tr(self.lang, "btn_settings_tip"))
        self.settings_button.clicked.connect(self.configure_qwen)

        self.mini_button = _interactive(QPushButton())
        self.mini_button.setObjectName("SettingsButton")
        self.mini_button.setAccessibleName(tr(self.lang, "btn_mini_widget"))
        self.mini_button.setIcon(QIcon(make_icon("pip", 20)))
        self.mini_button.setIconSize(QSize(20, 20))
        self.mini_button.setFixedSize(42, 42)
        self.mini_button.setToolTip(tr(self.lang, "btn_mini_tip"))
        self.mini_button.clicked.connect(self.toggle_mini_widget)

        for w in (self.btn_start, self.btn_stop, self.goal_button):
            bl.addWidget(w)
        bl.addStretch()
        bl.addWidget(self.mini_button)
        bl.addWidget(self.settings_button)
        left.addWidget(bar)

        # Hidden analysis helpers kept for internal automation
        self.btn_analyze = QPushButton(self)
        self.btn_analyze.hide()
        self.minutes = QSpinBox(self)
        self.minutes.setRange(1, 1440)
        self.minutes.setValue(minutes)
        self.minutes.hide()
        self.btn_analyze.clicked.connect(self.start_analysis)

        tools = QHBoxLayout()
        tools.setSpacing(12)
        self.sessions_button = _interactive(QPushButton(tr(self.lang, "btn_sessions")))
        self.sessions_button.setObjectName("GhostButton")
        self.sessions_button.clicked.connect(self.view_sessions)
        self.hints_enabled = _interactive(QCheckBox(tr(self.lang, "chk_hints")))
        self.hints_enabled.setChecked(True)
        self.on_top = _interactive(QCheckBox(tr(self.lang, "chk_on_top")))
        self.on_top.toggled.connect(self.set_on_top)
        tools.addWidget(self.sessions_button)
        tools.addWidget(self.hints_enabled)
        tools.addWidget(self.on_top)
        tools.addStretch()
        left.addLayout(tools)

        self.auto_label = QLabel(self)
        self.auto_label.hide()

        self.chat_panel = ChatPanel(self.qwen.describe(), lang=self.lang)
        self.plan_mode = _interactive(QCheckBox(tr(self.lang, "chk_plan")))
        self.allow_terminal = _interactive(QCheckBox(tr(self.lang, "chk_terminal")))
        self.allow_terminal.setToolTip(tr(self.lang, "chk_terminal_tip"))
        self.chat_panel.layout().insertWidget(2, self.plan_mode)
        self.chat_panel.layout().insertWidget(3, self.allow_terminal)
        self.chat_panel.message_sent.connect(self._on_user_message)
        self.chat_panel.cancel_requested.connect(self.cancel_requests)

        self.content_layout.addLayout(left, 7)
        self.content_layout.addWidget(self.chat_panel, 3)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "background"):
            self.background.setGeometry(self.rect())
            self.background.lower()
        if getattr(self, "_settings_dialog", None) is not None and self._settings_dialog.isVisible():
            self._settings_dialog.setGeometry(self.rect())
            self._settings_dialog.raise_()
        self._place_toast()

    # ---------- status ----------
    def _refresh_status(self) -> None:
        elapsed = self.session_elapsed
        if self.session_started is not None:
            elapsed = time.monotonic() - self.session_started
        h, rem = divmod(int(elapsed), 3600)
        m, s = divmod(rem, 60)
        n = self.db.summaries_count()
        state = self.status_text + (f" · {self.analysis_text}" if self.analysis_text else "")
        self.st_time.setText(f"{h:02d}:{m:02d}:{s:02d}")
        seg_word = tr(self.lang, "seg_one" if n == 1 else "seg_many")
        self.st_analyzed.setText(f"{n} {seg_word}")
        self.st_state.setText(state)
        self.st_time.setToolTip(tr(self.lang, "keyframes_tip", n=self.session_keyframes))
        self._refresh_requests()

    def _set_status(self, text: str) -> None:
        self.status_text = text
        self._refresh_status()

    def _update_buttons(self) -> None:
        recording = self.capture is not None
        self.goal_button.setEnabled(not recording)
        self.btn_start.setEnabled(not recording and not self._retiring and not self._closing)
        self.btn_stop.setEnabled(
            recording
            or self.player is not None
            or self.analyzer is not None
            or self._command is not None
            or bool(self._live_pending)
            or self._hint_pending
            or bool(self._pending)
            or self._snapshot_pending
        )
        analyzing = self.analyzer is not None
        self.btn_analyze.setEnabled(not analyzing)
        self.minutes.setEnabled(not analyzing)
        busy = bool(self._pending or self._live_pending or self._snapshot_pending)
        self.chat_panel.send_button.setEnabled(not busy)
        self.chat_panel.cancel_button.setVisible(busy)

    def show_toast(self, text: str, danger: bool = False, ms: int = 4500) -> None:
        self.toast.setText(text)
        self.toast.setProperty("kind", "danger" if danger else "info")
        self.toast.style().unpolish(self.toast)
        self.toast.style().polish(self.toast)
        self.toast.adjustSize()
        self._place_toast()
        self.toast.show()
        self.toast.raise_()
        self._toast_timer.start(ms)

    def _place_toast(self) -> None:
        if hasattr(self, "toast"):
            self.toast.setMaximumWidth(int(self.video.width() * 0.9))
            self.toast.adjustSize()
            g = self.video.mapTo(self, QPoint(0, 0))
            self.toast.move(g.x() + (self.video.width() - self.toast.width()) // 2, g.y() + 42)

    # ---------- recording ----------
    def start_recording(self) -> None:
        if self.capture is not None or self._retiring:
            return
        goal = self.session_goal.strip()
        if self.qwen.available and not self.qwen.offline:
            answer = ask_permission(
                self,
                "Allow Screen Analysis" if self.lang == "en" else "Разрешить анализ экрана",
                "While recording, permitted screenshots and window metadata will be sent to:\n"
                + self.qwen.url
                + "\n\nAfter Stop, recorded frames are analyzed for your session report. "
                "Press Ctrl+Shift+Q to stop immediately without sending new API requests. Continue?",
                lang=self.lang,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._session_id = self.db.start_session({**self.task_template, "goal": goal}, self.mode if goal else "copilot")
        self.store.rolling.clear()
        self.live.session_goal = json.dumps({**self.task_template, "goal": goal}, ensure_ascii=False)
        self.live.mode = self.mode if goal else "copilot"
        self.live.session_has_goal = bool(goal)
        self.live.observations.clear()
        self.live._observation_cache.clear()
        self.live.history.clear()
        self.live.goal = self.live.last_action = ""
        self.live._finding_last.clear()
        self.background_live.cancel_all()
        self.background_live.session_goal = self.live.session_goal
        self.background_live.session_has_goal = self.live.session_has_goal
        self.background_live.mode = self.live.mode
        self.background_live.observations.clear()
        self.background_live._observation_cache.clear()
        self.background_live._finding_last.clear()
        self._deferred_hints.clear()
        self._hint_signature = None
        self._next_hint = time.monotonic() + 8
        self.auto_timer.start()
        self.capture = ScreenCaptureWorker(self.store, self.source, self.monitor, self.fps, self)
        self.capture.privacy = PrivacyGuard(self.cfg)
        self.capture.input_tracker = self.mouse
        self.capture.privacy_changed.connect(self._on_privacy_changed)
        self.capture.frame_ready.connect(self._on_frame)
        self.capture.fps_measured.connect(self._on_capture_fps)
        self.capture.backend_selected.connect(self._on_backend)
        self.capture.error.connect(self._on_capture_error)
        self.capture.finished.connect(self._on_capture_finished)
        self.recorder = BackgroundRecorder(self.store, self.db, self.mouse, self)
        self.recorder.keyframe_saved.connect(self._on_keyframe)
        self.recorder.error.connect(lambda msg: self.show_toast(msg, danger=True))
        self.session_started, self.session_keyframes = time.monotonic(), 0
        self.video.placeholder = tr(self.lang, "video_starting")
        self.video.set_live(True)
        self._set_status(tr(self.lang, "status_starting"))
        self.capture.start()
        self.recorder.start()
        self._update_buttons()

    def stop_recording(self, status: str | None = None) -> None:
        if not isinstance(status, str):
            status = tr(self.lang, "status_stopped")
        self.auto_timer.stop()
        capture, recorder = self.capture, self.recorder
        if capture is not None and self._session_id:
            self._ending_session = self._session_id
            self._session_id = None
            self.live.cancel_all()
            self.background_live.cancel_all()
            self._hint_pending = False
            self._deferred_hints.clear()
            for bubble in self._live_pending.values():
                self.chat_panel.update_bubble(bubble, tr(self.lang, "msg_cancelled"), self.lang)
            self._live_pending.clear()
        self.capture = self.recorder = None
        for worker in (capture, recorder):
            if worker is not None:
                self._retiring.append(worker)
                worker.finished.connect(self._reap_workers)
                worker.request_stop()
        if self.session_started is not None:
            self.session_elapsed = time.monotonic() - self.session_started
        self.session_started = None
        self.video.placeholder = tr(self.lang, "video_placeholder")
        self.video.set_live(False)
        self._set_status(status)
        self._update_buttons()

    def _reap_workers(self):
        remaining = []
        for worker in self._retiring:
            if worker.isRunning():
                remaining.append(worker)
            else:
                worker.deleteLater()
        self._retiring = remaining
        if not remaining and self._ending_session:
            sid, self._ending_session = self._ending_session, None
            self.db.end_session(sid)
            self._final_sessions.append(sid)
            self._start_next_final()
        self._update_buttons()

    def stop_all(self, finalize=True):
        if not finalize:
            self._local_only_final.update(self._final_sessions)
            if self._session_id:
                self._local_only_final.add(self._session_id)
            if self._ending_session:
                self._local_only_final.add(self._ending_session)
        self.auto_timer.stop()
        self.live.cancel_all()
        self.background_live.cancel_all()
        self._hint_pending = False
        self._snapshot_pending = False
        self._last_plan = None
        for bubble in self._live_pending.values():
            self.chat_panel.update_bubble(bubble, tr(self.lang, "msg_cancelled"), self.lang)
        self._live_pending.clear()
        self.chat.cancel_all()
        for bubble in self._pending.values():
            self.chat_panel.update_bubble(bubble, tr(self.lang, "btn_cancel"), self.lang)
        self._pending.clear()
        if self.analyzer is not None:
            self.analyzer.abort()
        if self.player is not None:
            self.player.abort()
        if self._command is not None:
            self._command.abort()
        self.stop_recording()

    def _on_frame(self, image):
        if self.sender() is self.capture:
            self.video.set_frame(image)

    def _on_capture_fps(self, fps):
        if self.sender() is self.capture:
            self.video.set_capture_fps(fps)

    def _on_privacy_changed(self, paused):
        if self.sender() is self.capture:
            self._set_status(tr(self.lang, "status_privacy_paused" if paused else "status_recording"))
            self.auto_label.setText(tr(self.lang, "privacy_paused" if paused else "privacy_resumed"))

    def _on_backend(self, name: str) -> None:
        if self.sender() is self.capture:
            self._set_status(tr(self.lang, "status_recording"))
            self.st_state.setToolTip(f"Backend: {name}")
            self.show_toast(tr(self.lang, "toast_recording", name=name))

    def _on_capture_error(self, message: str) -> None:
        if self.sender() is self.capture:
            log.error("Capture error: %s", message)
            self.stop_recording(tr(self.lang, "status_capture_error"))
            QMessageBox.warning(self, "Screen Capture", message)

    def _on_capture_finished(self) -> None:
        if self.capture is not None and self.sender() is self.capture:
            self.stop_recording()

    def _on_keyframe(self, total: int, reason: str) -> None:
        self.session_keyframes = total

    # ---------- analysis ----------
    def _automatic_analysis(self):
        if self.mode == "zen":
            return
        if self.capture is not None and self.analyzer is None:
            self._auto_analysis = True
            self.start_analysis()

    def start_analysis(self) -> None:
        if self.analyzer is not None:
            return
        self.analyzer = TaskAnalyzer(self.db, self.qwen, self.minutes.value(), self)
        if self._auto_analysis:
            self.analyzer.max_segments = 2
        self.analyzer.progress.connect(self._on_analysis_progress)
        self.analyzer.segment_done.connect(self._on_segment)
        self.analyzer.finished_ok.connect(self._on_analysis_done)
        self.analyzer.failed.connect(lambda msg: self._on_analysis_done(msg, error=True))
        self.analyzer.finished.connect(self._on_analysis_thread_finished)
        self.analysis_text = "analyzing…" if self.lang == "en" else "анализ…"
        self._update_buttons()
        self._refresh_status()
        self.analyzer.start()

    def _on_analysis_progress(self, done: int, total: int) -> None:
        self.analysis_text = f"{done}/{total}"
        self._refresh_status()

    def _on_analysis_done(self, message: str, error: bool = False) -> None:
        if error or not self._auto_analysis:
            self.show_toast(message, danger=error)
            self.chat_panel.add_message(message, from_user=False)

    def _on_segment(self, _total, description):
        self._refresh_status()
        self.auto_label.setText(description[:220])

    def _on_analysis_thread_finished(self) -> None:
        old = self.analyzer
        self.analyzer = None
        if old is not None:
            if old.final and old.session_id:
                session = self.db.session(old.session_id)
                if session and not session.get("report"):
                    from session_report import build_report
                    markdown, card = build_report(session, self.db.observations(old.session_id))
                    self.db.save_report(old.session_id, markdown, card)
            old.deleteLater()
        self._auto_analysis = False
        self.analysis_text = ""
        self._start_next_final()
        self._update_buttons()
        self._refresh_status()

    # ---------- chat ----------
    def _on_user_message(self, text: str) -> None:
        if self._pending or self._live_pending or self._snapshot_pending:
            self.show_toast(tr(self.lang, "toast_busy"))
            return
        self.background_live.cancel_all()
        self._hint_pending = False
        if self.analyzer is not None and self._auto_analysis:
            self.analyzer.abort()
        self.chat_panel.add_message(text, from_user=True)
        if _is_short_greeting(text):
            self.chat_panel.add_message(tr(self.lang, "msg_greeting_reply"), from_user=False)
            return
        if text.startswith("/recent"):
            bubble = self.chat_panel.add_message(tr(self.lang, "msg_thinking"), False, True)
            qid = self.chat.ask(text)
            self._pending[qid] = bubble
            self._track_request("history", qid, bubble)
            self._update_buttons()
            return
        if text.startswith("/history "):
            bubble = self.chat_panel.add_message(tr(self.lang, "msg_thinking"), from_user=False, pending=True)
            qid = self.chat.ask(text[9:])
            self._pending[qid] = bubble
            self._track_request("history", qid, bubble)
            self._update_buttons()
            return
        if not self.qwen.available:
            self.chat_panel.add_message(tr(self.lang, "msg_open_settings"), False)
            return
        frame = self.store.frame() if self.capture is not None else None
        kind = "plan" if (self.plan_mode.isChecked() and frame is not None) else "chat"
        if kind == "plan" and (self.player is not None or self._command is not None):
            self.chat_panel.add_message(tr(self.lang, "toast_wait"), False)
            return
        # Never minimize the window on chat submit: use the latest live frame if recording,
        # or answer seamlessly from past recordings, session parameters, and chat history.
        self._enqueue_vision(kind, text, frame)

    def _submit_snapshot(self, kind, text, epoch, started, restore):
        if epoch != self.live.epoch or self._closing or self.capture is None:
            self._snapshot_pending = False
            if restore and not self._closing:
                self.showNormal()
            return
        frame = self.store.frame()
        if (frame is None or frame.timestamp <= started) and time.time() - started < 8:
            QTimer.singleShot(300, lambda: self._submit_snapshot(kind, text, epoch, started, restore))
            return
        self._snapshot_pending = False
        if restore:
            self.showNormal()
            self.activateWindow()
        if frame is None or frame.timestamp <= started:
            self.chat_panel.add_message("Could not capture a fresh frame.", False)
        else:
            self._enqueue_vision(kind, text, frame)
        self._update_buttons()

    def _build_memory_context(self, question: str = "") -> str:
        """Assemble past recordings, summaries, observations, checkpoint, and session parameters."""
        parts: list[str] = []
        parts.append(
            f"Recording active: {self.capture is not None} | Mode: {self.mode} | "
            f"Current goal: {self.session_goal or '(none)'} | Capture FPS: {self.fps}"
        )
        try:
            sessions = self.db.recent_sessions(limit=5)
            if sessions:
                from datetime import datetime
                sess_lines = []
                for s in sessions:
                    ts = datetime.fromtimestamp(s["started"]).strftime("%Y-%m-%d %H:%M")
                    sess_lines.append(f"- Session #{s['id']} ({ts}): goal={s['goal'] or 'none'}")
                parts.append("Recent sessions:\n" + "\n".join(sess_lines))
                latest_obs = self.db.observations(sessions[0]["id"])[-6:]
                if latest_obs:
                    obs_lines = []
                    for o in latest_obs:
                        desc = (o.get("description") or "").strip()
                        win = (o.get("window") or "").strip()
                        err = (o.get("error_signature") or "").strip()
                        if desc or win or err:
                            obs_lines.append(f"- [{win}] {desc}" + (f" (error: {err})" if err else ""))
                    if obs_lines:
                        parts.append("Latest session observations:\n" + "\n".join(obs_lines))
        except Exception:
            pass
        try:
            from chat_engine import fmt_summary
            found, _how = self.chat.find_context(question) if question else ([], "")
            summaries = found or self.db.all_summaries(limit=10)
            if summaries:
                parts.append("Recorded timeline summaries:\n" + "\n".join(fmt_summary(s) for s in summaries[-10:]))
        except Exception:
            pass
        try:
            restored = self.db.latest_restorer()
            if restored and isinstance(restored.get("restorer"), dict):
                c = restored["restorer"]
                parts.append(
                    f"Latest checkpoint: goal={restored.get('goal', '')} | "
                    f"file={c.get('file_line', '')} | problem={c.get('problem', '')} | "
                    f"next_step={c.get('next_step', '')}"
                )
        except Exception:
            pass
        return "\n\n".join(parts)[:6000]

    def _enqueue_vision(self, kind, text, frame):
        qid = self.live.submit(kind, text, frame, self.allow_terminal.isChecked())
        if qid is None:
            self.chat_panel.add_message(tr(self.lang, "toast_busy"), False)
            return
        self._live_pending[qid] = self.chat_panel.add_message(tr(self.lang, "msg_thinking"), False, True)
        self._track_request("live", qid, self._live_pending[qid])
        self._update_buttons()

    def _automatic_hint(self):
        if self.mode == "zen":
            self._deferred_hints.clear()
            return
        if not self.hints_enabled.isChecked():
            self._deferred_hints.clear()
        if self.mouse.idle() >= 12 and self._deferred_hints and self.capture is not None:
            self.chat_panel.add_message(tr(self.lang, "hint_prefix") + self._deferred_hints.pop(0), False)
        if (
            self.capture is None
            or not self.qwen.available
            or not self.hints_enabled.isChecked()
            or self._hint_pending
            or self._live_pending
            or self.player is not None
            or self._command is not None
            or self._snapshot_pending
            or (self.isActiveWindow() and not self.isMinimized())
            or time.monotonic() < self._next_hint
        ):
            return
        frame = self.store.frame()
        if frame is None:
            return
        self._check_local_security_title(frame)
        small = frame.image.scaled(32, 18)
        bits = small.constBits()
        bits.setsize(small.sizeInBytes())
        signature = hashlib.sha256(bytes(bits)).digest()
        self._hint_signature = signature
        self._hint_pending = self.background_live.submit("observe", frame=frame) is not None
        self._next_hint = time.monotonic() + 30

    def _on_live_result(self, qid, kind, text, extra):
        if self._closing:
            return
        if kind in ("observe", "error:observe"):
            self._hint_pending = False
            if kind == "error:observe":
                self._next_hint = time.monotonic() + 120
                return
            if self.capture is not None and self._session_id and isinstance(extra, dict):
                self.db.save_observation(self._session_id, extra["timestamp"], extra)
                urgent = (extra.get("urgent_security") or "").strip()
                if urgent:
                    self.chat_panel.add_message(urgent, from_user=False, alert="danger")
                    self.show_toast(tr(self.lang, "toast_security"), danger=True, ms=7000)
                    if self._mini_widget is not None and self._mini_widget.isVisible():
                        self._mini_widget.raise_()
                if text and self.hints_enabled.isChecked() and self.mode != "zen":
                    if "🎯" in text:
                        self.chat_panel.add_message(text, from_user=False)
                    else:
                        self._deferred_hints = [text]
            return
        if kind in ("hint", "error:hint"):
            self._hint_pending = False
            if kind.startswith("error"):
                self._hint_signature = None
                self._next_hint = time.monotonic() + 120
                return
            if self.capture is not None and self.hints_enabled.isChecked() and text != "NO_HINT" and text != self._last_hint:
                self._deferred_hints = [text]
                self._last_hint = text
            return
        is_connection_test = qid == self._settings_test_qid
        if is_connection_test:
            self._settings_test_qid = None
        self._request_clocks.pop(("live", qid), None)
        self.chat_panel.model_label.setText(self.qwen.describe())
        bubble = self._live_pending.pop(qid, None)
        if bubble is None:
            return
        if is_connection_test:
            success = kind == "test"
            detail = (text or "").replace("ModelUnavailable: ", "").strip()
            err_msg = detail if (not success and detail) else tr(self.lang, "status_failed")
            self.chat_panel.update_bubble(
                bubble,
                tr(self.lang, "msg_verified") if success else err_msg,
                self.lang,
            )
            dialog = self._settings_dialog
            if success:
                self._connected_provider = self.qwen.provider
                theme = PROVIDER_THEMES.get(self._connected_provider, {})
                eff = self._effective_appearance()
                apply_theme(QApplication.instance(), eff)
                self.background.set_design(
                    eff,
                    secondary_color=theme.get("glow_secondary"),
                    tertiary_color=theme.get("glow_tertiary"),
                    animate=True,
                )
                self.background.pulse()
                if dialog is not None:
                    dialog.set_connection_status(tr(self.lang, "status_connected"), "connected")
                self.show_toast(tr(self.lang, "toast_connected", label=theme.get("label", "AI")))
            else:
                if dialog is not None:
                    dialog.set_connection_status(err_msg, "error")
                self.show_toast(tr(self.lang, "toast_verify_failed"), danger=True)
        else:
            self.chat_panel.update_bubble(bubble, (extra["reason"] if kind == "plan" else text), self.lang)
        self._update_buttons()
        if not is_connection_test and kind == "plan" and extra and extra["steps"]:
            self.confirm_action(extra)

    def configure_qwen(self):
        ai_locked = bool(
            self.capture is not None
            or self.analyzer is not None
            or self._live_pending
            or self._pending
            or self._hint_pending
            or self._command is not None
            or self.player is not None
            or self.qwen.busy
        )
        if self._settings_dialog is not None:
            self._settings_dialog.raise_()
            return
        dialog = SettingsDialog(
            self.qwen,
            self.db.data_dir,
            self,
            ai_locked=ai_locked,
            design=self.design,
            lang=self.lang,
        )
        self._settings_dialog = dialog
        dialog.setGeometry(self.rect())
        dialog.accepted.connect(lambda d=dialog: self._apply_settings(d))
        dialog.rejected.connect(lambda d=dialog: self._settings_closed(d))
        dialog.connection_test_requested.connect(lambda d=dialog: self._apply_settings(d, run_test=True))
        dialog.show()
        dialog.raise_()
        if not ai_locked:
            dialog.provider_cards[dialog.current].setFocus()

    def _settings_closed(self, dialog):
        if self._settings_dialog is dialog:
            self._settings_dialog = None

    def _apply_settings(self, dialog, run_test=False):
        values = dialog.values
        if values["ai_changed"]:
            changed = (
                self.qwen.provider != values["provider"]
                or self.qwen.url != values["url"]
                or self.qwen.model != values["model"]
                or self.qwen.api_key != dialog.profiles[values["provider"]].get("api_key", "")
                or self.qwen.offline != values["offline"]
            )
            self.qwen.provider = values["provider"]
            self.qwen._profiles = dialog.profiles
            self.qwen._gemini_model = None
            self.live.history.clear()
            self.live.goal = self.live.last_action = ""
            self.qwen.url = values["url"]
            self.qwen.model = values["model"]
            self.qwen.api_key = dialog.profiles[values["provider"]].get("api_key", "")
            self.qwen.offline = values["offline"]
            self.qwen.local_model = values["local_model"]
            for key in ("request_timeout", "local_timeout", "max_response_tokens", "disable_thinking"):
                setattr(self.qwen, key, values[key])
            self.mode = values["mode"]
            self.live.mode = self.mode
            self.background_live.mode = self.mode
            self.qwen._hf = None
            if changed:
                self._connected_provider = None
        self.cfg = load_settings(self.db.data_dir)
        self.apply_appearance(values["design"])
        self.chat_panel.model_label.setText(self.qwen.describe())
        if run_test:
            self.test_qwen()
        else:
            self.show_toast(tr(self.lang, "toast_saved"))
            self._settings_dialog = None

    def _effective_appearance(self):
        values = dict(self.design)
        theme = PROVIDER_THEMES.get(self._connected_provider)
        if theme:
            values["glow_color"] = theme["glow"]
            values["accent_color"] = theme["accent"]
        return values

    def test_qwen(self):
        if self._pending or self._live_pending:
            if self._settings_dialog is not None:
                self._settings_dialog.set_connection_status(tr(self.lang, "toast_wait"), "error")
            self.show_toast(tr(self.lang, "toast_wait"))
            return
        if not self.qwen.available:
            if self._settings_dialog is not None:
                self._settings_dialog.set_connection_status(tr(self.lang, "toast_need_key"), "error")
            self.show_toast(tr(self.lang, "toast_need_key"))
            return
        qid = self.live.submit("test")
        if qid is not None:
            self._settings_test_qid = qid
            self._live_pending[qid] = self.chat_panel.add_message(tr(self.lang, "status_testing"), False, True)
            self._track_request("live", qid, self._live_pending[qid])
            self._update_buttons()
        elif self._settings_dialog is not None:
            self._settings_dialog.set_connection_status(tr(self.lang, "toast_wait"), "error")

    def confirm_action(self, plan):
        if self.capture is None or self.player is not None or self._command is not None:
            return
        step = plan["steps"][0]
        if step["action"] == "command" and not self.allow_terminal.isChecked():
            return
        epoch = self.live.epoch
        description = json.dumps(step, ensure_ascii=False, indent=2)
        answer = ask_permission(
            self,
            "Confirm Single Action" if self.lang == "en" else "Подтвердить действие",
            plan["reason"]
            + "\n\n"
            + description
            + "\n\nReview carefully. Actions run under your user account, not in a sandbox. Proceed?",
            lang=self.lang,
        )
        if answer != QMessageBox.StandardButton.Yes or epoch != self.live.epoch or self.capture is None:
            self.chat_panel.add_message(tr(self.lang, "btn_cancel"), False)
            return
        if step["action"] == "command":
            self._command = CommandRunner(step["command"], Path.home(), self)
            self._command.completed.connect(self._on_command_output)
            self._command.finished.connect(self._on_command_finished)
            self._command.start()
        else:
            self.player = TaskPlayer({"name": plan["reason"][:80], "steps": [step]}, self)
            self.player.agent_clicked.connect(self.mouse.register_click)
            self.player.clipboard_request.connect(self._set_clipboard, Qt.ConnectionType.BlockingQueuedConnection)
            self.player.playback_done.connect(lambda m: self._on_playback_end(m, False))
            self.player.playback_failed.connect(lambda m: self._on_playback_end(m, True))
            self.player.finished.connect(self._on_player_finished)
            self._status_before_play = self.status_text
            self.showMinimized()
            self.player.start()
        self._update_buttons()

    def _on_command_output(self, message):
        self.live.last_action = message[:2000]
        self.chat_panel.add_message("Terminal · " + message, False)

    def _on_command_finished(self):
        old = self._command
        self._command = None
        if old is not None:
            old.deleteLater()
        self._update_buttons()

    def _on_chat_answer(self, qid: int, text: str) -> None:
        self._request_clocks.pop(("history", qid), None)
        bubble = self._pending.pop(qid, None)
        if bubble is not None:
            self.chat_panel.update_bubble(bubble, text, self.lang)
        self._update_buttons()

    def play_task(self) -> None:
        if self.player is not None or self._command is not None:
            return
        TASKS_DIR.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getOpenFileName(self, "Select Task", str(TASKS_DIR), "Tasks (*.json)")
        if not path:
            return
        try:
            task = json.loads(Path(path).read_text(encoding="utf-8"))
            steps = task["steps"]
            if not isinstance(steps, list) or not steps:
                raise ValueError("task contains no steps")
        except Exception as exc:
            QMessageBox.warning(self, "Task Error", f"Could not read {Path(path).name}:\n{exc}")
            return
        answer = ask_permission(
            self,
            "Run Task",
            f"Run “{task.get('name', Path(path).stem)}” ({len(steps)} steps)?\n\n"
            f"Oculus will control your mouse and keyboard while minimized.\n"
            f"Press {EMERGENCY_HOTKEY_QT} to abort.",
            lang=self.lang,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.player = TaskPlayer(task, self)
        self.player.step_logged.connect(lambda s: log.info("%s", s))
        self.player.agent_clicked.connect(self.mouse.register_click)
        self.player.clipboard_request.connect(self._set_clipboard, Qt.ConnectionType.BlockingQueuedConnection)
        self.player.playback_done.connect(lambda m: self._on_playback_end(m, False))
        self.player.playback_failed.connect(lambda m: self._on_playback_end(m, True))
        self.player.finished.connect(self._on_player_finished)
        self._status_before_play = self.status_text
        self._set_status(tr(self.lang, "status_playing"))
        self._update_buttons()
        self.showMinimized()
        self.player.start()

    def _set_clipboard(self, text: str) -> None:
        QApplication.clipboard().setText(text)

    def _on_playback_end(self, message: str, failed: bool) -> None:
        self.live.last_action = message
        self.showNormal()
        self.activateWindow()
        self.show_toast(message, danger=failed)
        self.chat_panel.add_message(message, from_user=False)

    def _on_player_finished(self) -> None:
        old = self.player
        self.player = None
        if old is not None:
            old.deleteLater()
        self._set_status(
            tr(self.lang, "status_recording")
            if self.capture is not None
            else getattr(self, "_status_before_play", tr(self.lang, "status_idle"))
        )
        self._update_buttons()

    # ---------- emergency stop ----------
    def emergency_stop(self) -> None:
        log.warning("Emergency stop (%s)", EMERGENCY_HOTKEY_QT)
        self.stop_all(finalize=False)
        self.showNormal()
        self.show_toast(tr(self.lang, "toast_emergency"), danger=True)

    def edit_session_goal(self):
        value, ok = QInputDialog.getMultiLineText(
            self,
            tr(self.lang, "goal_dialog_title"),
            tr(self.lang, "goal_dialog_prompt"),
            self.session_goal,
        )
        if ok:
            self.set_session_goal(value)

    def set_session_goal(self, value):
        self.session_goal = str(value).strip()[:2000]
        self.task_template = {}
        self.goal_button.setText(tr(self.lang, "btn_edit_goal") if self.session_goal else tr(self.lang, "btn_add_goal"))
        self.goal_button.setToolTip(self.session_goal or tr(self.lang, "btn_goal_tip"))

    def apply_appearance(self, values):
        self.design = design_values(values)
        eff = self._effective_appearance()
        theme = PROVIDER_THEMES.get(self._connected_provider, {})
        apply_theme(QApplication.instance(), eff)
        self.background.set_design(eff, secondary_color=theme.get("glow_secondary"), tertiary_color=theme.get("glow_tertiary"), quaternary_color=theme.get("glow_quaternary"), animate=False)
        self.video.RADIUS = self.design["corner_radius"] + 2
        margin = 12 if self.design["compact"] else 20
        self.content_layout.setContentsMargins(margin, 14, margin, margin)
        self.content_layout.setSpacing(14 if self.design["compact"] else 18)
        self.workspace_layout.setSpacing(8 if self.design["compact"] else 12)
        color = QColor(self.design["canvas_color"])
        light = color.lightnessF() > 0.6
        secondary = "#31435F" if light else "rgba(196, 204, 218, 170)"
        self.auto_label.setStyleSheet("color:" + secondary + ";")
        self.update()

    def _track_request(self, kind, qid, bubble):
        limit = self.qwen.local_timeout if self.qwen.backend == "transformers" else self.qwen.request_timeout
        self._request_clocks[(kind, qid)] = (time.monotonic(), float(limit), bubble)

    def _refresh_requests(self):
        now = time.monotonic()
        for key, (started, limit, bubble) in list(self._request_clocks.items()):
            container = self._live_pending if key[0] == "live" else self._pending
            if key[1] not in container:
                self._request_clocks.pop(key, None)
                continue
            elapsed = int(now - started)
            if now - started >= limit:
                self.cancel_requests(tr(self.lang, "msg_timeout"))
                break
            bubble.setText(tr(self.lang, "msg_thinking_elapsed", elapsed=elapsed, limit=int(limit)))

    def cancel_requests(self, message=None):
        if not isinstance(message, str):
            message = tr(self.lang, "msg_cancelled")
        if self._settings_test_qid is not None:
            self._settings_test_qid = None
            if self._settings_dialog is not None:
                self._settings_dialog.set_connection_status(tr(self.lang, "btn_cancel"), "error")
        self.live.cancel_all()
        self.background_live.cancel_all()
        self.chat.cancel_all()
        self._hint_pending = False
        self._snapshot_pending = False
        for bubble in list(self._live_pending.values()) + list(self._pending.values()):
            self.chat_panel.update_bubble(bubble, message, self.lang)
        self._live_pending.clear()
        self._pending.clear()
        self._request_clocks.clear()
        self._update_buttons()

    def set_on_top(self, enabled):
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
        self.show()

    def toggle_mini_widget(self) -> None:
        if self._mini_widget is None:
            self._mini_widget = MiniChatWidget(self.chat_panel, lang=self.lang)
            self._mini_widget.message_sent.connect(self._on_user_message)
            self._mini_widget.expand_requested.connect(self._restore_from_mini)
            self.chat_panel._mirrors.append(self._mini_widget)
        if self._mini_widget.isVisible():
            self._mini_widget.hide()
        else:
            self._mini_widget.show()
            self._mini_widget.raise_()

    def _restore_from_mini(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _check_local_security_title(self, frame) -> None:
        """Fast local check for obvious malware/scam page titles between VLM observations."""
        meta = getattr(frame, "metadata", None) or {}
        title = str(meta.get("title") or "").strip()
        if not title or title == self._last_security_title:
            return
        low = title.casefold()
        risky_tokens = (
            "virus detected", "your pc is infected", "trojan alert", "critical security alert",
            "free crack download", "keygen download", "kms activator", "активатор windows",
            "ваш компьютер заражен", "ваш пк заражен", "скачать кряк бесплатно",
        )
        if any(tok in low for tok in risky_tokens):
            self._last_security_title = title
            warn = (
                f"⚠️ Осторожно! Окно «{title[:80]}» похоже на опасную или мошенническую страницу — не скачивайте файлы и не вводите данные."
                if self.lang == "ru"
                else f"⚠️ Careful! “{title[:80]}” looks like a risky or scam page — avoid downloading files or entering credentials."
            )
            self.chat_panel.add_message(warn, from_user=False, alert="danger")
            self.show_toast(tr(self.lang, "toast_security"), danger=True, ms=7000)

    def view_sessions(self):
        viewer = SessionViewer(self.db, self)
        viewer.exec()

    def open_context_chat(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.chat_panel.input.setText(tr(self.lang, "msg_recent_prompt"))
        self.chat_panel.input.setFocus()

    def _start_next_final(self):
        if self.analyzer is not None or not self._final_sessions:
            return
        sid = self._final_sessions.pop(0)
        if self._closing or sid in self._local_only_final:
            self._local_only_final.discard(sid)
            from session_report import build_report
            markdown, card = build_report(self.db.session(sid), self.db.observations(sid))
            self.db.save_report(sid, markdown, card)
            self._start_next_final()
            return
        self.analyzer = TaskAnalyzer(self.db, self.qwen, parent=self)
        self.analyzer.session_id, self.analyzer.final = sid, True
        self._auto_analysis = False
        self.analyzer.progress.connect(self._on_analysis_progress)
        self.analyzer.segment_done.connect(self._on_segment)
        self.analyzer.finished_ok.connect(self._on_analysis_done)
        self.analyzer.failed.connect(lambda msg: self._on_analysis_done(msg, error=True))
        self.analyzer.finished.connect(self._on_analysis_thread_finished)
        self.analysis_text = "report…"
        self.analyzer.start()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._closing:
            self._closing = True
            self.tick.stop()
            self._toast_timer.stop()
            self.stop_all()
            self.hint_timer.stop()
            self.live.shutdown()
            self.background_live.shutdown()
            self.chat.shutdown()
            self.hotkey.stop()
            self.context_hotkey.stop()
            self.mouse.stop()
            if self._mini_widget is not None:
                self._mini_widget.close()
        workers = [self.live, self.background_live, self.chat, self.analyzer, self.player, self._command, *self._retiring]
        if any(worker is not None and worker.isRunning() for worker in workers):
            self._set_status(tr(self.lang, "status_finishing"))
            event.ignore()
            QTimer.singleShot(200, self.close)
            return
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.removeEventFilter(self)
        self.db.close_thread_connection()
        event.accept()
