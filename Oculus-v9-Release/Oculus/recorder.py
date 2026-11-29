"""Windows/Linux screen capture with privacy-before-publication and pHash keyframes.

ScreenCaptureWorker: mss / Linux alternatives, OS metadata, sanitized FrameStore + preview.
BackgroundRecorder: event-triggered perceptual sampling, bounded RAM history, JPEG + SQLite.
Workers never touch widgets directly; all GUI updates use Qt signals.
"""

from __future__ import annotations

import asyncio
import io
import json
import math
import os
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

import numpy as np
from PIL import Image
from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtGui import QImage

from config import (DEFAULT_FPS, JPEG_QUALITY, KEYFRAME_INTERVAL_SEC, KEYFRAME_MAX_SIZE, KEYFRAME_MOUSE_PX,
                    MAX_FPS, MIN_FPS, PREVIEW_MAX_WIDTH, RECORDER_POLL_SEC, WINDOW_POLL_SEC, is_wayland, log)
from db_manager import DBManager
from context_tools import PrivacyGuard, RollingBuffer, SmartSampler
from platform_context import foreground, idle_seconds


# =====================================================================
#  Кадр и хранилище последнего кадра
# =====================================================================
@dataclass
class Frame:
    """Полный кадр RGB888. QImage делится между потоками без копирования (implicit sharing)."""

    image: QImage
    geometry: tuple[int, int, int, int]   # left, top, width, height на экране
    timestamp: float
    keepalive: object = None              # numpy-буфер, на который ссылается QImage

    metadata: dict = None

    def as_array(self) -> np.ndarray:
        img = self.image
        bits = img.constBits()
        bits.setsize(img.sizeInBytes())
        rows = np.frombuffer(bits, dtype=np.uint8).reshape(img.height(), img.bytesPerLine())
        return rows[:, :img.width() * 3].reshape(img.height(), img.width(), 3)


class FrameStore:
    """Последний кадр: пишет поток захвата, читает рекордер."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._frame: Frame | None = None
        self.rolling = RollingBuffer()

    def update(self, frame: Frame) -> None:
        with self._lock:
            self._frame = frame

    def clear(self) -> None:
        with self._lock:
            self._frame = None

    def frame(self) -> Frame | None:
        with self._lock:
            return self._frame


# =====================================================================
#  Мышь и активное окно
# =====================================================================
class MouseTracker:
    """Позиция мыши и клики через pynput (свой поток-слушатель).
    На Wayland pynput видит мышь только над XWayland-окнами — тогда работают таймер и смена окна."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pos: tuple[int, int] | None = None
        self._clicks: list[tuple[int, int]] = []
        self._listener = None
        self._keyboard = None
        self.last_input = time.monotonic()
        self.error: str | None = None

    def start(self) -> bool:
        try:
            from pynput import mouse, keyboard
            self._listener = mouse.Listener(on_move=self._on_move, on_click=self._on_click)
            self._listener.daemon = True
            self._listener.start()
            self._keyboard = keyboard.Listener(on_press=lambda _key: self._input())
            self._keyboard.daemon = True
            self._keyboard.start()
            return True
        except Exception as exc:  # noqa: BLE001 — нет X-сервера / нет pynput
            self.error = str(exc).splitlines()[0][:90]
            return False

    def _input(self):
        self.last_input = time.monotonic()

    def idle(self):
        return idle_seconds(self.last_input)

    def stop(self) -> None:
        if self._keyboard is not None:
            self._keyboard.stop()
            self._keyboard = None
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    def _on_move(self, x, y) -> None:
        self._input()
        with self._lock:
            self._pos = (int(x), int(y))

    def _on_click(self, x, y, button, pressed) -> None:
        if pressed:
            self.register_click(int(x), int(y))

    def register_click(self, x: int, y: int) -> None:
        """Клик пользователя (pynput) или агента (воспроизведение задачи)."""
        self._input()
        with self._lock:
            self._pos = (x, y)
            self._clicks.append((x, y))

    def position(self) -> tuple[int, int] | None:
        with self._lock:
            return self._pos

    def drain_clicks(self) -> list[tuple[int, int]]:
        with self._lock:
            clicks, self._clicks = self._clicks, []
            return clicks


