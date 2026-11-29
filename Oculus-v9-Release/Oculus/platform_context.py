"""OS metadata only: never record pressed keys or clipboard contents."""
from __future__ import annotations
import os
import time


def foreground() -> dict:
    if os.name != 'nt':
        return {'title': '', 'process': '', 'window_id': 0, 'verified': True}
    import ctypes
    from ctypes import wintypes
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    hwnd = user.GetForegroundWindow()
    if not hwnd:
        return {'title': '', 'process': '', 'window_id': 0, 'verified': False}
    buf = ctypes.create_unicode_buffer(user.GetWindowTextLengthW(hwnd) + 1)
    user.GetWindowTextW(hwnd, buf, len(buf))
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        import psutil
        process = psutil.Process(pid.value).name()
    except Exception:
        return {'title': buf.value, 'process': '', 'window_id': int(hwnd), 'verified': False}
    return {'title': buf.value, 'process': process, 'window_id': int(hwnd), 'verified': True}


def idle_seconds(fallback: float = 0.0) -> float:
    if os.name != 'nt':
        return max(0, time.monotonic() - fallback) if fallback else 0.0
    import ctypes
    from ctypes import wintypes
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [('cbSize', wintypes.UINT), ('dwTime', wintypes.DWORD)]
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0  # fail closed for quiet notifications
    ctypes.windll.kernel32.GetTickCount.restype = wintypes.DWORD
    return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xffffffff) / 1000


def set_windows_app_id(app_id: str = "Oculus.Desktop.App.1") -> None:
    """Bind the Windows taskbar button and pinned shortcut to Oculus's own icon."""
    if os.name == 'nt':
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except (AttributeError, OSError):
            pass


def enable_dpi_awareness():
    if os.name == 'nt':
        import ctypes
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except (AttributeError, OSError):
                pass

class WindowsHotkey:
    """RegisterHotKey owns a native message queue in its own thread; no UI access."""
    def __init__(self, callback, vk, modifiers=0x4006):  # NOREPEAT | CTRL | SHIFT
        import threading
        self.callback, self.vk, self.modifiers = callback, vk, modifiers
        self.stop_event, self.ready = threading.Event(), threading.Event()
        self.thread = None
        self.error = None

    def start(self):
        import threading
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self.ready.wait(2)
        return self.error is None and self.ready.is_set()

    def _run(self):
        import ctypes
        from ctypes import wintypes
        user = ctypes.WinDLL('user32', use_last_error=True)
        user.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                     wintypes.UINT, wintypes.UINT, wintypes.UINT]
        if not user.RegisterHotKey(None, 1, self.modifiers, self.vk):
            self.error = f'RegisterHotKey: {ctypes.get_last_error()}'
            self.ready.set()
            return
        self.ready.set()
        msg = wintypes.MSG()
        try:
            while not self.stop_event.wait(.03):
                while user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message == 0x0312 and msg.wParam == 1:
                        self.callback()
        finally:
            user.UnregisterHotKey(None, 1)

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=1)
