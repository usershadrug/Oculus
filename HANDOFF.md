# Oculus handoff

## Source request and goal

Continue the existing AI Screen Agent project as **Oculus**. The requested product direction is a fixed 15 FPS capture rate; an in-app model chooser for Gemini, Qwen, DeepSeek, and Claude with API setup; animated neutral/provider-colored lighting and a connected pulse; a minimal English iOS-inspired liquid-glass UI; custom title bar; functional buttons with polished hover/cursor states; a crisp supplied app/taskbar icon; and a simple Windows installation/launch experience. Preserve existing capture, privacy, and user-confirmed command safeguards.

## Repository and baseline

- GitHub repository: `usershadrug/Oculus`, private, default branch `main`.
- The repository was empty at the start of this work (size 0, no branches, no commits). It is being initialized from the user-provided `ai-screen-agent-v0.9-windows` source archive, not from a new application scaffold.
- Bootstrap commit confirmed: `bb3b67de4d8cc2644f75dc20a36d441663f14cec` (`docs: bootstrap Oculus repository`).
- Baseline import commit confirmed: `0e4e80aa763aa705b4cc698de1a9c1a1c6e4c016` (`chore: import existing AI Screen Agent v0.9 baseline`).
- Source baseline: Python/PyQt6 desktop app, Windows and Linux launch scripts, tests, `README.md`, and `TESTING.md`. Original v0.9 README is preserved as `docs/README-v0.9.md`.
- Supplied provider and Oculus artwork is preserved under `assets/brand/`; current titlebar reference under `assets/references/`.
- `.github/workflows/tests.yml` from the archive is not in the repository because GitHub requires the separate `workflow` scope. It was not changed in this stage; manual tests are used meanwhile.

## Plan

1. Import baseline and establish docs (complete).
2. Inspect architecture/provider settings and run baseline tests (complete; UI tests were initially blocked until Qt libraries were installed in the sandbox).
3. Fix capture to 15 FPS and remove user-facing FPS controls (complete).
4. Add provider profiles and API transports for Gemini, Qwen, DeepSeek, and Claude (complete).
5. Redesign Settings as an in-window provider picker/panel; add connected-state pulse and provider-colored lighting (complete).
6. Redesign the main window as an English, minimal iOS-inspired liquid-glass UI with animated background and custom title bar; audit interactions and accessibility.
7. Integrate a crisp Oculus app/taskbar icon and Windows packaging/installer.
8. Run final tests, inspect diff, finalize release docs, and perform Windows acceptance.

## Current state

- Latest code commit confirmed on `main`: `c506a768d649f0d0031cf8a4f85954bc3653e814` (`feat: add in-app provider settings and connection feedback`), parent `76b34464eeae0e0c97d4b3d4ee568520ff602ae4`.
- Earlier checkpoints: bootstrap `bb3b67de4d8cc2644f75dc20a36d441663f14cec`; source import `0e4e80aa763aa705b4cc698de1a9c1a1c6e4c016`; fixed 15 FPS `c4b7feadd367279422c0edd2c2ec1977fa3ff4e6`; provider transports `df1f671b065cf8bc0aa3cf65eee169f8dfadfcca`.
- Completed and pushed: existing v0.9 source/assets; fixed 15 FPS with old FPS controls/CLI option removed; provider profiles/transports for Gemini, Qwen, DeepSeek, and Claude; an in-window Settings overlay with provider logo cards and masked API-key input; synthetic-image API testing; connected/error feedback; neutral initial glow and provider-colored glow with a short connection pulse.
- Current verification: `QT_QPA_PLATFORM=offscreen /tmp/oculus-test-venv/bin/python -m unittest discover -s tests -v` — **68 passed, 2 skipped** (real-X11 tests require a disposable X server); `python -m compileall -q .` and `git diff --check` pass.
- Current code-stage files: `appearance.py`, `settings.py`, `ui_main.py`, and `tests/test_ui_v09.py`. README/TASKS/HANDOFF are included in the follow-up documentation checkpoint.
- Architecture: Python/PyQt6 desktop application. `main.py` loads persisted provider profiles; `providers.py` stores defaults and environment-variable mappings; `qwen_vl.py` owns backend selection and provider transports; `settings.py` now implements an embedded child-widget overlay, provider cards, and local profile/key storage.
- Technologies: Python 3.10–3.12 target, PyQt6, urllib HTTP clients, Pillow, SQLite, unittest.
- Partial: the Settings panel and its connection feedback are complete, but the main dashboard still contains Russian copy and keeps the native title bar. The ambient background is not yet continuously drifting/animated; only the connection-success pulse runs. The supplied Oculus mark is not yet the app/taskbar icon.
- Known limitations: no native Windows run, no live-provider acceptance using real API keys, and no installer/package validation. The CI workflow remains absent pending GitHub `workflow` scope. API keys must not be added to source or commits; the existing save-key option stores them unencrypted and remains opt-in.

## Next concrete step

Redesign the main dashboard in English with the minimal iOS-inspired liquid-glass direction. Add smooth ambient drift/gradient animation with neutral white/gray lighting before a provider is verified, reduced-motion handling, and a custom title bar. Preserve the current capture/privacy safeguards and audit every visible button, hover state, cursor, keyboard focus, and responsive layout.