class ActiveWindowProbe:
    """Заголовок активного окна. Hyprland: hyprctl · Sway: swaymsg · KDE Wayland: kdotool ·
    X11: xdotool или xprop. Нет ни одного — заголовок пустой (триггер по окну не работает)."""

    def __init__(self) -> None:
        self._last_poll = 0.0
        self._value: str | None = None
        self._cmd = self._detect()
        self.process_name = ""

    @staticmethod
    def _detect() -> str | None:
        if os.name == "nt":
            return "windows"
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"):
            return "hyprland"
        if os.environ.get("SWAYSOCK") and shutil.which("swaymsg"):
            return "sway"
        if is_wayland() and shutil.which("kdotool"):
            return "kdotool"
        if os.environ.get("DISPLAY"):
            if shutil.which("xdotool"):
                return "xdotool"
            if shutil.which("xprop"):
                return "xprop"
        return None

    @property
    def available(self) -> bool:
        return self._cmd is not None

    def poll(self) -> str | None:
        now = time.monotonic()
        if self._cmd is None or now - self._last_poll < WINDOW_POLL_SEC:
            return self._value
        self._last_poll = now
        try:
            value = None
            if self._cmd == "windows":
                meta = foreground()
                value, self.process_name = meta['title'], meta['process']
            elif self._cmd == "hyprland":
                data = json.loads(self._run(["hyprctl", "activewindow", "-j"]) or "{}")
                value = data.get("title") or data.get("class")
            elif self._cmd == "sway":
                value = self._sway_focused(json.loads(self._run(["swaymsg", "-t", "get_tree"])))
            elif self._cmd == "kdotool":
                value = self._run(["kdotool", "getactivewindow", "getwindowname"])
            elif self._cmd == "xdotool":
                value = self._run(["xdotool", "getactivewindow", "getwindowname"])
            else:
                wid = self._run(["xprop", "-root", "_NET_ACTIVE_WINDOW"]).split()[-1]
                out = self._run(["xprop", "-id", wid, "_NET_WM_NAME"])
                value = out.split("=", 1)[1].strip().strip('"') if "=" in out else None
            self._value = (value or "").strip() or None
        except Exception:  # noqa: BLE001 — не критично
            pass
        return self._value

    @staticmethod
    def _run(cmd: list[str]) -> str:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=1).stdout

    @classmethod
    def _sway_focused(cls, node: dict) -> str | None:
        if node.get("focused"):
            return node.get("name")
        for child in node.get("nodes", []) + node.get("floating_nodes", []):
            found = cls._sway_focused(child)
            if found:
                return found
        return None


# =====================================================================
#  Бэкенды захвата
# =====================================================================
class CaptureError(RuntimeError):
    """Понятная пользователю ошибка захвата."""


class CaptureBackend:
    """Общий интерфейс: open() → grab() … grab() → close(). grab() возвращает QImage RGB888."""

    name = "base"

    def __init__(self) -> None:
        # Область захвата в координатах экрана: (left, top, width, height).
        # Нужна, чтобы переводить точку в окне Live в координаты клика.
        self.geometry: tuple[int, int, int, int] = (0, 0, 0, 0)

    def open(self) -> None:
        pass

    def grab(self) -> QImage:
        raise NotImplementedError

    def close(self) -> None:
        pass


