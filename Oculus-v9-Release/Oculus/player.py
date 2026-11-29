"""Воспроизведение JSON-задачи через pyautogui (на Wayland — ydotool, если установлен).

Формат: {"name": "...", "steps": [
    {"action": "click", "x": 100, "y": 200, "button": "left", "clicks": 1},
    {"action": "move", "x": 100, "y": 200}, {"action": "scroll", "amount": -5},
    {"action": "type", "text": "Привет"}, {"action": "key", "key": "enter"},
    {"action": "hotkey", "keys": ["ctrl", "s"]}, {"action": "wait", "seconds": 1}]}
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading

from PyQt6.QtCore import QThread, pyqtSignal

from config import is_wayland, log


class ActionAborted(Exception):
    """Прервано аварийной остановкой."""


def _stub_mouseinfo() -> None:
    """pyautogui тянет mouseinfo, а тот без tkinter вызывает sys.exit() и роняет всё приложение.
    Нам MouseInfo не нужен — подставляем пустой модуль."""
    import sys
    import types
    try:
        __import__("tkinter")
    except ImportError:
        stub = types.ModuleType("mouseinfo")
        stub.MouseInfoWindow = lambda *a, **k: None
        sys.modules.setdefault("mouseinfo", stub)


class _PyAutoGuiInput:
    name = "pyautogui"

    def __init__(self) -> None:
        _stub_mouseinfo()
        import pyautogui
        pyautogui.FAILSAFE = True   # курсор в угол экрана = экстренный стоп (встроенная защита)
        pyautogui.PAUSE = 0.05
        self._gui = pyautogui

    def click(self, x: int, y: int, button: str, clicks: int) -> None:
        self._gui.click(x=x, y=y, clicks=clicks, interval=0.12, button=button)

    def move(self, x: int, y: int) -> None:
        self._gui.moveTo(x, y, duration=0.2)

    def scroll(self, amount: int) -> None:
        self._gui.scroll(amount)

    def type_text(self, text: str, abort: threading.Event) -> None:
        for ch in text:  # по символу — чтобы аварийная остановка прерывала ввод сразу
            if abort.is_set():
                raise ActionAborted
            self._gui.write(ch)

    def press(self, key: str) -> None:
        self._gui.press(key)

    def hotkey(self, *keys: str) -> None:
        self._gui.hotkey(*keys)


class _YdotoolInput:
    """Нативный Wayland: ydotool (нужен запущенный ydotoold)."""

    name = "ydotool"
    BUTTONS = {"left": "0xC0", "right": "0xC1", "middle": "0xC2"}
    KEYS = {**dict(zip('qwertyuiop', range(16,26))),
            **dict(zip('asdfghjkl', range(30,39))),
            **dict(zip('zxcvbnm', range(44,51))),
            **dict(zip('1234567890', range(2,12))),
            **{f'f{i}':58+i for i in range(1,11)}, 'f11':87, 'f12':88,
            'super':125, 'win':125, 'delete':111, 'home':102, 'end':107,
            'pageup':104, 'pagedown':109,
            "enter": 28, "tab": 15, "esc": 1, "backspace": 14, "space": 57, "up": 103, "down": 108,
            "left": 105, "right": 106, "ctrl": 29, "shift": 42, "alt": 56, "v": 47, "c": 46, "s": 31, "a": 30}

    @staticmethod
    def _run(*args: str) -> None:
        result = subprocess.run(["ydotool", *args], capture_output=True, text=True, timeout=10)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "ydotool: ошибка (запущен ли ydotoold?)")

    def click(self, x: int, y: int, button: str, clicks: int) -> None:
        self.move(x, y)
        self._run("click", "--repeat", str(clicks), "--next-delay", "120", self.BUTTONS.get(button, "0xC0"))

    def move(self, x: int, y: int) -> None:
        self._run("mousemove", "--absolute", "-x", str(x), "-y", str(y))

    def scroll(self, amount: int) -> None:
        self._run("mousemove", "--wheel", "-x", "0", "-y", str(-amount))

    def type_text(self, text: str, abort: threading.Event) -> None:
        for i in range(0, len(text), 8):
            if abort.is_set():
                raise ActionAborted
            self._run("type", "--", text[i:i + 8])

    def _code(self, key: str) -> int:
        try:
            return self.KEYS[key.lower()]
        except KeyError:
            raise RuntimeError(f"ydotool: клавиша «{key}» не поддерживается") from None

    def press(self, key: str) -> None:
        code = self._code(key)
        self._run("key", f"{code}:1", f"{code}:0")

    def hotkey(self, *keys: str) -> None:
        codes = [self._code(k) for k in keys]
        self._run("key", *[f"{c}:1" for c in codes], *[f"{c}:0" for c in reversed(codes)])


def create_input_backend():
    """pyautogui; на Wayland при наличии ydotool — ydotool. Переопределить: AI_AGENT_INPUT=pyautogui|ydotool."""
    choice = os.environ.get("AI_AGENT_INPUT", "auto")
    if choice == "ydotool" or (choice == "auto" and is_wayland() and shutil.which("ydotool")):
        return _YdotoolInput()
    try:
        return _PyAutoGuiInput()
    except BaseException as exc:  # noqa: BLE001 — в т.ч. SystemExit из сторонних модулей
        raise RuntimeError(f"pyautogui недоступен ({str(exc).splitlines()[0][:120]})") from exc


class TaskPlayer(QThread):
    step_logged = pyqtSignal(str)
    playback_done = pyqtSignal(str)
    playback_failed = pyqtSignal(str)
    agent_clicked = pyqtSignal(int, int)        # чтобы рекордер отметил клик агента
    clipboard_request = pyqtSignal(str)         # буфер обмена — только из GUI-потока

    def __init__(self, task: dict, parent=None) -> None:
        super().__init__(parent)
        self._task = task
        self._abort = threading.Event()
        self._uses_ydotool = False

    def abort(self) -> None:
        self._abort.set()

    def run(self) -> None:
        name = self._task.get("name", "без названия")
        try:
            if self._abort.wait(0.4):
                raise ActionAborted
            backend = create_input_backend()
            self._uses_ydotool = backend.name == "ydotool"
            steps = self._task.get("steps", [])
            log.info("Воспроизведение «%s»: %d шагов, ввод через %s", name, len(steps), backend.name)
            for i, step in enumerate(steps, 1):
                if self._abort.is_set():
                    raise ActionAborted
                self.step_logged.emit(f"Шаг {i}/{len(steps)}: {self._perform(backend, step)}")
            self.playback_done.emit(f"Task “{name}” completed")
        except ActionAborted:
            self.playback_failed.emit("Playback aborted")
        except Exception as exc:  # noqa: BLE001 (в т.ч. pyautogui.FailSafeException)
            self.playback_failed.emit(f"Task “{name}” stopped: {exc}")

    def _perform(self, backend, step: dict) -> str:
        action = step.get("action")
        if action == "click":
            x, y = int(step["x"]), int(step["y"])
            button = step.get("button", "left")
            backend.click(x, y, button, int(step.get("clicks", 1)))
            self.agent_clicked.emit(x, y)
            return f"клик {button} ({x}, {y})"
        if action == "move":
            backend.move(int(step["x"]), int(step["y"]))
            return f"курсор → ({step['x']}, {step['y']})"
        if action == "scroll":
            backend.scroll(int(step.get("amount", -3)))
            return f"прокрутка {step.get('amount', -3)}"
        if action == "type":
            text = str(step["text"])
            if text.isascii() or self._uses_ydotool:
                backend.type_text(text, self._abort)
            else:  # pyautogui не умеет кириллицу → через буфер обмена + Ctrl+V
                self.clipboard_request.emit(text)   # BlockingQueuedConnection: ждём GUI-поток
                backend.hotkey("ctrl", "v")
            return f"ввод текста: {text}"
        if action == "key":
            backend.press(step["key"])
            return f"клавиша {step['key']}"
        if action == "hotkey":
            backend.hotkey(*step["keys"])
            return f"сочетание {'+'.join(step['keys'])}"
        if action == "wait":
            if self._abort.wait(float(step.get("seconds", 1))):
                raise ActionAborted
            return f"пауза {step.get('seconds', 1)} с"
        raise RuntimeError(f"неизвестное действие: {action!r}")


class EmergencyHotkey:
    """Глобальный Ctrl+Shift+Q через pynput (работает на X11/XWayland). Колбэк только вызывает
    переданную функцию-эмиттер сигнала — UI из этого потока не трогается."""

    def __init__(self, emit, context=False) -> None:
        self.context = context
        self._native = None
        self._emit = emit
        self._listener = None
        self.error: str | None = None

    def start(self) -> bool:
        if os.name == 'nt':
            from platform_context import WindowsHotkey
            self._native = WindowsHotkey(self._emit, 0x20 if self.context else 0x51)
            ok = self._native.start()
            self.error = self._native.error
            return ok
        try:
            from pynput import keyboard
            from config import EMERGENCY_HOTKEY, CONTEXT_HOTKEY
            self._listener = keyboard.GlobalHotKeys({CONTEXT_HOTKEY if self.context else EMERGENCY_HOTKEY: self._emit})
            self._listener.daemon = True
            self._listener.start()
            return True
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc).splitlines()[0][:90]
            return False

    def stop(self) -> None:
        if self._native:
            self._native.stop()
        if self._listener is not None:
            self._listener.stop()
            self._listener = None


# The action player above remains separate from the read-only session viewer.
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QLabel, QSlider,
                             QComboBox, QTextBrowser, QWidget)
from datetime import datetime


class SessionTimeline(QWidget):
    seek = pyqtSignal(float)
    COLORS = {'focus':'#22c55e', 'research':'#eab308', 'off_task':'#ef4444',
              'stuck':'#ef4444', 'unknown':'#64748b'}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows, self.t0, self.t1 = [], 0., 1.
        self.setMinimumHeight(28)
        self.setToolTip('Green: focus · Yellow: research · Red: off-task/stuck · Gray: unknown')
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#334155'))
        duration = max(1, self.t1-self.t0)
        for row in self.rows:
            stamp = row['timestamp']
            x = round((stamp-self.t0)/duration*self.width())
            # Color only observed neighborhoods, not entire unobserved gaps.
            width = max(3, round(min(30, self.t1-stamp)/duration*self.width()))
            category = row.get('category','unknown') if row.get('confidence',0) >= .7 else 'unknown'
            painter.fillRect(x, 0, width, self.height(), QColor(self.COLORS.get(category, '#64748b')))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.seek.emit(self.t0 + event.position().x()/max(1,self.width()) * (self.t1-self.t0))


class SessionViewer(QDialog):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db, self.frames, self.rows = db, [], []
        self.setWindowTitle('Oculus · Sessions & Reports')
        self.resize(1100, 820)
        layout = QVBoxLayout(self)
        self.sessions = QComboBox()
        for session in db.recent_sessions():
            label = datetime.fromtimestamp(session['started']).strftime('%Y-%m-%d %H:%M') + ' · ' + (session['goal'] or 'No goal set')
            self.sessions.addItem(label, session['id'])
        layout.addWidget(self.sessions)
        self.image = QLabel('No recorded sessions yet')
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setMinimumHeight(260)
        layout.addWidget(self.image, 2)
        self.timeline = SessionTimeline()
        layout.addWidget(self.timeline)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        layout.addWidget(self.slider)
        self.comment = QLabel()
        self.comment.setWordWrap(True)
        self.comment.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.comment)
        self.report = QTextBrowser()
        self.report.setOpenExternalLinks(False)
        self.report.setOpenLinks(False)
        layout.addWidget(self.report, 1)
        self.sessions.currentIndexChanged.connect(self.load_session)
        self.slider.valueChanged.connect(self.show_frame)
        self.timeline.seek.connect(self.seek)
        if self.sessions.count():
            self.load_session()

    def load_session(self, *_):
        sid = self.sessions.currentData()
        session = self.db.session(sid)
        self.frames, self.rows = self.db.session_frames(sid), self.db.observations(sid)
        self.timeline.rows = self.rows
        self.timeline.t0 = session['started']
        self.timeline.t1 = max(session['ended'] or self.timeline.t0+1, self.timeline.t0+1)
        self.timeline.update()
        self.slider.setRange(0, max(0,len(self.frames)-1))
        self.report.setMarkdown(session['report'] or 'Report has not been generated yet.')
        self.show_frame(0)

    def seek(self, timestamp):
        if self.frames:
            index = min(range(len(self.frames)), key=lambda i:abs(self.frames[i]['timestamp']-timestamp))
            self.slider.setValue(index)
            self.show_frame(index)

    def show_frame(self, index):
        if not self.frames:
            self.image.clear()
            self.image.setText('No permitted frames recorded')
            self.comment.clear()
            return
        frame = self.frames[index]
        pixmap = QPixmap(str(self.db.resolve(frame['image_path'])))
        if pixmap.isNull():
            self.image.setText('Frame image file is missing')
        else:
            self.image.setPixmap(pixmap.scaled(980, 380, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
        row = min(self.rows, key=lambda r:abs(r['timestamp']-frame['timestamp'])) if self.rows else {}
        if row and abs(row['timestamp']-frame['timestamp']) > 30:
            row = {}
        self.comment.setText(datetime.fromtimestamp(frame['timestamp']).strftime('%H:%M:%S') + ' · ' +
            (frame.get('process_name') or '') + ' · ' + (frame.get('active_window_title') or '') + '\n' +
            row.get('description', 'No analysis for this interval') + '\n' + row.get('advice',''))
