"""Bounded, privacy-filtered context and perceptual frame sampling."""
from __future__ import annotations
from collections import deque
from dataclasses import dataclass
from fnmatch import fnmatchcase
import threading
import time
import numpy as np

DEFAULT_PRIVACY = {
    'processes': ['*keepass*', '*1password*', '*bitwarden*', '*telegram*', '*signal*'],
    'titles': ['*password*', '*парол*', '*банк*', '*bank*', '*private browsing*', '*инкогнито*'],
    'action': 'pause',
}

class PrivacyGuard:
    def __init__(self, settings=None):
        values = settings or {}
        self.rules = {**DEFAULT_PRIVACY, **values.get('privacy', {})}

    def blocked(self, meta):
        if not meta.get('verified', True):
            return True
        return any(fnmatchcase(str(meta.get(field, '')).casefold(), pattern.casefold())
                   for field, key in [('process', 'processes'), ('title', 'titles')]
                   for pattern in self.rules.get(key, []) if pattern)


class SmartSampler:
    """64-bit DCT pHash; forced window/resume event; static heartbeat at 60s."""
    def __init__(self, threshold=6, heartbeat=60):
        self.threshold, self.heartbeat = threshold, heartbeat
        self.last_hash, self.last_time = None, 0
        k, n = np.arange(8)[:, None], np.arange(32)[None, :]
        self.dct = np.cos(np.pi / 32 * (n + .5) * k)

    def fingerprint(self, image):
        a = np.asarray(image.convert('L').resize((32, 32)), dtype=float)
        low = self.dct @ a @ self.dct.T
        # Exclude DC, whose scale depends on brightness.
        values = low.ravel()[1:]
        return values > np.median(values)

    def accept(self, image, now=None, force=False):
        now = time.monotonic() if now is None else now
        current = self.fingerprint(image)
        accept = (force or self.last_hash is None or
                  np.count_nonzero(current != self.last_hash) > self.threshold or
                  now - self.last_time >= self.heartbeat)
        if accept:
            self.last_hash, self.last_time = current, now
        return accept


@dataclass(frozen=True)
class ContextFrame:
    timestamp: float
    jpeg: bytes
    metadata: dict


class RollingBuffer:
    def __init__(self, seconds=300, max_bytes=64 * 1024 * 1024, max_frames=600):
        self.seconds, self.max_bytes, self.max_frames = seconds, max_bytes, max_frames
        self._items, self._bytes = deque(), 0
        self._lock = threading.Lock()

    def _prune(self, now):
        while self._items and (now - self._items[0].timestamp > self.seconds or
                               self._bytes > self.max_bytes or len(self._items) > self.max_frames):
            self._bytes -= len(self._items.popleft().jpeg)

    def append(self, timestamp, jpeg, metadata):
        with self._lock:
            self._items.append(ContextFrame(timestamp, jpeg, dict(metadata)))
            self._bytes += len(jpeg)
            self._prune(timestamp)

    def snapshot(self, limit=12):
        with self._lock:
            self._prune(time.time())
            items = list(self._items)
        if len(items) > limit:
            indexes = np.linspace(0, len(items)-1, limit, dtype=int)
            items = [items[i] for i in indexes]
        return items

    def clear(self):
        with self._lock:
            self._items.clear()
            self._bytes = 0