class PortalBackend(CaptureBackend):
    """xdg-desktop-portal, интерфейс org.freedesktop.portal.Screenshot (через dbus-next).

    Работает в KDE, GNOME, Hyprland, Sway (нужен соответствующий xdg-desktop-portal-*).
    Каждый кадр — отдельный неинтерактивный скриншот: portal сохраняет PNG во временный
    файл и присылает его URI сигналом Request.Response. Мы читаем файл и сразу удаляем.
    При первом запросе DE может показать диалог разрешения.
    """

    name = "xdg-desktop-portal"
    BUS_NAME = "org.freedesktop.portal.Desktop"
    OBJECT_PATH = "/org/freedesktop/portal/desktop"

    def __init__(self) -> None:
        super().__init__()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._bus = None
        self._first = True

    def open(self) -> None:
        try:
            __import__("dbus_next")
        except ImportError as exc:
            raise CaptureError("Нет библиотеки dbus-next: sudo pacman -S python-dbus-next") from exc
        # У потока захвата свой asyncio-цикл: dbus-next асинхронный
        self._loop = asyncio.new_event_loop()
        self._bus = self._loop.run_until_complete(self._connect())

    async def _connect(self):
        from dbus_next import BusType, Message
        from dbus_next.aio import MessageBus

        bus = await MessageBus(bus_type=BusType.SESSION).connect()
        # Подписываемся на сигналы Response всех наших запросов к portal
        await bus.call(Message(
            destination="org.freedesktop.DBus", path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus", member="AddMatch", signature="s",
            body=["type='signal',interface='org.freedesktop.portal.Request',member='Response'"]))
        return bus

    def grab(self) -> QImage:
        timeout = 90 if self._first else 15  # первый раз даём время ответить на диалог разрешения
        try:
            data = self._loop.run_until_complete(asyncio.wait_for(self._screenshot(), timeout))
        except asyncio.TimeoutError as exc:
            raise CaptureError("xdg-desktop-portal не ответил. Установлен ли xdg-desktop-portal-kde / "
                               "-gnome / -hyprland / -wlr для вашего окружения?") from exc
        self._first = False
        image = QImage.fromData(data)
        if image.isNull():
            raise CaptureError("Portal вернул повреждённое изображение")
        self.geometry = (0, 0, image.width(), image.height())
        return image.convertToFormat(QImage.Format.Format_RGB888)

    async def _screenshot(self) -> bytes:
        from dbus_next import Message, MessageType, Variant

        bus = self._bus
        token = "asa_" + uuid.uuid4().hex
        sender = bus.unique_name.lstrip(":").replace(".", "_")
        handles = {f"{self.OBJECT_PATH}/request/{sender}/{token}"}  # путь Request по спецификации
        future = asyncio.get_running_loop().create_future()

        def on_message(msg):
            if (msg.message_type == MessageType.SIGNAL and msg.member == "Response"
                    and msg.path in handles and not future.done()):
                future.set_result(msg.body)

        bus.add_message_handler(on_message)
        try:
            reply = await bus.call(Message(
                destination=self.BUS_NAME, path=self.OBJECT_PATH,
                interface="org.freedesktop.portal.Screenshot", member="Screenshot", signature="sa{sv}",
                body=["", {"handle_token": Variant("s", token), "interactive": Variant("b", False)}]))
            if reply.message_type == MessageType.ERROR:
                detail = reply.body[0] if reply.body else ""
                raise CaptureError(f"Portal: {reply.error_name} {detail}".strip())
            handles.add(reply.body[0])  # старые версии portal могут вернуть другой путь
            code, results = await future
        finally:
            bus.remove_message_handler(on_message)

        if code == 1:
            raise CaptureError("Скриншот отклонён. Разрешите приложению делать снимки экрана "
                               "в настройках KDE/GNOME и попробуйте снова.")
        if code != 0:
            raise CaptureError(f"Portal завершил запрос с кодом {code}")
        path = Path(unquote(urlparse(results["uri"].value).path))
        try:
            return path.read_bytes()
        finally:
            path.unlink(missing_ok=True)  # не засоряем ~/Pictures кадрами

    def close(self) -> None:
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = None
        if self._loop is not None:
            self._loop.close()
            self._loop = None


