#!/usr/bin/env python3
"""Oculus — desktop screen-context assistant entry point.

    pip install -r requirements.txt
    python main.py [--source auto|mss|grim|grim_slurp|portal] [--minutes 15]
"""

from __future__ import annotations

import argparse
import sys


def check_dependencies() -> None:
    missing = []
    for module, package in (("PyQt6", "PyQt6"), ("PIL", "Pillow"), ("numpy", "numpy")):
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
    if missing:
        sys.exit(f"Missing required packages: {', '.join(missing)}\nRun: pip install -r requirements.txt")


def parse_args(argv: list[str]) -> argparse.Namespace:
    from config import ANALYZE_MINUTES
    p = argparse.ArgumentParser(description="Oculus: minimal AI screen-context assistant")
    p.add_argument("--source", default="auto", choices=["auto", "mss", "grim", "grim_slurp", "portal"],
                   help="capture backend: auto = mss on Windows/X11, grim/portal on Wayland")
    p.add_argument("--monitor", type=int, default=1, help="monitor index for mss (0 = all monitors)")
    p.add_argument("--minutes", type=int, default=ANALYZE_MINUTES, help="analysis window in minutes")
    p.add_argument("--data-dir", help="data directory (Windows: LocalAppData/Oculus; Linux: ./data)")
    p.add_argument("--provider", choices=["gemini", "qwen", "deepseek", "claude"], help="AI provider")
    p.add_argument("--qwen-url", help="OpenAI-compatible base URL, e.g. http://localhost:11434/v1")
    p.add_argument("--qwen-model", help="vision model name, e.g. qwen2.5vl:7b")
    p.add_argument("--qwen-local", help="local transformers model ID or path")
    p.add_argument("--offline", action="store_true", help="disable cloud requests; local transformers only")
    p.add_argument("--no-ai", action="store_true", help="launch in recording-only mode")
    p.add_argument("--smoke-test", type=float, metavar="SEC", help=argparse.SUPPRESS)
    return p.parse_args(argv)


def _install_crash_log(data_dir) -> None:
    import faulthandler
    import traceback
    from pathlib import Path
    try:
        folder = Path(data_dir).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        log_file = (folder / "crash.log").open("a", encoding="utf-8")
        faulthandler.enable(file=log_file, all_threads=True)
        prev_hook = sys.excepthook

        def _hook(exc_type, exc_value, exc_tb):
            traceback.print_exception(exc_type, exc_value, exc_tb, file=log_file)
            log_file.flush()
            prev_hook(exc_type, exc_value, exc_tb)

        sys.excepthook = _hook
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    from platform_context import enable_dpi_awareness, set_windows_app_id
    from config import APP_ID, APP_NAME, APP_USER_MODEL_ID, DATA_DIR, __version__, log

    _install_crash_log(DATA_DIR)

    set_windows_app_id(APP_USER_MODEL_ID)
    enable_dpi_awareness()
    check_dependencies()
    args = parse_args(sys.argv[1:] if argv is None else argv)

    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication

    from db_manager import DBManager
    from qwen_vl import QwenVL
    from ui_main import MainWindow, apply_theme, load_app_icon

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app_icon = load_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    apply_theme(app)

    db = DBManager(args.data_dir or DATA_DIR)
    from settings import load_settings
    cfg = load_settings(db.data_dir)
    if args.no_ai:
        qwen = QwenVL(url="", local_model="", autodetect=False)
        qwen.url = qwen.local_model = ""
    else:
        from providers import profiles_from_settings, environment_key
        offline = args.offline or cfg.get("offline", False)
        profiles = profiles_from_settings(cfg)
        provider = args.provider or (
            "qwen" if args.qwen_url or args.qwen_local
            else cfg.get("provider", "gemini" if environment_key("gemini") else "qwen")
        )
        profile = profiles[provider]
        qwen = QwenVL(
            provider=provider,
            url=args.qwen_url or profile.get("url"),
            model=args.qwen_model or profile.get("model"),
            api_key=environment_key(provider) or profile.get("api_key"),
            local_model=args.qwen_local or cfg.get("local_model", ""),
            offline=offline,
            autodetect=not offline,
        )
        qwen._profiles = profiles
    for key, default in [
        ("request_timeout", 60),
        ("local_timeout", 120),
        ("max_response_tokens", 1200),
        ("disable_thinking", True),
    ]:
        setattr(qwen, key, cfg.get(key, default))
    log.info("%s %s · data: %s · %s", APP_NAME, __version__, db.data_dir, qwen.describe())

    window = MainWindow(db, qwen, source=args.source, monitor=args.monitor, minutes=max(1, args.minutes))
    if not app_icon.isNull():
        window.setWindowIcon(app_icon)
    window.show()

    if args.smoke_test:
        def step_record():
            window.set_session_goal("Smoke test: verify capture")
            window.start_recording()

        def step_analyze():
            window.start_analysis()

        def step_ask():
            window._on_user_message("What did I do in the last few minutes?")

        QTimer.singleShot(300, step_record)
        QTimer.singleShot(int(args.smoke_test * 1000 * 0.6), step_analyze)
        QTimer.singleShot(int(args.smoke_test * 1000 * 0.8), step_ask)
        QTimer.singleShot(int(args.smoke_test * 1000), window.close)

    code = app.exec()
    db.close_thread_connection()
    return code


if __name__ == "__main__":
    sys.exit(main())
