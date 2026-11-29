<div align="center">
  <img src="assets/brand/oculus-icon-256.png" alt="Oculus Logo" width="104" height="104" />

  <h1>Oculus</h1>

  <p>
    <strong>Desktop AI assistant that sees your screen, remembers sessions, and protects you in real time.</strong>
  </p>

  <p>
    <a href="#-installation">
      <img src="https://img.shields.io/badge/%E2%AC%87%20%20Download%20Oculus-161b22?style=flat&labelColor=161b22" alt="Download Oculus" height="28" />
    </a>
    &nbsp;
    <a href="#-features">
      <img src="https://img.shields.io/badge/%E2%97%89%20%20Features-1f242d?style=flat&labelColor=1f242d" alt="Features" height="28" />
    </a>
    &nbsp;
    <a href="#-architecture">
      <img src="https://img.shields.io/badge/%E2%97%88%20%20Architecture-1f242d?style=flat&labelColor=1f242d" alt="Architecture" height="28" />
    </a>
    &nbsp;
    <a href="https://github.com/usershadrug/Oculus/releases">
      <img src="https://img.shields.io/badge/%E2%9C%A6%20%20Releases-1f242d?style=flat&labelColor=1f242d" alt="Releases" height="28" />
    </a>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Python-3.10+-21262d?style=flat&logo=python&logoColor=dce4f2" alt="Python 3.10+" />
    <img src="https://img.shields.io/badge/UI-PySide6-21262d?style=flat&logo=qt&logoColor=dce4f2" alt="PySide6" />
    <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-21262d?style=flat" alt="Windows & Linux" />
    <img src="https://img.shields.io/badge/License-MIT-21262d?style=flat" alt="MIT License" />
  </p>
</div>

---

## ✦ Why Oculus?

Stop repeating the endless **Screenshot → Copy → Paste → Explain** loop.

**Oculus** runs locally on your machine, understands what is on your screen at 15 FPS, and assists directly inside your workflow — from debugging code to warning you before a risky click.

---

## ◉ Features

| Symbol | Capability | Description |
| :---: | :--- | :--- |
| **◉** | **Screen Vision (15 FPS)** | Understands any open application in real time without manual screenshots. |
| **◫** | **Always-on-Top Mini Widget** | Compact floating liquid-glass chat that stays above your windows without interrupting focus. |
| **◈** | **Session Memory** | Stores task history and generates session reports locally in **SQLite**. |
| **◎** | **Goal Guidance** | Set a target and let Oculus suggest the next step whenever you get stuck. |
| **⛨** | **Threat Protection** | Detects suspicious downloads and unsafe pages before you click. |
| **⚿** | **Privacy Guard** | Automatically pauses on sensitive windows (password managers, banking) and stops instantly via `Ctrl + Shift + Q`. |

---

## ❖ Supported Models

Connect your preferred cloud provider with a single API key, or run **100% offline** with a local model:

- **▸ Google Gemini** — fast multimodal screen understanding
- **▸ Qwen / Qwen-VL** — cloud mode or fully local offline inference
- **▸ DeepSeek** — code-focused reasoning and debugging
- **▸ Anthropic Claude** — deep analysis for complex tasks

---

## ↓ Installation

### Windows (One-Click)

Download the release and run the installer:

```bat
.\Install_Oculus.bat
```

Or via PowerShell:

```powershell
.\install.ps1
.\run.ps1
```

### Linux

```bash
chmod +x install.sh run.sh
./install.sh
./run.sh
```

### Manual Setup (Python 3.10+)

```bash
pip install -r requirements.txt
python main.py
```

---

## ⚿ Privacy First

Frame capture, filtering, and session storage stay **local on your device**:

- **Privacy Guard** automatically pauses capture when sensitive apps are focused.
- **`Ctrl + Shift + Q`** immediately halts recording and assistant activity.
- Switch to the local **`qwen_vl.py`** backend for completely offline operation.

---

## ◈ Architecture

Local processing pipeline:

```text
[ Screen Capture 15 FPS ] ──▶ [ Privacy Guard ] ──▶ [ Local SQLite Memory ] ──▶ [ AI Provider ]
       recorder.py               Filtering               db_manager.py           providers.py
```

```text
Oculus/
├── main.py               # Application entry point
├── ui_main.py            # Main UI & floating Mini Widget (PySide6)
├── recorder.py           # 15 FPS screen capture & Privacy Guard
├── live_assistant.py     # Real-time assistance & goal tracking
├── chat_engine.py        # Conversation & context engine
├── providers.py          # Gemini, Qwen, DeepSeek, Claude integrations
├── qwen_vl.py            # Local offline vision-language model
├── db_manager.py         # Local session database (SQLite)
├── session_report.py     # Automated session reports
├── assets/               # Icons and brand assets
└── installer/            # Windows installation scripts
```

---

<div align="center">
  <sub>Built for Windows & Linux · Open Source · <a href="https://github.com/usershadrug/Oculus">github.com/usershadrug/Oculus</a></sub>
</div>