class GrimBackend(CaptureBackend):
    """grim (wlr-screencopy): Hyprland, Sway, river и др. wlroots-композиторы.

    Режим «область» = `grim -g "$(slurp)" -`: slurp спрашивается один раз при старте,
    дальше выбранная область захватывается каждым кадром.
    KDE и GNOME протокол wlr-screencopy не поддерживают — там используйте portal.
    """

    def __init__(self, select_region: bool = False) -> None:
        super().__init__()
        self._select_region = select_region
        self._region: str | None = None
        self.name = "grim + slurp" if select_region else "grim"

    def open(self) -> None:
        if not shutil.which("grim"):
            raise CaptureError("grim не установлен: sudo pacman -S grim")
        if self._select_region:
            if not shutil.which("slurp"):
                raise CaptureError("slurp не установлен: sudo pacman -S slurp")
            result = subprocess.run(["slurp"], capture_output=True, text=True, timeout=120)
            region = result.stdout.strip()
            if result.returncode != 0 or not region:
                raise CaptureError("Выбор области отменён")
            self._region = region  # формат slurp: "X,Y WxH"
            xy, wh = region.split()
            x, y = (int(v) for v in xy.split(","))
            w, h = (int(v) for v in wh.split("x"))
            self.geometry = (x, y, w, h)

    def grab(self) -> QImage:
        cmd = ["grim", "-t", "ppm"]  # PPM быстрее PNG: grim не тратит время на сжатие
        if self._region:
            cmd += ["-g", self._region]
        cmd.append("-")              # «-» = отдать картинку в stdout
        result = subprocess.run(cmd, capture_output=True, timeout=10)
        if result.returncode != 0:
            err = result.stderr.decode(errors="replace").strip() or f"код {result.returncode}"
            raise CaptureError(f"grim: {err}")
        image = QImage.fromData(result.stdout, "PPM")
        if image.isNull():
            raise CaptureError("grim вернул пустое изображение")
        if not self._region:
            self.geometry = (0, 0, image.width(), image.height())
        return image.convertToFormat(QImage.Format.Format_RGB888)


class MssBackend(CaptureBackend):
    """mss — быстрый захват через X11 (на Wayland даёт чёрный экран)."""

    name = "mss (Windows/X11)"

    def __init__(self, monitor_index: int = 1, reject_black: bool = False) -> None:
        super().__init__()
        self.monitor_index = monitor_index
        self._reject_black = reject_black   # на Wayland mss часто отдаёт чёрный кадр
        self.last_buffer: np.ndarray | None = None  # держим буфер живым, пока на него ссылается QImage
        self._sct = None

    def open(self) -> None:
        import mss
        self._sct = getattr(mss, "MSS", mss.mss)()

    def grab(self) -> QImage:
        monitors = self._sct.monitors
        mon = monitors[self.monitor_index if 0 <= self.monitor_index < len(monitors) else 0]
        region = (0, 0, mon["width"], mon["height"])
        shot = self._sct.grab((mon["left"] + region[0], mon["top"] + region[1],
                               mon["left"] + region[2], mon["top"] + region[3]))
        w, h = shot.size
        self.geometry = (mon["left"], mon["top"], w, h)
        # numpy.asarray-«вид» на raw-буфер mss — без копирования…
        bgra = np.asarray(shot.raw, dtype=np.uint8).reshape(h, w, 4)
        # …BGRA → RGB одной векторной операцией. Это единственная копия: перестановку
        # каналов без копии сделать нельзя (иначе пришлось бы отдавать Format_RGB32).
        rgb = np.ascontiguousarray(bgra[:, :, 2::-1])
        self.last_buffer = rgb
        if self._reject_black:
            self._reject_black = False       # проверяем только первый кадр
            if rgb[::16, ::16].max() < 8:
                raise CaptureError("mss вернул чёрный кадр (Wayland). Установите grim или xdg-desktop-portal")
        return QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888)

    def close(self) -> None:
        if self._sct is not None:
            self._sct.close()
            self._sct = None



def backend_candidates(mode: str, monitor_index: int) -> list[CaptureBackend]:
    """«auto»: X11 → mss (→ grim); Wayland → grim (wlroots) → portal (KDE/GNOME) → mss (XWayland)."""
    if os.name == "nt":
        return [MssBackend(monitor_index)]
    if mode == "mss":
        return [MssBackend(monitor_index)]
    if mode == "grim":
        return [GrimBackend()]
    if mode == "grim_slurp":
        return [GrimBackend(select_region=True)]
    if mode == "portal":
        return [PortalBackend()]
    if is_wayland():
        return [GrimBackend(), PortalBackend(), MssBackend(monitor_index, reject_black=True)]
    return [MssBackend(monitor_index), GrimBackend()]


