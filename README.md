<div align="center">

<img src="assets/brand/oculus-icon-256.png" alt="Oculus Logo" width="112" height="112" />

<h1>Oculus</h1>

<p><strong>Desktop AI assistant that sees your screen, remembers sessions, and protects you in real time.</strong></p>

<p>
  <a href="https://github.com/usershadrug/Oculus/archive/refs/heads/main.zip">
    <img src="https://img.shields.io/badge/%E2%86%93%20%20Download%20Oculus-f0f6fc?style=for-the-badge&logoColor=0d1117" height="34" alt="Download Oculus" />
  </a>
  &nbsp;
  <a href="#-features">
    <img src="https://img.shields.io/badge/%E2%97%89%20%20Features-161b22?style=for-the-badge" height="34" alt="Features" />
  </a>
  &nbsp;
  <a href="#-architecture">
    <img src="https://img.shields.io/badge/%E2%97%88%20%20Architecture-161b22?style=for-the-badge" height="34" alt="Architecture" />
  </a>
  &nbsp;
  <a href="https://github.com/usershadrug/Oculus/releases">
    <img src="https://img.shields.io/badge/%E2%9C%A6%20%20Releases-161b22?style=for-the-badge" height="34" alt="Releases" />
  </a>
</p>

<br />

<p>
  <img src="https://cdn.simpleicons.org/python/dce4f2" height="20" alt="Python" title="Python 3.10+" />
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="https://cdn.simpleicons.org/qt/dce4f2" height="20" alt="PySide6 / Qt" title="PySide6 (Qt)" />
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="https://cdn.simpleicons.org/sqlite/dce4f2" height="20" alt="SQLite" title="SQLite" />
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="https://cdn.simpleicons.org/windows/dce4f2" height="20" alt="Windows" title="Windows" />
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="https://cdn.simpleicons.org/linux/dce4f2" height="20" alt="Linux" title="Linux" />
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

### Direct Download

Click **[Download Oculus](https://github.com/usershadrug/Oculus/archive/refs/heads/main.zip)**, extract the archive, and run the installer for your OS:

### Windows (One-Click)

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
  <sub>Built with ✦ Open Source · <a href="https://github.com/usershadrug/Oculus">github.com/usershadrug/Oculus</a></sub>
</div>