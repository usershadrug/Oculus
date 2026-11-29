"""Validated Qt appearance for Oculus (Soft iOS Liquid Glass + exact model logo palettes)."""
import re
from pathlib import Path

# Neutral white + cool gray lighting before any AI provider is connected.
DEFAULT_DESIGN = dict(
    canvas_color='#07080C',
    glow_color='#EAECEF',
    accent_color='#E5E7EB',
    glow_strength=22,
    font_size=14,
    corner_radius=18,
    compact=False,
)

# 3-blob dynamic palettes matched directly to each model's logo colors.
PROVIDER_THEMES = {
    'gemini': {
        'label': 'Gemini',
        'glow': '#4285F4',           # Google Blue
        'glow_secondary': '#EA4335', # Google Red
        'glow_tertiary': '#FBBC05',  # Google Yellow
        'glow_quaternary': '#34A853',# Google Green
        'accent': '#669DF6',
    },
    'qwen': {
        'label': 'Qwen',
        'glow': '#1D4ED8',           # Qwen Cobalt Blue
        'glow_secondary': '#4F46E5', # Qwen Indigo
        'glow_tertiary': '#062DFD',  # Qwen Electric Core
        'glow_quaternary': '#60A5FA',# Soft Sky
        'accent': '#4B6BFF',
    },
    'deepseek': {
        'label': 'DeepSeek',
        'glow': '#4C6AFD',           # DeepSeek Whale Blue
        'glow_secondary': '#38BDF8', # Ocean Cyan
        'glow_tertiary': '#6366F1',  # Deep Indigo
        'glow_quaternary': '#818CF8',# Soft Periwinkle
        'accent': '#5C7CFA',
    },
    'claude': {
        'label': 'Claude',
        'glow': '#D87656',           # Claude Terracotta
        'glow_secondary': '#F59E0B', # Warm Amber
        'glow_tertiary': '#E88D6D',  # Soft Coral
        'glow_quaternary': '#C25E3E',# Deep Terracotta
        'accent': '#E08262',
    },
}

NEUTRAL_GLOW_SECONDARY = '#9AA2B1'
NEUTRAL_GLOW_TERTIARY = '#646D7E'
NEUTRAL_GLOW_QUATERNARY = '#B8C0CE'