class ScreenCaptureWorker(QThread):
    """Захват экрана с целевым FPS. Полный кадр → FrameStore (для записи), превью → сигнал (для UI)."""

    frame_ready = pyqtSignal(QImage)
    backend_selected = pyqtSignal(str)
    fps_measured = pyqtSignal(float)      # реальный FPS захвата
    error = pyqtSignal(str)
    privacy_changed = pyqtSignal(bool)

    def __init__(self, store: FrameStore, mode: str = "auto", monitor_index: int = 1,
                 fps: int = DEFAULT_FPS, parent=None) -> None:
        super().__init__(parent)
        self._store = store
        self._mode = mode
        self._monitor_index = monitor_index
        self._fps = fps
        self._stop = threading.Event()
        self.privacy = PrivacyGuard()
        self.input_tracker = None

    def set_fps(self, fps: int) -> None:
        self._fps = max(MIN_FPS, min(MAX_FPS, int(fps)))  # меняется на лету

    def request_stop(self) -> None:
        self._stop.set()

    def _open_backend(self) -> tuple[CaptureBackend, QImage]:
        errors = []
        for backend in backend_candidates(self._mode, self._monitor_index):
            try:
                backend.open()
                return backend, backend.grab()
            except Exception as exc:  # noqa: BLE001
                errors.append(f"• {backend.name}: {exc}")
                backend.close()
        raise CaptureError("Не удалось запустить захват экрана:\n" + "\n".join(errors))

    def run(self) -> None:
        backend: CaptureBackend | None = None
        linux_windows = ActiveWindowProbe() if os.name != "nt" else None
        privacy_paused = False
        try:
            backend, image = self._open_backend()
            log.info("Захват: %s", backend.name)
            self.backend_selected.emit(backend.name)
            frames, fps_timer = 0, time.perf_counter()
            while not self._stop.is_set():
                t0 = time.perf_counter()
                before = foreground()
                if linux_windows:
                    before['title'] = linux_windows.poll() or ''
                if self.privacy.blocked(before):
                    if not privacy_paused:
                        privacy_paused = True
                        self.privacy_changed.emit(True)
                    # Never publish a stale or secret frame to preview/chat/recorder.
                    self._store.clear()
                    image = None
                    blank = QImage(640, 360, QImage.Format.Format_RGB888)
                    blank.fill(0)
                    self.frame_ready.emit(blank)
                    self._stop.wait(.2)
                    continue
                # Discard the initial probe frame: it predates the privacy check.
                image = backend.grab()
                after = foreground()
                if linux_windows:
                    # Recheck without the normal polling cache around a capture.
                    linux_windows._last_poll = 0
                    after['title'] = linux_windows.poll() or ''
                if self.privacy.blocked(after) or before['window_id'] != after['window_id']:
                    self._store.clear()
                    image = None
                    self._stop.wait(.1)
                    continue
                if privacy_paused:
                    privacy_paused = False
                    self.privacy_changed.emit(False)
                metadata = dict(after, idle_seconds=self.input_tracker.idle() if self.input_tracker else idle_seconds())
                self._store.update(Frame(image, backend.geometry, time.time(),
                                         getattr(backend, "last_buffer", None), metadata))
                # Превью — отдельная копия со своим буфером, безопасна для GUI-потока
                if image.width() > PREVIEW_MAX_WIDTH:
                    preview = image.scaledToWidth(PREVIEW_MAX_WIDTH, Qt.TransformationMode.FastTransformation)
                else:
                    preview = image.copy()
                self.frame_ready.emit(preview)
                image = None

                frames += 1
                now = time.perf_counter()
                if now - fps_timer >= 1.0:
                    self.fps_measured.emit(frames / (now - fps_timer))
                    frames, fps_timer = 0, now
                delay = 1.0 / self._fps - (time.perf_counter() - t0)
                if delay > 0:
                    self._stop.wait(delay)
        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc) if isinstance(exc, CaptureError) else f"{type(exc).__name__}: {exc}")
        finally:
            if backend is not None:
                backend.close()
            self._store.clear()


