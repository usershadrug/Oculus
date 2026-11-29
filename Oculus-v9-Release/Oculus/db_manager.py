"""Thread-local SQLite/WAL storage with additive legacy-schema migration.

Frames, summaries, goal-scoped sessions, semantic observations, reports and checkpoints.
"""

from __future__ import annotations

import os
import json
import time
import sqlite3
import threading
from pathlib import Path

from config import DATA_DIR, DB_FILENAME, FRAMES_DIRNAME

SCHEMA = """
CREATE TABLE IF NOT EXISTS frames (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp           REAL    NOT NULL,          -- unix-время, секунды
    image_path          TEXT    NOT NULL,          -- путь к JPEG относительно папки данных
    mouse_x             INTEGER,
    mouse_y             INTEGER,
    active_window_title TEXT,
    is_click            INTEGER NOT NULL DEFAULT 0 -- bool
);
CREATE INDEX IF NOT EXISTS idx_frames_ts ON frames(timestamp);

CREATE TABLE IF NOT EXISTS summaries (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    segment_start REAL NOT NULL,
    segment_end   REAL NOT NULL,
    description   TEXT NOT NULL,
    source        TEXT NOT NULL DEFAULT 'qwen',    -- qwen | local (без модели)
    frame_count   INTEGER NOT NULL DEFAULT 0       -- сколько кадров было в сегменте при анализе
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_summaries_start ON summaries(segment_start);
"""


