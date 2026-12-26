from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from core.providers import PROVIDERS, profile, active_provider, provider_label, LOCAL_PROVIDERS
from ui.inline_choice import InlineChoice
from ui.window_chrome import glyph, icon
from ui.settings_controls import KeyField, ResumeDrop, AppearancePreview
from ui.shortcut_capture import ShortcutCapture
from PySide6.QtWidgets import (
    QCheckBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QSlider, QFrame,
    QPushButton, QTabWidget, QVBoxLayout, QWidget, QApplication,
)

from core.user_settings import DEFAULT_SHORTCUTS, validate_shortcuts, DEFAULT_APPEARANCE, normalize_appearance, saved_api_key


class SettingsPage(QWidget):
    refresh_models = Signal()

    def __init__(self, shortcuts, api_key, apply_shortcuts, apply_key, go_back, parent=None, apply_appearance=None):
        super().__init__(parent)
        self.apply_shortcuts = apply_shortcuts
        self.apply_key = apply_key
        self.apply_appearance = apply_appearance
        self.appearance = DEFAULT_APPEARANCE.copy()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(16)
        header = QHBoxLayout()
        self.back = back = QPushButton("Back")
        back.setIcon(glyph("back"))
        back.setObjectName("settingsBackButton")
        back.clicked.connect(go_back)
        self.header = header
        self.heading = title = QLabel("Settings")
        title.setObjectName("appTitle")
        header.addWidget(title)
        header.addStretch()
        header.insertWidget(0, back)
        self.connection_status = QLabel("")
        self.connection_status.hide()
        self.connection_status.setParent(self)
        layout.addLayout(header)
        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.TabPosition.West)
        self.tabs.tabBar().hide()
        self.setStyleSheet("""
            QFrame#settingsNav, QFrame#settingsCard { background: #182328; border: 1px solid #354549; border-radius: 12px; }
            QPushButton#settingsNavButton { text-align: left; padding: 13px 10px; font-size: 13px; border: 1px solid transparent; background: transparent; }
            QPushButton#settingsNavButton:checked { background: #204539; border: 1px solid #72e1b1; color: #f4fff6; }
            QLabel#settingsHeading { font-size: 22px; font-weight: 800; }
            QLineEdit:focus { border: 2px solid #72e1b1; }
            QSlider::groove:horizontal { height: 8px; background: #354549; border-radius: 4px; }
            QSlider::sub-page:horizontal { background: #72e1b1; border-radius: 4px; }
            QSlider::handle:horizontal { background: #ecfff0; width: 28px; margin: -10px 0; border-radius: 14px; }
            QTabWidget::pane { background: #131d21; border: 1px solid #354549; border-radius: 12px; }
        """)
        tabs = self.tabs
        body = QHBoxLayout()
        body.setSpacing(14)
        self.nav = nav = QFrame()
        nav.setObjectName("settingsNav")
        nav.setFixedWidth(210)
        nav_layout = QVBoxLayout(nav)
        nav_layout.setContentsMargins(10, 12, 10, 12)
        self.nav_buttons = []
        for index, (label, icon_name) in enumerate((
            ("Keyboard Shortcuts", "keys"),
            ("AI providers", "key"),
            ("Appearance", "appearance"),
            ("Resume", "resume"),
        )):
            button = QPushButton(label)
            button.setObjectName("settingsNavButton")
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setIcon(glyph(icon_name))
            button.clicked.connect(lambda checked=False, i=index: self.tabs.setCurrentIndex(i))
            nav_layout.addWidget(button)
            self.nav_buttons.append(button)
        nav_layout.addStretch()
        body.addWidget(nav)
        body.addWidget(tabs, 1)
        layout.addLayout(body, 1)


        keys = QWidget()
        form = QFormLayout(keys)
        form.setContentsMargins(24, 24, 24, 24)
        form.setVerticalSpacing(16)
        heading = QLabel("Keyboard Shortcuts")
        heading.setObjectName("settingsHeading")
        form.addRow(heading)
        hint = QLabel("Click a shortcut field, then hold Ctrl or Alt and press a letter, digit or F1–F12. Plus signs are added automatically. Esc cancels.")
        hint.setWordWrap(True)
        form.addRow(hint)
        self.alt_hint = QLabel("")
        self.alt_hint.setWordWrap(True)
        form.addRow(self.alt_hint)
        self.record = ShortcutCapture(shortcuts["record"])
        self.visibility = ShortcutCapture(shortcuts["visibility"])
        for name, field in (("Start / Stop Recording", self.record), ("Hide / Restore Window", self.visibility)):
            card = QFrame()
            card.setObjectName("settingsCard")
            row = QHBoxLayout(card)
            row.addWidget(QLabel(name), 1)
            row.addWidget(field, 2)
            edit = QPushButton("Edit")
            edit.clicked.connect(field.begin_capture)
            row.addWidget(edit)
            form.addRow(card)
        reset = QPushButton("Restore defaults")
        reset.clicked.connect(self.reset_shortcuts)
        form.addRow(reset)
        save = QPushButton("Save changes")
        save.setObjectName("primaryButton")
        save.clicked.connect(self.save_shortcuts)
        form.addRow(save)
        self.key_status = QLabel("")
        self.key_status.setWordWrap(True)
        form.addRow(self.key_status)
        tabs.addTab(keys, "Keyboard shortcuts")

        api = QWidget()
        api_form = QFormLayout(api)
        api_form.setContentsMargins(24, 24, 24, 24)
        api_form.setVerticalSpacing(16)
        self.api_heading = api_heading = QLabel("AI providers")
        api_heading.setObjectName("settingsHeading")
        api_form.addRow(api_heading)
        note = QLabel("Saved keys are encrypted. Free tiers have limits and may require a key. Local providers need a running local server and downloaded model; LM Studio can optionally require a token.")
        note.setWordWrap(True)
        api_form.addRow(note)
        self.provider = InlineChoice()
        self.provider.setAccessibleName("Provider")
        for code, (label, model, _) in PROVIDERS.items():
            self.provider.addItem(provider_label(code), code)
        api_form.addRow("Provider", self.provider)
        self.catalogs = {}
        self.catalog_errors = {}
        self._pending_catalog = None
        self.api = KeyField()
        self.show_key = self.api.eye
        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        key_row.addWidget(self.api, 1)
        paste = QPushButton()
        paste.setAccessibleName("Paste API key")
        paste.setIcon(icon("M8 5H5v16h14V5h-3M8 3h8v5H8ZM9 12h6M9 16h6"))
        paste.clicked.connect(lambda: self.api.setText(QApplication.clipboard().text().strip()))
        key_row.addWidget(paste)
        api_form.addRow("API key", key_row)
        self.model = InlineChoice()
        self.model.setAccessibleName("Model")
        self.model.setEditable(True)
        self.model.popup_closed.connect(self._apply_pending_catalog)
        self.model.setCompleter(None)
        self.model.setInsertPolicy(InlineChoice.InsertPolicy.NoInsert)
        self.model.setSizeAdjustPolicy(InlineChoice.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model.setMinimumContentsLength(12)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setIcon(glyph("refresh"))
        self.refresh_button.clicked.connect(lambda: self.refresh_models.emit())
        model_row = QHBoxLayout()
        model_row.setSpacing(8)
        model_row.addWidget(self.model, 1)
        model_row.addWidget(self.refresh_button)
        api_form.addRow("Model", model_row)
        self.catalog_status = QLabel()
        self.catalog_status.setWordWrap(True)
        self.catalog_status.setStyleSheet("color:#b0c5cc; font-size:12px;")
        api_form.addRow(self.catalog_status)
        save_api = QPushButton("Save and check connection")
        save_api.setObjectName("primaryButton")
        save_api.clicked.connect(self.save_api)
        api_form.addRow(save_api)
        self.api_status = QLabel("")
        self.api_status.setWordWrap(True)
        api_form.addRow(self.api_status)
        self.provider.currentIndexChanged.connect(self.load_profile)
        self.api_status.setTextFormat(Qt.TextFormat.PlainText)
        self.paste = paste
        self.save_provider = save_api
        self.provider.setCurrentIndex(self.provider.findData(active_provider()))
        self.load_profile()
        tabs.addTab(api, "API key")

        appearance = QWidget()
        appearance_form = QFormLayout(appearance)
        appearance_form.setContentsMargins(24, 24, 24, 24)
        appearance_form.setVerticalSpacing(16)
        explanation = QLabel("Adjust the background when capture protection is on. Text and controls stay visible.")
        explanation.setWordWrap(True)
        appearance_heading = QLabel("Appearance")
        appearance_heading.setObjectName("settingsHeading")
        appearance_form.addRow(appearance_heading)
        appearance_form.addRow(explanation)
        self.transparency = QSlider(Qt.Orientation.Horizontal)
        self.transparency.setMinimumHeight(44)
        self.transparency.setAccessibleName("Overlay transparency")
        self.transparency.setRange(0, 100)
        self.transparency.setValue(50)
        self.transparency_value = QLabel("50%")
        self.transparency_value.setStyleSheet("color:#87e5ba; font-size:18px; font-weight:600;")
        slider_row = QHBoxLayout()
        slider_row.addWidget(self.transparency, 1)
        slider_card = QFrame()
        slider_card.setObjectName("settingsCard")
        slider_layout = QVBoxLayout(slider_card)
        title_row = QHBoxLayout()
        title_row.addWidget(QLabel("Overlay transparency"), 1)
        title_row.addWidget(self.transparency_value)
        slider_layout.addLayout(title_row)
        slider_layout.addLayout(slider_row)
        appearance_form.addRow(slider_card)
        ends = QHBoxLayout()
        ends.addWidget(QLabel("Solid"))
        ends.addStretch()
        ends.addWidget(QLabel("Clear"))
        slider_layout.addLayout(ends)
        self.restore_hover = QCheckBox("Darken the background while hovering")
        self.restore_hover.setChecked(DEFAULT_APPEARANCE["restore_on_hover"])
        hover_card = QFrame()
        hover_card.setObjectName("settingsCard")
        QVBoxLayout(hover_card).addWidget(self.restore_hover)
        appearance_form.addRow(hover_card)
        preview_card = QFrame()
        preview_card.setObjectName("settingsCard")
        preview_layout = QVBoxLayout(preview_card)
        preview_layout.addWidget(QLabel("Live preview"))
        self.preview = AppearancePreview()
        preview_layout.addWidget(self.preview)
        appearance_form.addRow(preview_card)
        reset_appearance = QPushButton("Reset to default")
        reset_appearance.clicked.connect(self.reset_appearance)
        appearance_form.addRow(reset_appearance)
        self.appearance_status = QLabel("")
        appearance_form.addRow(self.appearance_status)
        self.appearance_timer = QTimer(self)
        self.appearance_timer.setSingleShot(True)
        self.appearance_timer.setInterval(200)
        self.appearance_timer.timeout.connect(self.flush_appearance)
        self.transparency.valueChanged.connect(self.appearance_changed)
        self.restore_hover.toggled.connect(self.appearance_changed)
        tabs.addTab(appearance, "Appearance")
        resume = QWidget()
        details = QVBoxLayout(resume)
        details.setContentsMargins(24, 24, 24, 24)
        details.setSpacing(16)
        self.resume_heading = QLabel("Resume")
        self.resume_heading.setObjectName("settingsHeading")
        details.addWidget(self.resume_heading)
        info = QLabel("Use your experience to personalize answers. This step is optional.")
        info.setWordWrap(True)
        details.addWidget(info)
        self.resume_name = QLabel()
        self.resume_name.setTextFormat(Qt.TextFormat.PlainText)
        self.resume_name.setWordWrap(True)
        details.addWidget(self.resume_name)
        self.attach = QPushButton("Attach resume")
        self.attach.setIcon(glyph("resume"))
        self.attach.setObjectName("primaryButton")
        self.drop_zone = ResumeDrop(self.attach)
        details.addWidget(self.drop_zone)
        self.resume_feedback = QLabel()
        self.resume_feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.resume_feedback.setWordWrap(True)
        details.addWidget(self.resume_feedback)
        privacy = QLabel("The local index is unencrypted. With a configured Gemini key, indexing sends resume text to Gemini. Relevant excerpts go to the selected provider when you ask a question.")
        privacy.setWordWrap(True)
        privacy.setStyleSheet("color:#aec2cb;")
        details.addWidget(privacy)
        details.addStretch()
        tabs.addTab(resume, "Resume")
        tabs.currentChanged.connect(self._sync_navigation)
        self._sync_navigation(0)

    def setup_step(self, step=None):
        self.nav.setVisible(step is None)
        self.header.removeWidget(self.back)
        self.header.insertWidget(0 if step is None else self.header.count(), self.back)
        self.heading.setText("Settings" if step is None else f"Welcome   /   {step} of 2")
        self.back.setText("Back" if step is None else "Set up later")
        self.back.setIcon(glyph("back") if step is None else QIcon())
        self.api_heading.setText("Connect an AI provider" if step == 1 else "AI providers")
        self.resume_heading.setText("Add your resume" if step == 2 else "Resume")
        if step is not None:
            self.tabs.setCurrentIndex(1 if step == 1 else 3)

    def display_resume(self, name, message="", error=False):
        self.resume_name.setText("Current file  ·  " + name if name else "No resume attached")
        self.attach.setText("Replace resume" if name else "Attach resume")
        self.resume_feedback.setStyleSheet("color:#ff939d;" if error else "color:#87e5ba;")
        self.resume_feedback.setText(message)


    def _sync_navigation(self, index):
        self.show_key.setChecked(False)
        if 0 <= index < len(self.nav_buttons):
            self.nav_buttons[index].setChecked(True)

    def set_appearance(self, values):
        self.appearance_timer.stop()
        self.appearance = normalize_appearance(values)
        self.transparency.blockSignals(True)
        self.restore_hover.blockSignals(True)
        self.transparency.setValue(self.appearance["transparency"])
        self.restore_hover.setChecked(self.appearance["restore_on_hover"])
        self.transparency.blockSignals(False)
        self.restore_hover.blockSignals(False)
        self.transparency_value.setText(f'{self.appearance["transparency"]}%')
        self.appearance_status.clear()
        self.preview.amount = self.appearance['transparency']
        self.preview.update()

    def appearance_changed(self, _value=None):
        self.transparency_value.setText(f"{self.transparency.value()}%")
        self.preview.amount = self.transparency.value()
        self.preview.update()
        self.appearance_timer.start()

    def flush_appearance(self):
        self.appearance_timer.stop()
        values = {"transparency": self.transparency.value(),
                  "restore_on_hover": self.restore_hover.isChecked()}
        if values == self.appearance:
            return True
        try:
            if self.apply_appearance:
                self.apply_appearance(values)
        except OSError:
            self.appearance_status.setStyleSheet("color:#ff949e;")
            self.appearance_status.setText("Unable to save appearance. Check folder permissions.")
            return False
        self.appearance = values
        self.appearance_status.setStyleSheet("color:#87e5ba;")
        self.appearance_status.setText("Saved")
        return True

    def reset_appearance(self):
        self.transparency.setValue(DEFAULT_APPEARANCE["transparency"])
        self.restore_hover.setChecked(DEFAULT_APPEARANCE["restore_on_hover"])
        self.flush_appearance()

    def refresh(self, shortcuts, api_key, status, api_tab=False):
        self.record.cancel_capture()
        self.visibility.cancel_capture()
        self.record.setText(shortcuts["record"])
        self.visibility.setText(shortcuts["visibility"])
        self.show_key.setChecked(False)
        self.provider.setCurrentIndex(self.provider.findData(active_provider()))
        self.load_profile()
        self.key_status.clear()
        self.api_status.clear()
        self.connection_status.setText(status)
        self.tabs.setCurrentIndex(1 if api_tab else 0)

    def clear_sensitive_fields(self):
        self.show_key.setChecked(False)
        self.api.set_saved(None)

    def reset_shortcuts(self):
        self.record.cancel_capture()
        self.visibility.cancel_capture()
        self.record.setText(DEFAULT_SHORTCUTS["record"])
        self.visibility.setText(DEFAULT_SHORTCUTS["visibility"])

    def save_shortcuts(self):
        try:
            values = validate_shortcuts(self.record.text(), self.visibility.text())
            self.apply_shortcuts(values)
        except (ValueError, OSError, RuntimeError) as exc:
            self.key_status.setStyleSheet("color:#ff949e;")
            self.key_status.setText(str(exc))
            return
        self.record.cancel_capture()
        self.visibility.cancel_capture()
        self.record.setText(values["record"])
        self.visibility.setText(values["visibility"])
        self.key_status.setStyleSheet("color:#87e5ba;")
        self.key_status.setText("Shortcuts saved.")

    def load_profile(self, *_):
        code = self.provider.currentData()
        key, model = profile(code)
        self.show_key.setChecked(False)
        self.api.set_saved(key)
        self.apply_provider_controls()
        self.model.hidePopup()
        self._pending_catalog = None
        self.update_models(code, model)
        self.api_status.clear()

    def apply_provider_controls(self):
        code = self.provider.currentData()
        self.api.setEnabled(code != "OLLAMA")
        self.paste.setEnabled(code != "OLLAMA")
        if code == "OLLAMA":
            self.api.setPlaceholderText("No API key required")
        elif code == "LMSTUDIO" and not self.api.has_saved_key:
            self.api.setPlaceholderText("Optional local server token")

    def _apply_pending_catalog(self):
        code, self._pending_catalog = self._pending_catalog, None
        if code is not None:
            self.update_models(code)

    def update_models(self, code, selected=None):
        if self.provider.currentData() != code:
            return
        if self.model.options is not None:
            self._pending_catalog = code
            return
        current = selected if selected is not None else self.model.currentText().strip()
        names = self.catalogs.get(code, [])
        # Preserve the current typed/selected model, including if it is not in the catalog.
        # Only replace the unsaved local placeholder with a discovered model.
        if code in LOCAL_PROVIDERS and names and (not current or current == PROVIDERS[code][1]):
            saved = saved_api_key(code + "_MODEL")
            if not saved and current not in names:
                current = names[0]
        current = current or PROVIDERS[code][1]
        self.model.blockSignals(True)
        try:
            self.model.clear()
            self.model.addItems(list(dict.fromkeys([current, *names])))
            self.model.setCurrentIndex(0)
        finally:
            self.model.blockSignals(False)
        self.catalog_status.setText(self.catalog_errors.get(code) or (
            f"{len(names)} models found. You can also enter a model ID." if names else
            "Start the local server, download a model, then Refresh." if code in LOCAL_PROVIDERS else
            "Refresh with your key or type a model ID."))

    def feedback(self, text, error=False):
        self.api_status.setStyleSheet("color:#ff949e;" if error else "color:#87e5ba;")
        self.api_status.setText(text)

    def save_api(self):
        try:
            self.apply_key(self.api.text())
        except ValueError as exc:
            self.feedback(str(exc), True)
        except Exception:
            self.feedback("Could not save key. Check folder permissions and try again.", True)
        else:
            self.feedback("Checking connection…")