# =====================================================================
#  Keyframe Detection → JPEG на диск + строка в SQLite
# =====================================================================
class BackgroundRecorder(QThread):
    """Сохраняет только ключевые кадры. Сжатие и запись на диск идут в этом потоке —
    ни захват, ни UI не ждут диска."""

    keyframe_saved = pyqtSignal(int, str)   # кадров за сессию, причина
    error = pyqtSignal(str)

    REASONS = {"resume": "возобновление ввода", "click": "клик", "window": "смена окна", "mouse": "движение мыши", "interval": "таймер 3 с"}

    def __init__(self, store: FrameStore, db: DBManager, mouse: MouseTracker, parent=None) -> None:
        super().__init__(parent)
        self._store = store
        self._db = db
        self._mouse = mouse
        self._windows = ActiveWindowProbe()
        self.session_id = db.current_session
        self.sampler = SmartSampler()
        self._stop = threading.Event()

    def request_stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        saved, last_save, last_pos = 0, 0.0, None
        last_idle = 0.
        last_frame_ts = 0.
        last_window = self._windows.poll()
        self._mouse.drain_clicks()  # клики до старта записи не нужны
        try:
            while not self._stop.wait(RECORDER_POLL_SEC):
                frame = self._store.frame()
                if frame is None:
                    continue
                if frame.timestamp <= last_frame_ts:
                    continue
                last_frame_ts = frame.timestamp
                now = time.monotonic()
                pos = self._mouse.position()
                clicks = self._mouse.drain_clicks()
                meta = frame.metadata or {}
                window = meta.get('title') or self._windows.poll()
                idle = meta.get('idle_seconds', self._mouse.idle())
                resumed = last_idle >= 15 and idle < 2
                last_idle = idle

                reason = None
                if resumed:
                    reason = "resume"
                elif clicks:
                    reason, pos = "click", clicks[-1]
                elif window != last_window:
                    reason = "window"
                elif pos and last_pos and math.dist(pos, last_pos) > KEYFRAME_MOUSE_PX:
                    reason = "mouse"
                elif now - last_save > KEYFRAME_INTERVAL_SEC:
                    reason = "interval"
                if reason is None:
                    continue

                if now - last_save < 0.75 and reason not in ('window', 'resume'):
                    continue
                img = Image.fromarray(frame.as_array())
                if not self.sampler.accept(img, now, force=reason in ('window', 'resume')):
                    continue
                self._save(frame, pos, window, is_click=(reason == "click"), reason=reason)
                saved += 1
                last_save, last_pos, last_window = now, pos, window
                self.keyframe_saved.emit(saved, reason)
        except Exception as exc:  # noqa: BLE001
            self.error.emit(f"Запись: {type(exc).__name__}: {exc}")
        finally:
            self._db.close_thread_connection()

    def _save(self, frame: Frame, pos, window: str | None, is_click: bool, reason="interval") -> None:
        img = Image.fromarray(frame.as_array())          # одна копия — только для ключевых кадров
        img.thumbnail(KEYFRAME_MAX_SIZE, Image.Resampling.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=JPEG_QUALITY, optimize=False)
        data = buf.getvalue()
        absolute, rel = self._db.new_image_path(frame.timestamp)
        if absolute.exists():                            # два кадра в одну миллисекунду
            absolute = absolute.with_name(f"{absolute.stem}_{uuid.uuid4().hex[:4]}.jpg")
            rel = str(Path(rel).with_name(absolute.name).as_posix())
        meta = dict(frame.metadata or {}, title=window or '', process=(frame.metadata or {}).get('process') or self._windows.process_name,
                    is_click=is_click, mouse_position=pos, sample_reason=reason)
        self._store.rolling.append(frame.timestamp, data, meta)
        absolute.write_bytes(data)
        self._db.add_frame(frame.timestamp, rel, pos[0] if pos else None, pos[1] if pos else None,
                           window, is_click, len(data), process_name=meta.get('process',''),
                           session_id=self.session_id, idle_seconds=meta.get('idle_seconds',0), sample_reason=reason)