class DBManager:
    def __init__(self, data_dir: Path | str = DATA_DIR) -> None:
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.frames_dir = self.data_dir / FRAMES_DIRNAME
        self.db_path = self.data_dir / DB_FILENAME
        self.frames_dir.mkdir(parents=True, exist_ok=True)
        self.current_session = None
        self._local = threading.local()
        self._lock = threading.Lock()
        with self.connection() as conn:
            conn.executescript(SCHEMA)
            # Additive migrations preserve pre-0.8 databases.
            columns = {r[1] for r in conn.execute("PRAGMA table_info(frames)")}
            for name, dtype in [('process_name', 'TEXT'), ('session_id', 'INTEGER'),
                                ('idle_seconds', 'REAL'), ('sample_reason', 'TEXT')]:
                if name not in columns:
                    conn.execute(f'ALTER TABLE frames ADD COLUMN {name} {dtype}')
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY, started REAL NOT NULL, ended REAL,
                    goal TEXT NOT NULL, task_json TEXT NOT NULL, mode TEXT NOT NULL,
                    report TEXT, restorer TEXT);
                CREATE TABLE IF NOT EXISTS observations (
                    id INTEGER PRIMARY KEY, session_id INTEGER, timestamp REAL NOT NULL,
                    data TEXT NOT NULL, UNIQUE(session_id, timestamp));
                CREATE INDEX IF NOT EXISTS idx_frames_session ON frames(session_id, timestamp);
                CREATE INDEX IF NOT EXISTS idx_observations_session ON observations(session_id, timestamp);
                PRAGMA user_version=2;
            """)
        self._images_bytes = self._scan_images_size()

    # ---------- соединения ----------
    def connection(self) -> sqlite3.Connection:
        """Соединение текущего потока (создаётся при первом обращении)."""
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path, timeout=10)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = conn
        return conn

    def close_thread_connection(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    # ---------- кадры ----------
    def new_image_path(self, ts: float) -> tuple[Path, str]:
        """Абсолютный и относительный путь для нового JPEG: frames/ГГГГ-ММ-ДД/ЧЧММСС_мс.jpg"""
        import time as _t
        lt = _t.localtime(ts)
        rel = Path(FRAMES_DIRNAME) / _t.strftime("%Y-%m-%d", lt) / (
            _t.strftime("%H%M%S", lt) + f"_{int(ts * 1000) % 1000:03d}.jpg")
        absolute = self.data_dir / rel
        absolute.parent.mkdir(parents=True, exist_ok=True)
        return absolute, rel.as_posix()

    def resolve(self, image_path: str) -> Path:
        p = Path(image_path)
        return p if p.is_absolute() else self.data_dir / p

    def add_frame(self, ts: float, image_path: str, mouse_x, mouse_y, title: str | None,
                  is_click: bool, size_bytes: int = 0, process_name="", session_id=None,
                  idle_seconds=0., sample_reason="") -> int:
        conn = self.connection()
        cur = conn.execute(
            "INSERT INTO frames (timestamp, image_path, mouse_x, mouse_y, active_window_title, is_click,"
            " process_name, session_id, idle_seconds, sample_reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ts, image_path, mouse_x, mouse_y, title, int(bool(is_click)), process_name, session_id,
             idle_seconds, sample_reason))
        conn.commit()
        with self._lock:
            self._images_bytes += size_bytes
        return int(cur.lastrowid)

    def frames_between(self, t0: float, t1: float) -> list[dict]:
        rows = self.connection().execute(
            "SELECT * FROM frames WHERE timestamp BETWEEN ? AND ? ORDER BY timestamp", (t0, t1)).fetchall()
        return [dict(r) for r in rows]

    def frame_count(self) -> int:
        return self.connection().execute("SELECT COUNT(*) FROM frames").fetchone()[0]

    # ---------- summaries ----------
    def save_summary(self, start: float, end: float, description: str, source: str, frame_count: int) -> None:
        conn = self.connection()
        conn.execute("DELETE FROM summaries WHERE segment_start = ?", (start,))
        conn.execute("INSERT INTO summaries (segment_start, segment_end, description, source, frame_count)"
                     " VALUES (?, ?, ?, ?, ?)", (start, end, description, source, frame_count))
        conn.commit()

    def summary_index(self, t0: float, t1: float) -> dict[float, dict]:
        rows = self.connection().execute(
            "SELECT * FROM summaries WHERE segment_start BETWEEN ? AND ?", (t0, t1)).fetchall()
        return {r["segment_start"]: dict(r) for r in rows}

    def summaries_between(self, t0: float, t1: float) -> list[dict]:
        rows = self.connection().execute(
            "SELECT * FROM summaries WHERE segment_end >= ? AND segment_start <= ? ORDER BY segment_start",
            (t0, t1)).fetchall()
        return [dict(r) for r in rows]

    def all_summaries(self, limit: int = 2000) -> list[dict]:
        rows = self.connection().execute(
            "SELECT * FROM summaries ORDER BY segment_start DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows][::-1]

    def summaries_count(self) -> int:
        return self.connection().execute("SELECT COUNT(*) FROM summaries").fetchone()[0]

    # ---------- размер буфера ----------
    def _scan_images_size(self) -> int:
        total = 0
        for root, _dirs, files in os.walk(self.frames_dir):
            for name in files:
                try:
                    total += os.path.getsize(os.path.join(root, name))
                except OSError:
                    pass
        return total

    def buffer_bytes(self) -> int:
        """JPEG-файлы + сама БД (с WAL). Счётчик картинок ведётся в памяти — вызов дешёвый."""
        size = self._images_bytes
        for suffix in ("", "-wal"):
            try:
                size += os.path.getsize(str(self.db_path) + suffix)
            except OSError:
                pass
        return size

    # ---------- sessions / semantic evidence ----------
    def start_session(self, task, mode='copilot'):
        goal = str(task.get('goal', '')).strip()
        with self.connection() as conn:
            cur = conn.execute("INSERT INTO sessions(started,goal,task_json,mode) VALUES(?,?,?,?)",
                               (time.time(), goal, json.dumps(task, ensure_ascii=False), mode))
        self.current_session = int(cur.lastrowid)
        return self.current_session

    def end_session(self, session_id):
        with self.connection() as conn:
            conn.execute("UPDATE sessions SET ended=? WHERE id=?", (time.time(), session_id))
        if self.current_session == session_id:
            self.current_session = None

    def session(self, session_id):
        row = self.connection().execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        return dict(row) if row else None

    def session_frames(self, session_id):
        return [dict(r) for r in self.connection().execute(
            "SELECT * FROM frames WHERE session_id=? ORDER BY timestamp", (session_id,))]

    def save_observation(self, session_id, timestamp, data):
        with self.connection() as conn:
            conn.execute("INSERT OR REPLACE INTO observations(session_id,timestamp,data) VALUES(?,?,?)",
                         (session_id, timestamp, json.dumps(data, ensure_ascii=False)))

    def observations(self, session_id):
        return [dict(json.loads(r['data']), timestamp=r['timestamp']) for r in self.connection().execute(
            "SELECT timestamp,data FROM observations WHERE session_id=? ORDER BY timestamp", (session_id,))]

    def save_report(self, session_id, markdown, restorer):
        with self.connection() as conn:
            conn.execute("UPDATE sessions SET report=?,restorer=? WHERE id=?",
                         (markdown, json.dumps(restorer, ensure_ascii=False), session_id))
        folder = self.data_dir / 'reports'
        folder.mkdir(exist_ok=True)
        path = folder / f'session-{session_id}.md'
        tmp = path.with_suffix('.tmp')
        tmp.write_text(markdown, encoding='utf-8')
        tmp.replace(path)
        return path

    def latest_restorer(self):
        row = self.connection().execute(
            "SELECT id,goal,restorer FROM sessions WHERE restorer IS NOT NULL ORDER BY started DESC LIMIT 1").fetchone()
        return dict(row, restorer=json.loads(row['restorer'])) if row else None

    def recent_sessions(self, limit=100):
        return [dict(r) for r in self.connection().execute(
            "SELECT id,started,ended,goal FROM sessions ORDER BY started DESC LIMIT ?", (limit,))]