def design_values(values=None):
    values = values if isinstance(values, dict) else {}
    result = dict(DEFAULT_DESIGN)
    for key in ('canvas_color', 'glow_color', 'accent_color'):
        value = values.get(key)
        if isinstance(value, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', value):
            result[key] = value.upper()
    for key, lo, hi in [('glow_strength', 0, 50), ('font_size', 12, 18), ('corner_radius', 6, 24)]:
        try:
            result[key] = max(lo, min(hi, int(values.get(key, result[key]))))
        except (TypeError, ValueError):
            pass
    result['compact'] = values.get('compact') is True
    return result


def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def stylesheet(values):
    d = design_values(values)
    accent = d['accent_color']
    radius = d['corner_radius']
    size = d['font_size']
    ar, ag, ab = _hex_to_rgb(accent)
    rgb = [c / 255 for c in (ar, ag, ab)]
    luminance = sum(
        w * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)
        for w, v in zip((.2126, .7152, .0722), rgb)
    )
    ink = '#0A0B0F' if luminance > .38 else '#FFFFFF'
    assets = (Path(__file__).resolve().parent / 'assets').as_posix()
    pill = max(14, radius)
    return f"""
* {{
    color: #F3F5F9;
    font-size: {size}px;
    outline: none;
}}
QWidget#MainRoot {{
    background: transparent;
}}
QDialog, QMessageBox, QFileDialog, QInputDialog {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #0B0D13,
        stop:1 #111520);
    color: #F3F5F9;
}}
QDialog#SettingsOverlay {{
    background: rgba(4, 5, 10, 172);
}}
QFrame#SettingsPanel {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(28, 32, 42, 232),
        stop:1 rgba(13, 15, 22, 244));
    border: 1px solid rgba(255, 255, 255, 36);
    border-radius: 28px;
}}

/* Minimal Gemini-style Top Bar with Native Windows Caption Buttons */
QFrame#TitleBar {{
    background: rgba(9, 11, 16, 205);
    border-bottom: 1px solid rgba(255, 255, 255, 16);
}}
QLabel#TitleBrand {{
    color: rgba(242, 245, 250, 240);
    font-size: {size}px;
    font-weight: 500;
    letter-spacing: 0.2px;
}}
QPushButton#TitleMenuBtn, QPushButton#WinCaptionBtn, QPushButton#WinCloseBtn {{
    background: transparent;
    border: none;
    border-radius: 0px;
    padding: 0px;
    min-width: 46px;
    min-height: 40px;
}}
QPushButton#TitleMenuBtn:hover, QPushButton#WinCaptionBtn:hover {{
    background: rgba(255, 255, 255, 18);
}}
QPushButton#TitleMenuBtn:pressed, QPushButton#WinCaptionBtn:pressed {{
    background: rgba(255, 255, 255, 28);
}}
QPushButton#WinCloseBtn:hover {{
    background: #E81123;
}}
QPushButton#WinCloseBtn:pressed {{
    background: #C40F1E;
}}

/* Liquid Glass Popup Menu (=) */
QMenu {{
    background: rgba(20, 23, 32, 244);
    border: 1px solid rgba(255, 255, 255, 34);
    border-radius: 16px;
    padding: 6px;
}}
QMenu::item {{
    padding: 8px 22px 8px 14px;
    border-radius: 10px;
    color: #F3F5F9;
    font-weight: 500;
}}
QMenu::item:selected {{
    background: rgba({ar}, {ag}, {ab}, 46);
    color: #FFFFFF;
}}
QMenu::separator {{
    height: 1px;
    background: rgba(255, 255, 255, 18);
    margin: 5px 8px;
}}

QLabel {{
    background: transparent;
    border: 0;
}}
QLabel#WorkspaceTitle {{
    color: #FFFFFF;
    font-size: {size + 8}px;
    font-weight: 700;
    letter-spacing: -0.3px;
}}
QLabel#WorkspaceSubtitle, QLabel#ChatModel {{
    color: rgba(196, 204, 218, 170);
    font-size: {size - 1}px;
}}
QLabel#ChatTitle {{
    color: #FFFFFF;
    font-size: {size + 3}px;
    font-weight: 650;
    letter-spacing: -0.2px;
}}
QLabel#SettingsSectionTitle {{
    color: #FFFFFF;
    font-size: {size + 1}px;
    font-weight: 650;
}}
QLabel#SettingsHint {{
    color: rgba(196, 204, 218, 175);
    font-size: {size - 1}px;
}}
QLabel#ConnectionStatus {{
    color: rgba(220, 226, 238, 220);
    background: rgba(255, 255, 255, 10);
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 14px;
    padding: 10px 14px;
}}
QLabel#ConnectionStatus[connectionState="testing"] {{
    color: #E2D9FF;
    background: rgba(124, 92, 255, 34);
    border-color: rgba(167, 139, 250, 145);
}}
QLabel#ConnectionStatus[connectionState="connected"] {{
    color: #D1FAE5;
    background: rgba(16, 185, 129, 44);
    border-color: rgba(52, 211, 153, 160);
}}
QLabel#ConnectionStatus[connectionState="error"] {{
    color: #FFE4E6;
    background: rgba(244, 63, 94, 44);
    border-color: rgba(251, 113, 133, 160);
}}

/* Soft Liquid Glass Panels */
QFrame#ControlBar, QFrame#ChatPanel {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255, 255, 255, 14),
        stop:0.16 rgba(20, 23, 32, 168),
        stop:1 rgba(12, 14, 20, 192));
    border: 1px solid rgba(255, 255, 255, 26);
    border-radius: {radius + 6}px;
}}
QFrame#ApiCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255, 255, 255, 12),
        stop:1 rgba(16, 19, 27, 170));
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 20px;
}}
QFrame#StatusItem {{
    background: rgba(255, 255, 255, 11);
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 13px;
}}
QFrame#StatusItem QLabel {{
    background: transparent;
    border: 0;
    color: rgba(232, 238, 248, 220);
    font-size: {size - 1}px;
    font-weight: 500;
}}

/* iOS Soft Glass Buttons */
QPushButton, QToolButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255, 255, 255, 19),
        stop:1 rgba(255, 255, 255, 9));
    border: 1px solid rgba(255, 255, 255, 26);
    border-radius: {pill}px;
    padding: 9px 16px;
    font-weight: 600;
    min-height: 20px;
    color: #F5F7FA;
}}
QPushButton:hover, QToolButton:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255, 255, 255, 34),
        stop:1 rgba(255, 255, 255, 17));
    border-color: rgba({ar}, {ag}, {ab}, 185);
}}
QPushButton:focus, QToolButton:focus {{
    border: 1.5px solid {accent};
}}
QPushButton:pressed, QToolButton:pressed {{
    background: rgba(255, 255, 255, 42);
}}
QPushButton:disabled, QToolButton:disabled {{
    color: rgba(180, 188, 202, 100);
    background: rgba(255, 255, 255, 6);
    border-color: rgba(255, 255, 255, 12);
}}

QPushButton#PrimaryButton, QPushButton#SendButton {{
    background: {accent};
    color: {ink};
    border: 1px solid rgba(255, 255, 255, 85);
}}
QPushButton#PrimaryButton:hover, QPushButton#SendButton:hover {{
    background: rgba({min(255, ar + 16)}, {min(255, ag + 16)}, {min(255, ab + 16)}, 255);
    border-color: #FFFFFF;
}}
QPushButton#PrimaryButton:pressed, QPushButton#SendButton:pressed {{
    background: rgba({max(0, ar - 16)}, {max(0, ag - 16)}, {max(0, ab - 16)}, 255);
}}
QPushButton#PrimaryButton:disabled, QPushButton#SendButton:disabled {{
    background: rgba(255, 255, 255, 12);
    color: rgba(220, 226, 238, 95);
    border-color: rgba(255, 255, 255, 14);
}}

QPushButton#StopButton {{
    background: rgba(255, 69, 58, 28);
    border: 1px solid rgba(255, 69, 58, 85);
    color: #FFD5D2;
}}
QPushButton#StopButton:hover {{
    background: rgba(255, 69, 58, 56);
    border-color: rgba(255, 105, 97, 190);
    color: #FFFFFF;
}}
QPushButton#StopButton:disabled {{
    background: rgba(255, 255, 255, 6);
    border-color: rgba(255, 255, 255, 12);
    color: rgba(180, 188, 202, 95);
}}

QPushButton#SettingsButton {{
    padding: 0;
    min-width: 42px;
    min-height: 42px;
    border-radius: 21px;
}}
QPushButton#SettingsCloseButton {{
    padding: 0;
    min-width: 34px;
    min-height: 34px;
    border-radius: 17px;
    font-size: 20px;
}}
QPushButton#ProviderCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255, 255, 255, 15),
        stop:1 rgba(255, 255, 255, 6));
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 20px;
    padding: 12px 14px;
    text-align: left;
    font-size: {size}px;
    font-weight: 600;
}}
QPushButton#ProviderCard:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255, 255, 255, 28),
        stop:1 rgba(255, 255, 255, 14));
    border-color: rgba(255, 255, 255, 72);
}}
QPushButton#ProviderCard:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba({ar}, {ag}, {ab}, 56),
        stop:1 rgba({ar}, {ag}, {ab}, 22));
    border: 1.5px solid {accent};
}}
QLabel#ProviderCardLabel {{
    background: transparent;
    color: #F5F7FA;
    font-size: {size}px;
    font-weight: 600;
}}
QLabel#ProviderCardLogo, QLabel#ProviderCardLogoFallback {{
    background: transparent;
}}
QLabel#ProviderCardLogoFallback {{
    color: #F5F7FA;
    font-weight: 700;
}}
QPushButton#GoalButton {{
    background: rgba(255, 255, 255, 7);
    border: 1px dashed rgba(255, 255, 255, 42);
    color: rgba(240, 244, 252, 220);
}}
QPushButton#GoalButton:hover {{
    background: rgba(255, 255, 255, 18);
    border-style: solid;
    border-color: rgba({ar}, {ag}, {ab}, 175);
}}
QPushButton#GhostButton {{
    background: transparent;
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 13px;
    padding: 7px 13px;
    color: rgba(220, 226, 238, 210);
    font-weight: 500;
}}
QPushButton#GhostButton:hover {{
    background: rgba(255, 255, 255, 15);
    border-color: rgba(255, 255, 255, 46);
    color: #FFFFFF;
}}

/* Inputs */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QComboBox {{
    background: rgba(10, 12, 18, 180);
    color: #F5F7FA;
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 13px;
    padding: 9px 13px;
    selection-background-color: {accent};
    selection-color: {ink};
    min-height: 20px;
}}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover {{
    border-color: rgba(255, 255, 255, 48);
}}
QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border-color: {accent};
    background: rgba(14, 17, 24, 220);
}}
QComboBox QAbstractItemView {{
    background: #141720;
    color: #F5F7FA;
    border: 1px solid rgba(255, 255, 255, 28);
    selection-background-color: {accent};
    selection-color: {ink};
    padding: 6px;
}}
QSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 24px;
    background: rgba(255, 255, 255, 12);
    border: 0;
    border-top-right-radius: 10px;
}}
QSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 24px;
    background: rgba(255, 255, 255, 12);
    border: 0;
    border-bottom-right-radius: 10px;
}}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background: rgba(255, 255, 255, 26);
}}
QSpinBox::up-arrow {{
    image: url("{assets}/chevron-up.svg");
    width: 11px;
    height: 11px;
}}
QSpinBox::down-arrow {{
    image: url("{assets}/chevron-down.svg");
    width: 11px;
    height: 11px;
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 28px;
    border: 0;
    background: rgba(255, 255, 255, 12);
    border-top-right-radius: 10px;
    border-bottom-right-radius: 10px;
}}
QComboBox::down-arrow {{
    image: url("{assets}/chevron-down.svg");
    width: 11px;
    height: 11px;
}}

/* iOS Checkboxes */
QCheckBox {{
    spacing: 9px;
    padding: 4px 0;
    color: rgba(232, 238, 248, 220);
}}
QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border: 1px solid rgba(255, 255, 255, 50);
    border-radius: 6px;
    background: rgba(255, 255, 255, 10);
}}
QCheckBox::indicator:hover {{
    border-color: rgba(255, 255, 255, 105);
}}
QCheckBox::indicator:checked {{
    background: {accent};
    border: 1.5px solid #FFFFFF;
}}

/* Scrollbars */
QScrollArea, QWidget#ChatList, QScrollArea#ChatScroll, QWidget#SettingsContent {{
    background: transparent;
    border: 0;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 6px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: rgba(255, 255, 255, 36);
    border-radius: 3px;
    min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{
    background: rgba(255, 255, 255, 68);
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}

/* Chat Bubbles */
QLabel#UserBubble {{
    background: {accent};
    color: {ink};
    border-radius: {radius}px;
    border-bottom-right-radius: 6px;
    padding: 11px 15px;
    font-weight: 500;
}}
QLabel#AgentBubble {{
    background: rgba(255, 255, 255, 13);
    color: #F3F5F9;
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: {radius}px;
    border-bottom-left-radius: 6px;
    padding: 11px 15px;
}}
QLabel#AgentBubble[pending="true"] {{
    color: rgba(210, 218, 232, 195);
    background: rgba(255, 255, 255, 8);
    border-style: dashed;
}}
QLineEdit#ChatInput {{
    min-height: 24px;
    padding: 10px 15px;
    border-radius: 18px;
}}

/* Toast */
QLabel#Toast {{
    background: rgba(18, 21, 30, 240);
    border: 1px solid rgba({ar}, {ag}, {ab}, 165);
    border-radius: 16px;
    padding: 11px 18px;
    color: #FFFFFF;
    font-weight: 500;
}}
QLabel#Toast[kind="danger"] {{
    background: rgba(48, 18, 22, 242);
    border-color: rgba(255, 69, 58, 175);
}}

QGroupBox {{
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 18px;
    margin-top: 12px;
    padding-top: 14px;
    font-weight: 600;
    color: rgba(225, 232, 244, 210);
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 6px;
}}

QSlider {{
    min-height: 24px;
}}
QSlider::groove:horizontal {{
    height: 5px;
    background: rgba(255, 255, 255, 26);
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {accent};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 16px;
    height: 16px;
    margin: -6px 0;
    background: #FFFFFF;
    border: 2px solid {accent};
    border-radius: 8px;
}}
QToolTip {{
    background: rgba(20, 23, 30, 245);
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 38);
    border-radius: 10px;
    padding: 7px 11px;
}}
QTextBrowser {{
    background: rgba(12, 14, 19, 205);
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 16px;
    padding: 12px;
}}

/* Danger / Security Warning Bubble */
QLabel#AgentBubble[alert="danger"] {{
    background: rgba(255, 69, 58, 36);
    color: #FFE4E6;
    border: 1px solid rgba(255, 105, 97, 170);
    font-weight: 500;
}}

/* Spotify-style Floating Mini Chat Widget (iOS Liquid Glass) */
QFrame#MiniCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(26, 30, 40, 232),
        stop:1 rgba(12, 14, 20, 244));
    border: 1px solid rgba({ar}, {ag}, {ab}, 95);
    border-radius: 22px;
}}
QFrame#MiniHeader {{
    background: rgba(255, 255, 255, 10);
    border-bottom: 1px solid rgba(255, 255, 255, 18);
    border-top-left-radius: 21px;
    border-top-right-radius: 21px;
}}
QLabel#MiniTitle {{
    color: #FFFFFF;
    font-size: 13px;
    font-weight: 650;
}}
QPushButton#MiniIconBtn {{
    background: rgba(255, 255, 255, 12);
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 13px;
    padding: 0;
    min-width: 26px;
    min-height: 26px;
    color: #F3F5F9;
    font-size: 13px;
}}
QPushButton#MiniIconBtn:hover {{
    background: rgba(255, 255, 255, 28);
    border-color: rgba({ar}, {ag}, {ab}, 170);
}}
QLineEdit#MiniInput {{
    background: rgba(8, 10, 15, 200);
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 15px;
    padding: 7px 12px;
    min-height: 18px;
    font-size: 13px;
}}
QLineEdit#MiniInput:focus {{
    border-color: {accent};
}}
"""
