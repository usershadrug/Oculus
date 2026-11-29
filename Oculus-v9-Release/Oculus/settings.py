"""Local API configuration and in-window Liquid Glass settings overlay for Oculus."""
import json
import os
from pathlib import Path
from urllib.parse import urlparse

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from appearance import DEFAULT_DESIGN, PROVIDER_THEMES, design_values
from i18n import tr
from providers import (
    CLAUDE_URL,
    DEEPSEEK_URL,
    GEMINI_URL,
    QWEN_URL,
    environment_key,
    profiles_from_settings,
)


def load_settings(folder):
    try:
        values = json.loads((Path(folder) / 'settings.json').read_text(encoding='utf-8'))
        if isinstance(values, dict):
            values.pop('fps', None)
            return values
        return {}
    except (OSError, ValueError):
        return {}


def save_settings(folder, values):
    cleaned = dict(values)
    cleaned.pop('fps', None)
    path = Path(folder) / 'settings.json'
    temporary = path.with_suffix('.tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.chmod(temporary, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump(cleaned, stream, ensure_ascii=False, indent=2)
    os.replace(temporary, path)


def _make_clickable(widget):
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


class SettingsDialog(QDialog):
    connection_test_requested = pyqtSignal()

    def __init__(self, qwen, folder, parent=None, ai_locked=False, design=None, lang='en'):
        super().__init__(parent)
        self.lang = lang if lang in ('en', 'ru') else 'en'
        # Child widget overlay inside MainWindow — never a separate native OS window.
        self.setWindowFlags(Qt.WindowType.Widget)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName('SettingsOverlay')
        self.setAccessibleName(tr(self.lang, 'settings_title'))
        self.setMinimumSize(0, 0)
        self.folder = folder
        self.stored = load_settings(folder)
        self.ai_locked = ai_locked
        self._design = design_values(design if design is not None else DEFAULT_DESIGN)
        self._test_requested = False
        self.test_after_save = False
        self.profiles = profiles_from_settings(self.stored)
        for name, profile in getattr(qwen, '_profiles', {}).items():
            if name in self.profiles:
                self.profiles[name].update(profile)
        for name, profile in self.profiles.items():
            profile.setdefault('_persist', bool(profile.get('api_key')))
            profile.setdefault('api_key', environment_key(name))
        self.current = qwen.provider
        self.profiles[self.current].update(url=qwen.url, model=qwen.model, api_key=qwen.api_key)
        if self.profiles['deepseek'].get('model') == 'deepseek-flash':
            self.profiles['deepseek']['model'] = 'deepseek-chat'

        overlay = QVBoxLayout(self)
        overlay.setContentsMargins(24, 24, 24, 24)
        self.panel = QFrame()
        self.panel.setObjectName('SettingsPanel')
        self.panel.setMinimumSize(600, 440)
        self.panel.setMaximumSize(820, 720)
        overlay.addWidget(self.panel, 0, Qt.AlignmentFlag.AlignCenter)

        root = QVBoxLayout(self.panel)
        root.setContentsMargins(28, 24, 28, 22)
        root.setSpacing(12)

        heading = QHBoxLayout()
        title = QLabel(tr(self.lang, 'settings_title'))
        title.setObjectName('WorkspaceTitle')
        heading.addWidget(title)
        heading.addStretch()
        close_button = _make_clickable(QPushButton('×'))
        close_button.setObjectName('SettingsCloseButton')
        close_button.setAccessibleName(tr(self.lang, 'btn_close_settings'))
        close_button.setToolTip(tr(self.lang, 'btn_close_settings'))
        close_button.setFixedSize(34, 34)
        close_button.clicked.connect(self.reject)
        heading.addWidget(close_button)
        root.addLayout(heading)

        subtitle = QLabel(tr(self.lang, 'settings_subtitle'))
        subtitle.setObjectName('WorkspaceSubtitle')
        root.addWidget(subtitle)

        # Single clean scrollable AI setup view (no Appearance tab)
        ai = QWidget()
        ai.setObjectName('SettingsContent')
        ai_layout = QVBoxLayout(ai)
        ai_layout.setContentsMargins(2, 6, 6, 6)
        ai_layout.setSpacing(14)

        step1_title = QLabel(tr(self.lang, 'step1_model'))
        step1_title.setObjectName('SettingsSectionTitle')
        ai_layout.addWidget(step1_title)

        self.provider_cards = {}
        self.provider_logo_labels = {}
        self.provider_group = QButtonGroup(self)
        self.provider_group.setExclusive(True)
        cards = QHBoxLayout()
        cards.setSpacing(10)
        brand_dir = Path(__file__).resolve().parent / 'assets' / 'brand'
        providers = [
            ('gemini', 'Gemini', 'gemini-source.png'),
            ('qwen', 'Qwen', 'qwen-source.png'),
            ('deepseek', 'DeepSeek', 'deepseek-source.png'),
            ('claude', 'Claude', 'claude-source.png'),
        ]
        for name, label, filename in providers:
            card = _make_clickable(QPushButton())
            card.setObjectName('ProviderCard')
            card.setCheckable(True)
            card.setMinimumHeight(62)
            card.setAccessibleName(label)
            card.setToolTip(label)

            # Render the artwork as a real child widget instead of relying on
            # platform-specific QPushButton icon painting (which was missing
            # the provider marks on some Windows styles).
            card_row = QHBoxLayout(card)
            card_row.setContentsMargins(12, 0, 10, 0)
            card_row.setSpacing(8)
            logo = QLabel()
            logo.setObjectName('ProviderCardLogo')
            logo.setFixedSize(28, 28)
            logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            logo.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            logo.setAccessibleName(f'{label} logo')
            pixmap = QPixmap(str(brand_dir / filename))
            if not pixmap.isNull():
                logo.setPixmap(
                    pixmap.scaled(
                        QSize(28, 28),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            else:
                # A readable fallback if the install is incomplete; the
                # installer also validates these assets before finishing.
                logo.setText(label[:1])
                logo.setObjectName('ProviderCardLogoFallback')

            name_label = QLabel(label)
            name_label.setObjectName('ProviderCardLabel')
            name_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            card_row.addWidget(logo, 0, Qt.AlignmentFlag.AlignVCenter)
            card_row.addWidget(name_label, 0, Qt.AlignmentFlag.AlignVCenter)
            card_row.addStretch(1)

            self.provider_group.addButton(card)
            self.provider_cards[name] = card
            self.provider_logo_labels[name] = logo
            cards.addWidget(card, 1)
            card.clicked.connect(lambda _checked=False, p=name: self._select_provider(p))
        ai_layout.addLayout(cards)

        # Hidden compatibility combo
        self.provider = QComboBox()
        self.provider.addItem('Gemini', 'gemini')
        self.provider.addItem('Qwen', 'qwen')
        self.provider.addItem('DeepSeek', 'deepseek')
        self.provider.addItem('Claude', 'claude')
        self.provider.setCurrentIndex(self.provider.findData(self.current))
        self.provider.setVisible(False)

        # Step 2: Liquid Glass API connection card
        self.api_card = QFrame()
        self.api_card.setObjectName('ApiCard')
        api_layout = QVBoxLayout(self.api_card)
        api_layout.setContentsMargins(18, 16, 18, 16)
        api_layout.setSpacing(11)

        self.api_heading = QLabel()
        self.api_heading.setObjectName('SettingsSectionTitle')
        api_layout.addWidget(self.api_heading)

        self.note = QLabel()
        self.note.setObjectName('SettingsHint')
        self.note.setWordWrap(True)
        api_layout.addWidget(self.note)

        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(14)

        key_row_widget = QWidget()
        key_row = QHBoxLayout(key_row_widget)
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(8)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setAccessibleName(tr(self.lang, 'api_key'))
        self.toggle_key_btn = _make_clickable(QPushButton(tr(self.lang, 'btn_show')))
        self.toggle_key_btn.setObjectName('GhostButton')
        self.toggle_key_btn.setFixedWidth(82)
        self.toggle_key_btn.clicked.connect(self._toggle_key_visibility)
        key_row.addWidget(self.key, 1)
        key_row.addWidget(self.toggle_key_btn)
        form.addRow(tr(self.lang, 'api_key'), key_row_widget)

        self.model = QLineEdit()
        self.model.setAccessibleName(tr(self.lang, 'model_label'))
        form.addRow(tr(self.lang, 'model_label'), self.model)

        self.url = QLineEdit()
        self.url_label = QLabel(tr(self.lang, 'base_url'))
        self.url.setAccessibleName(tr(self.lang, 'base_url'))
        form.addRow(self.url_label, self.url)
        api_layout.addLayout(form)

        self.connection_status = QLabel(tr(self.lang, 'status_not_connected'))
        self.connection_status.setObjectName('ConnectionStatus')
        self.connection_status.setProperty('connectionState', 'idle')
        self.connection_status.setWordWrap(True)
        self.connection_status.setAccessibleName('Connection status')
        api_layout.addWidget(self.connection_status)

        self.test_button = _make_clickable(QPushButton(tr(self.lang, 'btn_connect_test')))
        self.test_button.setObjectName('PrimaryButton')
        self.test_button.setToolTip(tr(self.lang, 'btn_connect_tip'))
        self.test_button.clicked.connect(self.save_and_test)
        self.test_button.setEnabled(not ai_locked)
        api_layout.addWidget(self.test_button)

        self.persist = _make_clickable(QCheckBox(tr(self.lang, 'chk_persist')))
        api_layout.addWidget(self.persist)

        self.help_label = QLabel()
        self.help_label.setObjectName('SettingsHint')
        self.help_label.setWordWrap(True)
        self.help_label.setOpenExternalLinks(True)
        api_layout.addWidget(self.help_label)
        ai_layout.addWidget(self.api_card)

        self.privacy = QLabel(tr(self.lang, 'privacy_hint'))
        self.privacy.setObjectName('SettingsHint')
        self.privacy.setWordWrap(True)
        ai_layout.addWidget(self.privacy)

        # Collapsible Advanced section
        self.advanced_toggle = _make_clickable(QPushButton(tr(self.lang, 'adv_show')))
        self.advanced_toggle.setObjectName('GhostButton')
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        ai_layout.addWidget(self.advanced_toggle, 0, Qt.AlignmentFlag.AlignLeft)

        self.advanced_box = QGroupBox(tr(self.lang, 'adv_group'))
        advanced_form = QFormLayout(self.advanced_box)
        advanced_form.setVerticalSpacing(10)
        self.offline = _make_clickable(QCheckBox(tr(self.lang, 'chk_offline')))
        self.offline.setChecked(bool(getattr(qwen, 'offline', False)))
        advanced_form.addRow(self.offline)
        self.local_path = QLineEdit(self.stored.get('local_model', qwen.local_model))
        advanced_form.addRow(tr(self.lang, 'local_model'), self.local_path)
        self.request_timeout = QSpinBox()
        self.request_timeout.setRange(15, 180)
        self.request_timeout.setValue(int(getattr(qwen, 'request_timeout', 60)))
        self.request_timeout.setSuffix(' s')
        advanced_form.addRow(tr(self.lang, 'cloud_timeout'), self.request_timeout)
        self.local_timeout = QSpinBox()
        self.local_timeout.setRange(30, 300)
        self.local_timeout.setValue(int(getattr(qwen, 'local_timeout', 120)))
        self.local_timeout.setSuffix(' s')
        advanced_form.addRow(tr(self.lang, 'local_timeout'), self.local_timeout)
        self.response_tokens = QSpinBox()
        self.response_tokens.setRange(256, 8192)
        self.response_tokens.setSingleStep(256)
        self.response_tokens.setValue(int(getattr(qwen, 'max_response_tokens', 1200)))
        advanced_form.addRow(tr(self.lang, 'max_tokens'), self.response_tokens)
        self.no_thinking = _make_clickable(QCheckBox(tr(self.lang, 'chk_no_thinking')))
        self.no_thinking.setChecked(getattr(qwen, 'disable_thinking', True))
        advanced_form.addRow(self.no_thinking)
        self.mode = _make_clickable(QComboBox())
        for label_key, value in [('mode_zen', 'zen'), ('mode_strict', 'strict'), ('mode_copilot', 'copilot')]:
            self.mode.addItem(tr(self.lang, label_key), value)
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.stored.get('mode', 'copilot'))))
        advanced_form.addRow(tr(self.lang, 'assistant_mode'), self.mode)
        from context_tools import DEFAULT_PRIVACY
        rules = {**DEFAULT_PRIVACY, **self.stored.get('privacy', {})}
        self.processes = QLineEdit(';'.join(rules['processes']))
        self.titles = QLineEdit(';'.join(rules['titles']))
        advanced_form.addRow(tr(self.lang, 'priv_apps'), self.processes)
        advanced_form.addRow(tr(self.lang, 'priv_titles'), self.titles)
        privacy_note = QLabel(tr(self.lang, 'priv_note'))
        privacy_note.setObjectName('SettingsHint')
        privacy_note.setWordWrap(True)
        advanced_form.addRow(privacy_note)
        self.advanced_box.setVisible(False)
        ai_layout.addWidget(self.advanced_box)
        ai_layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(ai)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(scroll, 1)

        if ai_locked:
            ai.setEnabled(False)
            subtitle.setText(tr(self.lang, 'settings_locked'))

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        save_btn = _make_clickable(self.buttons.button(QDialogButtonBox.StandardButton.Save))
        cancel_btn = _make_clickable(self.buttons.button(QDialogButtonBox.StandardButton.Cancel))
        save_btn.setText(tr(self.lang, 'btn_save'))
        cancel_btn.setText(tr(self.lang, 'btn_cancel'))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        self._show_profile()
        self.provider.currentIndexChanged.connect(self._switch)
        self._sync_provider_cards()

    def showEvent(self, event):
        super().showEvent(event)
        if os.environ.get('OCULUS_REDUCED_MOTION') != '1':
            effect = QGraphicsOpacityEffect(self.panel)
            self.panel.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b'opacity', self)
            anim.setDuration(180)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(lambda: self.panel.setGraphicsEffect(None))
            anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _select_provider(self, name):
        idx = self.provider.findData(name)
        if idx >= 0:
            self.provider.setCurrentIndex(idx)
        self.key.setFocus()

    def _toggle_key_visibility(self):
        hidden = self.key.echoMode() == QLineEdit.EchoMode.Password
        self.key.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        self.toggle_key_btn.setText(tr(self.lang, 'btn_hide') if hidden else tr(self.lang, 'btn_show'))

    def _toggle_advanced(self, checked):
        self.advanced_box.setVisible(checked)
        self.advanced_toggle.setText(tr(self.lang, 'adv_hide') if checked else tr(self.lang, 'adv_show'))

    def save_and_test(self):
        self._test_requested = True
        self.accept()

    def set_connection_status(self, text, state='idle'):
        self.connection_status.setText(text)
        self.connection_status.setProperty('connectionState', state)
        self.connection_status.style().unpolish(self.connection_status)
        self.connection_status.style().polish(self.connection_status)
        self.connection_status.update()
        if state != 'testing':
            self.test_button.setEnabled(not self.ai_locked)

    def mousePressEvent(self, event):
        if not self.panel.geometry().contains(event.position().toPoint()):
            self.reject()
            return
        super().mousePressEvent(event)

    def _stash(self):
        self.profiles[self.current].update(
            url=self.url.text().strip(),
            model=self.model.text().strip(),
            api_key=self.key.text().strip(),
            _persist=self.persist.isChecked(),
        )

    def _switch(self, _index):
        self._stash()
        self.current = self.provider.currentData()
        self._show_profile()
        self._sync_provider_cards()
        self.set_connection_status(tr(self.lang, 'status_not_connected'), 'idle')

    def _sync_provider_cards(self):
        for name, card in self.provider_cards.items():
            card.setChecked(name == self.current)

    def _show_profile(self):
        profile = self.profiles[self.current]
        gemini = self.current == 'gemini'
        defaults = {
            'gemini': (GEMINI_URL, 'auto'),
            'qwen': (QWEN_URL, 'qwen-vl-plus'),
            'deepseek': (DEEPSEEK_URL, 'deepseek-chat'),
            'claude': (CLAUDE_URL, 'claude-sonnet-4-5'),
        }
        default_url, default_model = defaults[self.current]
        label = PROVIDER_THEMES.get(self.current, {}).get('label', self.current.title())
        self.api_heading.setText(tr(self.lang, 'step2_connect', label=label))
        self.key.setPlaceholderText(tr(self.lang, 'api_key_ph', label=label))
        self.key.setText(profile.get('api_key', ''))
        self.model.setText(profile.get('model') or default_model)
        self.url.setText(GEMINI_URL if gemini else profile.get('url') or default_url)
        self.url.setVisible(not gemini)
        self.url_label.setVisible(not gemini)
        self.persist.setChecked(profile.get('_persist', False))
        self.note.setText(tr(self.lang, f'note_{self.current}'))
        self.help_label.setText(tr(self.lang, f'help_{self.current}'))

    def accept(self):
        test_requested = self._test_requested
        self._test_requested = False
        self._stash()
        design = design_values(DEFAULT_DESIGN)
        extras = dict(
            offline=self.offline.isChecked(),
            local_model=self.local_path.text().strip(),
            mode=self.mode.currentData(),
            request_timeout=self.request_timeout.value(),
            local_timeout=self.local_timeout.value(),
            max_response_tokens=self.response_tokens.value(),
            disable_thinking=self.no_thinking.isChecked(),
            design=design,
            privacy={
                'processes': [v.strip() for v in self.processes.text().split(';') if v.strip()],
                'titles': [v.strip() for v in self.titles.text().split(';') if v.strip()],
                'action': 'pause',
            },
        )
        profile = self.profiles[self.current]
        url = profile.get('url', '').rstrip('/')
        if not self.ai_locked:
            if extras['offline'] and not extras['local_model']:
                QMessageBox.warning(self, 'Local Model', 'Specify a local model directory or Hugging Face ID.')
                return
            if self.current == 'gemini':
                url = GEMINI_URL
            if not extras['offline'] and (url or profile.get('api_key')) and self.current != 'gemini':
                parsed = urlparse(url)
                if (parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username
                        or parsed.password or parsed.query or parsed.fragment or '/chat/completions' in url):
                    QMessageBox.warning(
                        self,
                        'Base URL',
                        'Use an http(s) base URL without credentials, query parameters, or /chat/completions.',
                    )
                    return
                if parsed.scheme != 'https' and parsed.hostname not in ('localhost', '127.0.0.1', '::1'):
                    QMessageBox.warning(self, 'Base URL', 'Remote APIs must use HTTPS.')
                    return
        profile['url'] = url
        self.values = dict(
            provider=self.current,
            url=url,
            model=profile.get('model', ''),
            ai_changed=not self.ai_locked,
            **extras,
        )
        disk_profiles = {}
        for name, values in self.profiles.items():
            disk_profiles[name] = {k: values.get(k, '') for k in ('url', 'model')}
            if values.get('_persist') and values.get('api_key'):
                disk_profiles[name]['api_key'] = values['api_key']
        prior = {k: v for k, v in self.stored.items() if k not in ('url', 'model', 'api_key', 'fps')}
        if self.ai_locked:
            saved = {**self.stored}
            saved.pop('fps', None)
        else:
            saved = {**prior, **extras, 'provider': self.current, 'profiles': disk_profiles}
        try:
            save_settings(self.folder, saved)
        except OSError as exc:
            QMessageBox.warning(self, 'Save Failed', str(exc))
            return
        if test_requested:
            self.test_after_save = True
            self.set_connection_status(tr(self.lang, 'status_testing'), 'testing')
            self.test_button.setEnabled(False)
            self.connection_test_requested.emit()
            return
        super().accept()
