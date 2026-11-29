# Oculus

Oculus is a minimal, iOS-inspired desktop screen-context assistant with soft Liquid Glass styling, animated ambient lighting, and multi-provider AI vision support.

## Highlights

- **Fixed 15 FPS capture** — zero FPS clutter in settings or CLI.
- **In-window AI setup** — open Settings (`⚙`) inside the app, choose **Gemini**, **Qwen**, **DeepSeek**, or **Claude**, enter your API key, and click **Connect & Test**.
- **Animated ambient lighting** — starts in neutral white & cool gray; smoothly transitions to your connected AI model's signature color with a luminous pulse upon connection.
- **Custom minimal title bar** — frameless iOS-inspired window chrome with drag, resize, minimize, maximize, and close controls.
- **Soft Liquid Glass UI** — 100% English interface with iOS-style typography, crisp Oculus app/taskbar icon, and interactive pointer/hover feedback.
- **Windows desktop installer** — double-click `Install_Oculus.bat` for a clean Google-style Windows setup wizard that installs Oculus to `%LOCALAPPDATA%\Programs\Oculus`, creates Desktop & Start Menu shortcuts with the Oculus icon, and registers it in Windows Installed Apps.

## Quick Start (Windows)

1. Install **Python 3.10–3.12 (64-bit)** from python.org (check **Add Python to PATH**).
2. Double-click **`Install_Oculus.bat`** (graphical installer) or run `install.bat` followed by `run.bat`.
3. Open **Settings (⚙)** inside Oculus, select your AI provider, paste your API key, and click **Connect & Test**.

To build a standalone `.exe` with PyInstaller:

```powershell
powershell -ExecutionPolicy Bypass -File .\installer\build_exe.ps1
```

## Quick Start (Linux)

```bash
./install.sh
./run.sh
```

## Privacy & Safety

- Screen access starts only after you press **Start Recording**.
- **Privacy Guard** pauses capture automatically for private apps and window titles.
- Connection testing uses a synthetic test image — never your screen.
- Suggested actions and commands always require explicit confirmation.
