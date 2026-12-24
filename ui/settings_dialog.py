from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon, QColor, QPainter, QPen, QFont
from core.providers import PROVIDERS, profile, active_provider
from ui.inline_choice import InlineChoice
from ui.window_chrome import glyph
from ui.shortcut_capture import ShortcutCapture
from PySide6.QtWidgets import (
    QCheckBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QSlider, QFrame,
    QPushButton, QTabWidget, QVBoxLayout, QWidget, QApplication,
)

from core.user_settings import DEFAULT_SHORTCUTS, validate_shortcuts, DEFAULT_APPEARANCE, normalize_appearance


class AppearancePreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.amount = 50
        self.setMinimumHeight(165)
        self.setAccessibleName("Workspace appearance preview")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(self.width() / 320, self.height() / 165)
        painter.setPen(QPen(QColor("#36664a"), 1))
        painter.setBrush(QColor("#071710"))
        painter.drawRoundedRect(1, 1, 318, 163, 9, 9)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#526b80"))
        painter.drawRoundedRect(15, 12, 290, 142, 8, 8)
        painter.setBrush(QColor("#7897a5"))
        for y in range(22, 150, 18):
            painter.drawRoundedRect(26, y, 230, 6, 2, 2)
        painter.setBrush(QColor(0, 0, 0, round(255 * (1 - self.amount / 100))))
        painter.drawRoundedRect(55, 20, 210, 70, 8, 8)
        painter.setPen(QColor("#ffffff"))
        painter.setFont(QFont("Segoe UI", 10))
        painter.drawText(67, 43, "Answer")
        painter.drawText(67, 69, "Here’s how I’d start…")
        painter.end()


class SettingsPage(QWidget):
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
        header.addWidget(back)
        self.heading = title = QLabel("Settings")
        title.setObjectName("appTitle")
        header.addWidget(title)
        header.addStretch()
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
            QSlider::handle:horizontal { background: #ecfff0; width: 18px; margin: -5px 0; border-radius: 9px; }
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
        for index, (label, icon) in enumerate((
            ("Keyboard Shortcuts", "keys"),
            ("AI providers", "key"),
            ("Appearance", "appearance"),
            ("Resume", "resume"),
        )):
            button = QPushButton(label)
            button.setObjectName("settingsNavButton")
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setIcon(glyph(icon))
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
        note = QLabel("Keys stay in the unencrypted local .env file. The selected provider receives questions, transcripts and relevant resume excerpts. Your session history stays visible when you switch providers. Prior messages are not forwarded to the new provider.")
        note.setWordWrap(True)
        api_form.addRow(note)
        self.provider = InlineChoice()
        self.provider.setAccessibleName("Provider")
        for code, (label, model, _) in PROVIDERS.items():
            self.provider.addItem(label, code)
        api_form.addRow("Provider", self.provider)
        self.model = QLineEdit()
        api_form.addRow("Model ID", self.model)
        self.api = QLineEdit(api_key or "")
        self.api.setEchoMode(QLineEdit.EchoMode.Password)
        self.api.setPlaceholderText("Enter API key")
        api_form.addRow("API key", self.api)
        show = self.show_key = QPushButton("Show key")
        show.setCheckable(True)
        show.toggled.connect(lambda checked: (
            self.api.setEchoMode(QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password),
            show.setText("Hide key" if checked else "Show key")
        ))
        key_actions = QHBoxLayout()
        key_actions.setSpacing(8)
        key_actions.addWidget(show)
        paste = QPushButton("Paste key")
        paste.clicked.connect(lambda: self.api.setText(QApplication.clipboard().text().strip()))
        key_actions.addWidget(paste)
        api_form.addRow(key_actions)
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
        tabs.addTab(api, "API key")

        appearance = QWidget()
        appearance_form = QFormLayout(appearance)
        appearance_form.setContentsMargins(24, 24, 24, 24)
        appearance_form.setVerticalSpacing(16)
        explanation = QLabel("Adjust the black overlay while capture protection is on. Text and controls stay readable. This slider never changes capture protection.")
        explanation.setWordWrap(True)
        appearance_heading = QLabel("Appearance")
        appearance_heading.setObjectName("settingsHeading")
        appearance_form.addRow(appearance_heading)
        appearance_form.addRow(explanation)
        self.transparency = QSlider(Qt.Orientation.Horizontal)
        self.transparency.setRange(0, 100)
        self.transparency.setValue(50)
        self.transparency_value = QLabel("50%")
        slider_row = QHBoxLayout()
        slider_row.addWidget(self.transparency, 1)
        slider_row.addWidget(self.transparency_value)
        slider_card = QFrame()
        slider_card.setObjectName("settingsCard")
        slider_layout = QVBoxLayout(slider_card)
        slider_layout.addWidget(QLabel("Interface transparency"))
        slider_layout.addLayout(slider_row)
        appearance_form.addRow(slider_card)
        minimum = QLabel("0% = solid · 100% = nearly clear background.")
        minimum.setWordWrap(True)
        appearance_form.addRow(minimum)
        self.restore_hover = QCheckBox("Darken the background while hovering")
        self.restore_hover.setChecked(True)
        hover_card = QFrame()
        hover_card.setObjectName("settingsCard")
        QVBoxLayout(hover_card).addWidget(self.restore_hover)
        appearance_form.addRow(hover_card)
        preview_card = QFrame()
        preview_card.setObjectName("settingsCard")
        preview_layout = QVBoxLayout(preview_card)
        preview_layout.addWidget(QLabel("Live Preview · overlay background"))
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
        info = QLabel("Attach a PDF, DOCX, TXT or MD file up to 12 MB. Your resume helps tailor answers to your experience. You can continue without one.")
        info.setWordWrap(True)
        details.addWidget(info)
        self.resume_name = QLabel()
        self.resume_name.setTextFormat(Qt.TextFormat.PlainText)
        self.resume_name.setWordWrap(True)
        details.addWidget(self.resume_name)
        self.attach = QPushButton("Attach resume")
        self.attach.setIcon(glyph("resume"))
        self.attach.setObjectName("primaryButton")
        details.addWidget(self.attach)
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
        self.api.setEchoMode(QLineEdit.EchoMode.Password)
        self.provider.setCurrentIndex(self.provider.findData(active_provider()))
        self.load_profile()
        self.api.setText(api_key or "")
        self.key_status.clear()
        self.api_status.clear()
        self.connection_status.setText(status)
        self.tabs.setCurrentIndex(1 if api_tab else 0)

    def clear_sensitive_fields(self):
        self.show_key.setChecked(False)
        self.api.clear()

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
        self.api.setText(key or "")
        self.model.setText(model)
        self.api_status.clear()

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
