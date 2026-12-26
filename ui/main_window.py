import html
import sys
import re
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, QTimer, QStandardPaths, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QPushButton, QScrollArea, QApplication, QSizePolicy, QStackedWidget, QTextBrowser,
    QListWidget, QListWidgetItem, QVBoxLayout, QWidget, QSystemTrayIcon, QMenu,
)

from core.answer_generator import AnswerGenerator
from core.providers import discover_models, active_provider, profile, make_client, PROVIDERS, LOCAL_PROVIDERS, is_configured
from core.user_settings import clean_key, config_dir, migrate_keys
from ui.hotkeys import Hotkeys
from ui.shortcut_capture import ShortcutCapture
from core.resume_rag import ResumeRAG
from ui.windows_window_privacy import set_window_capture_exclusion
from ui.rich_text import format_response_html
from ui.worker import FunctionWorker
from ui.settings_dialog import SettingsPage
from core.user_settings import load_shortcuts, save_shortcuts, save_api_key, save_local_provider, load_appearance, save_appearance
from ui.inline_choice import InlineChoice
from ui.window_chrome import glyph, TitleBar, ResizableFrame, background_alpha


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AI Meeting Assistant")
        self.setWindowIcon(
            QIcon(str(Path(__file__).resolve().parents[1] / "assets" / "interview-copilot.svg"))
        )
        self.tray = None
        self._tray_mode = sys.platform == "win32" and QSystemTrayIcon.isSystemTrayAvailable()
        if self._tray_mode:
            # A conventional Windows tool window with an explicit tray entry.
            self.setWindowFlag(Qt.WindowType.Tool, True)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(360, 140)
        screen = self.screen().availableGeometry()
        self.setGeometry(screen.x() + round(screen.width() * .2), screen.top(),
                         round(screen.width() * .6), round(screen.height() * .3))
        self.setStyleSheet("""
            QMainWindow, QStackedWidget { background:transparent; }
            QWidget { color:#f2f6fa; font: 14px "Segoe UI"; }
            QLabel { background:transparent; }
            QPushButton, QLineEdit, QListWidget, QComboBox {
                background:#1d282c; border:1px solid #354549; border-radius:8px; padding:7px;
            }
            QPushButton:hover, QPushButton:focus, QLineEdit:focus { border-color:#69dcac; }
            QPushButton:disabled { color:#89949a; }
            QPushButton#primaryButton { background:#72e1b1; color:#08261d; font-weight:700; }
            QLabel#appTitle { font-size:19px; font-weight:600; }
            QLabel#section { font-size:15px; font-weight:600; color:#c8e8df; }
            QToolButton { font-size:11px; color:#e6f0f1; border-radius:7px; }
            QListWidget::item { padding:7px; border-radius:5px; }
            QListWidget::item:selected { background:#245349; color:#effff8; }
            QListWidget::item:hover { background:#2f464b; }
            QListWidget#choiceList { background:#182328; border-color:#69dcac; padding:4px; }
            QComboBox:hover, QComboBox:focus { border-color:#69dcac; }
            QToolButton#tool, QToolButton#record, QToolButton#exit {
                font: 11px "Segoe UI"; padding:0; border:none; background:rgba(255,255,255,22);
            }
            QToolButton#tool:hover, QToolButton#record:hover { background:#475356; }
            QToolButton#exit:hover, QToolButton#record[recording="true"] { background:#b42644; }
            QToolButton#record { color:#ff8592; }
            QToolButton#tool[privacyState="on"] { color:#76f5ba; }
            QToolButton#tool[privacyState="unavailable"] { color:#ff949e; }
            QScrollArea { border:none; background:#101619; }
            QScrollBar:vertical { background:transparent; width:8px; }
            QScrollBar::handle:vertical { background:#738486; border-radius:4px; min-height:20px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
        """)
        self.pool = QThreadPool.globalInstance()
        self._active_workers = set()
        self.shortcuts = load_shortcuts()
        self.appearance = load_appearance()
        self._capture_privacy_state = 'off'
        self.catalog_jobs = set()
        self.catalog_versions = {}
        self.migration_error = False
        try:
            migrate_keys(PROVIDERS)
        except (OSError, ValueError):
            self.migration_error = True
        self.provider = active_provider()
        self.gemini = make_client(self.provider, *profile(self.provider))
        self.rag = ResumeRAG(self.gemini, persist_dir=config_dir() / "vector_db_gemini")
        self.generator = AnswerGenerator(self.gemini, self.rag)
        self.history = []
        self.question_items = {}
        self._next_question_id = 1
        self._active_question_id = None
        self._selected_question_id = None
        self._streamed_answer = ""
        self._capture_privacy_enabled = True
        self.audio = None

        # Render Markdown periodically while streaming instead of rebuilding the
        # entire rich-text document for every token.
        self._stream_render_timer = QTimer(self)
        self._stream_render_timer.setSingleShot(True)
        self._stream_render_timer.setInterval(80)
        self._stream_render_timer.timeout.connect(self._render_streamed_answer)

        self._closing = False
        self._transcribing = False
        self._uploading = False
        self._checking = None
        self.setup_step = None
        self._tools_open = False
        self._collapsed = None
        self._build_ui()
        self._setup_tray()
        self.hotkeys = Hotkeys(self)
        self._setup_audio()
        if not is_configured(self.gemini):
            self._set_status("Add an API key in Settings", True)
        else:
            self._set_status("Ready")
        self._bind_keys()

    def _bind_keys(self):
        failed = self.hotkeys.bind(self.shortcuts)
        self.hide_button.setEnabled(self.tray is not None or "visibility" in self.hotkeys.registered.values())
        self.hide_button.setAccessibleName("Hide or restore " + self.shortcuts["visibility"])
        if failed:
            self._set_status("Shortcut unavailable · " + ", ".join(failed), True)
        return failed

    def nativeEvent(self, kind, message):
        if hasattr(self, "hotkeys") and bytes(kind).startswith(b"windows"):
            action = self.hotkeys.action(message)
            if action:
                if action == "visibility":
                    self._toggle_window_visibility()
                elif self.pages.currentWidget() is self.workspace_page or (self.audio and self.audio.is_recording):
                    self._toggle_recording()
                return True, 0
        return super().nativeEvent(kind, message)

    def _editing_keys(self, old, new):
        if self.hotkeys.api and isinstance(new, ShortcutCapture):
            self.hotkeys.clear()
        elif isinstance(old, ShortcutCapture) and self.isVisible():
            self._bind_keys()

    def _save_shortcuts(self, values):
        try:
            failed = self.hotkeys.bind(values)
            if failed:
                raise ValueError("Already in use or reserved · " + ", ".join(failed))
            save_shortcuts(values)
            self.shortcuts = values
        finally:
            self._bind_keys()

    def _provider_selected(self, *_):
        code = self.settings_page.provider.currentData()
        key, _ = profile(code)
        if key or code in LOCAL_PROVIDERS:
            self._request_catalog(code, key)

    def _refresh_models(self):
        page = self.settings_page
        code = page.provider.currentData()
        try:
            raw = page.api.text() or profile(code)[0] or ""
            key = None if code == "OLLAMA" or (code == "LMSTUDIO" and not raw) else clean_key(raw, code + "_API_KEY")
        except ValueError as exc:
            page.feedback(str(exc), True)
            return
        page.api_status.clear()
        self._request_catalog(code, key)

    def _request_catalog(self, code, key):
        generation = self.catalog_versions.get(code, 0) + 1
        self.catalog_versions[code] = generation
        worker = FunctionWorker(discover_models, code, key, generation)
        self.catalog_jobs.add(worker)
        worker.signals.result.connect(self._catalog_ready)
        worker.signals.finished.connect(self._catalog_finished)
        if self.settings_page.provider.currentData() == code:
            self.settings_page.catalog_status.setText("Checking available models…")
        self.pool.start(worker)

    def _catalog_finished(self, worker):
        self.catalog_jobs.discard(worker)

    def _catalog_ready(self, result):
        code, generation, names, *errors = result
        if self._closing or generation != self.catalog_versions.get(code):
            return
        page = self.settings_page
        if names:
            page.catalogs[code] = names
            page.catalog_errors.pop(code, None)
            page.update_models(code)
        else:
            page.catalog_errors[code] = (errors[0] if errors else "Model refresh failed. Check your key and try again.")
            if page.provider.currentData() == code:
                page.catalog_status.setText(page.catalog_errors[code] + (" Last successful list retained." if page.catalogs.get(code) else ""))

    def _replace_api_key(self, key, check=True):
        if self._transcribing or self._active_workers or (self.audio and self.audio.is_recording):
            raise ValueError("Finish the current operation first.")
        page = self.settings_page
        code = page.provider.currentData()
        raw = key or profile(code)[0] or ""
        key = None if code == "OLLAMA" or (code == "LMSTUDIO" and not raw) else clean_key(raw, code + "_API_KEY")
        candidate = make_client(code, key, page.model.currentText().strip())
        self._checking = (code, candidate)
        page.show_key.setChecked(False)
        for field in (page.provider, page.api, page.model, page.paste, page.refresh_button, page.save_provider):
            field.setEnabled(False)
        self._set_status("Checking connection…")
        worker = FunctionWorker(candidate.health)
        worker.signals.result.connect(self._provider_ready)
        worker.signals.error.connect(self._provider_error)
        self._start_worker(worker)

    def _finish_check(self, message, error=False):
        self._checking = None
        page = self.settings_page
        for field in (page.provider, page.api, page.model, page.paste, page.refresh_button, page.save_provider):
            field.setEnabled(True)
        page.apply_provider_controls()
        self._set_status(message, error)
        page.feedback(message, error)

    def _provider_ready(self, _data):
        code, candidate = self._checking
        try:
            if code in LOCAL_PROVIDERS:
                save_local_provider(code, candidate.chat_model, candidate.api_key)
            else:
                save_api_key(candidate.api_key, code + "_API_KEY", candidate.chat_model)
        except (ValueError, OSError):
            self._finish_check("Could not save. Check folder permissions.", True)
            return
        if self.provider != code:
            # Keep the visible Q&A archive, isolate context sent to each provider.
            self.history.clear()
        self.provider, self.gemini = code, candidate
        self.rag.embedding_client = candidate
        self.generator = AnswerGenerator(candidate, self.rag)
        self.settings_page.api.set_saved(candidate.api_key)
        self._finish_check(PROVIDERS[code][0] + (" · Local model saved" if code in LOCAL_PROVIDERS else " · Key saved"))
        self._request_catalog(code, candidate.api_key)
        if self.setup_step == 1:
            self._close_settings()

    def _provider_error(self, error):
        message = ("Local connection failed. Start the local server and choose an installed model." if self._checking and self._checking[0] in LOCAL_PROVIDERS else "Connection failed. Check internet and model access.")
        if any(word in error.lower() for word in ("401", "403", "api_key_invalid", "access denied")):
            message = "Access denied. Check the API key and permissions."
        elif "429" in error or "limit reached" in error:
            message = "Usage limit reached. Check credits or retry later."
        elif "404" in error:
            message = "Model unavailable. Check the model ID."
        self._finish_check(message, True)

    def _expand(self):
        if self.isMaximized() or self._collapsed is not None:
            return
        self._collapsed = self.geometry()
        area = self.screen().availableGeometry()
        self.resize(min(area.width(), max(800, self.width())),
                    min(area.height(), max(630, self.height())))
        self.move(max(area.left(), min(self.x(), area.right() - self.width() + 1)),
                  max(area.top(), min(self.y(), area.bottom() - self.height() + 1)))

    def _compact(self):
        if self._collapsed is not None and not self._tools_open:
            if not self.isMaximized():
                self.setGeometry(self._collapsed)
            self._collapsed = None

    def start_setup(self):
        """Offer missing setup steps once per launch in the existing window."""
        for code in PROVIDERS:
            key, _ = profile(code)
            if key or code in LOCAL_PROVIDERS:
                self._request_catalog(code, key)
        if is_configured(self.gemini) and self.rag.resume_name():
            if self.migration_error:
                self._set_status("Old keys could not be encrypted. Check folder permissions.", True)
            return
        self._open_settings(api_tab=True)
        self._set_step(2 if is_configured(self.gemini) else 1)
        if self.migration_error:
            self.settings_page.feedback("Could not encrypt old keys. Check file permissions before continuing.", True)

    def _set_step(self, step):
        self.setup_step = step
        self.settings_page.setup_step(step)
        self.settings_scroll.verticalScrollBar().setValue(0)
        self.settings_page.back.setFocus()
        for control in (self.bar.tools, self.bar.settings, self.bar.record):
            control.setVisible(step is None)
        if step == 1:
            self._set_status("Connect a provider or skip this step")
        elif step == 2:
            self._set_status("Resume is optional")

    def _dismiss_lists(self):
        for field in (self.microphone, self.settings_page.provider, self.settings_page.model):
            if field.options is not None:
                field.hidePopup()

    def _toggle_tools(self):
        if isinstance(self.pages.currentWidget(), QFileDialog):
            self.pages.currentWidget().reject()
            return
        if self.pages.currentWidget() is not self.workspace_page:
            self._close_settings()
            return
        self._dismiss_lists()
        self._tools_open = not self._tools_open
        if self._tools_open:
            self._expand()
        self.tools.setVisible(self._tools_open)
        self._compact()

    def _open_settings(self, checked=False, *, api_tab=False):
        if isinstance(self.pages.currentWidget(), QFileDialog):
            self.pages.currentWidget().reject()
        if self.pages.currentWidget() is self.settings_scroll:
            self._close_settings()
            return
        self._expand()
        self._dismiss_lists()
        self.settings_page.display_resume(self.rag.resume_name())
        self.settings_page.set_appearance(self.appearance)
        self.settings_page.refresh(self.shortcuts, self.gemini.api_key,
                                   self.status.text(), api_tab=api_tab or not is_configured(self.gemini))
        if self.hotkeys.api:
            self.hotkeys.clear()
            free = self.hotkeys.available_alt()
            self._bind_keys()
            self.settings_page.alt_hint.setText(
                f"Alt + letter or digit · {len(free)} of 36 available here · " + " ".join(free))
        self.pages.setCurrentWidget(self.settings_scroll)
        self.settings_scroll.verticalScrollBar().setValue(0)
        self.bar.settings.setFocus()

    def _close_settings(self):
        if self._checking:
            self._set_status("Wait for connection check…")
            return
        self._dismiss_lists()
        if self.setup_step == 1 and not self.rag.resume_name():
            self.settings_page.clear_sensitive_fields()
            self._set_step(2)
            return
        if self.setup_step:
            self._set_step(None)
            if not self._uploading:
                self._set_status("Ready" if is_configured(self.gemini) else "Add an API key in Settings")
        if not self.settings_page.flush_appearance():
            return
        self.settings_page.clear_sensitive_fields()
        self.pages.setCurrentWidget(self.workspace_page)
        self._compact()

    def _save_appearance(self, values):
        save_appearance(values)
        self.appearance = values
        self._refresh_focus_appearance()

    def enterEvent(self, event):
        super().enterEvent(event)
        if hasattr(self, "shell"):
            self._refresh_focus_appearance(True)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._refresh_focus_appearance(False)

    def _refresh_focus_appearance(self, hover=None):
        active = self._capture_privacy_state == "on"
        amount = self.appearance["transparency"]
        if self.appearance["restore_on_hover"] and (self.underMouse() if hover is None else hover):
            amount = min(amount, 20)
        alpha = background_alpha(active, amount)
        self.shell.setStyleSheet(f"QWidget#shell {{background:#{alpha:02x}000000; border-radius:12px;}}")

    def _build_ui(self):
        self.shell = QWidget()
        self.shell.setObjectName("shell")
        self.shell.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self.shell)
        layout.setContentsMargins(5, 3, 5, 4)
        layout.setSpacing(1)
        self.bar = TitleBar(self)
        layout.addWidget(self.bar)
        self.status = self.bar.status
        self.record_button = self.bar.record
        self.hide_button = self.bar.hide_control
        self.privacy_button = self.bar.privacy
        self.pages = QStackedWidget()
        self.pages.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(ResizableFrame(self, self.shell))
        self.workspace_page = QWidget()
        self.pages.addWidget(self.workspace_page)
        root = QVBoxLayout(self.workspace_page)
        root.setContentsMargins(5, 0, 5, 2)
        self.answer_view = QTextBrowser()
        self.answer_view.setOpenLinks(False)
        self.answer_view.setPlaceholderText("Your answer will appear here.")
        self.answer_view.setStyleSheet("background:transparent; border:none; padding:5px; font-size:16px;")
        self.answer_view.viewport().setAutoFillBackground(False)
        root.addWidget(self.answer_view, 1)
        self.tools = QScrollArea()
        self.tools.setWidgetResizable(True)
        tools = QWidget()
        controls = QVBoxLayout(tools)
        tools.setObjectName("sessionTools")
        tools.setStyleSheet("QWidget#sessionTools {background:#131d21; border-radius:10px;}")
        controls.setContentsMargins(14, 12, 14, 12)
        controls.setSpacing(8)
        self.tools.setWidget(tools)
        root.addWidget(self.tools, 1)
        self.tools.hide()
        row = QHBoxLayout()
        self.upload = QPushButton("Upload resume")
        self.upload.clicked.connect(self.upload_resume)
        self.upload.setIcon(glyph("resume"))
        self.microphone = InlineChoice()
        self.microphone.setAccessibleName("Microphone")
        self.microphone.setPlaceholderText("System default")
        self.refresh_microphones_button = QPushButton("Refresh")
        self.refresh_microphones_button.clicked.connect(self._refresh_microphones)
        self.refresh_microphones_button.setIcon(glyph("refresh"))
        self.microphone.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        for widget in (self.upload, QLabel("Microphone"), self.microphone, self.refresh_microphones_button):
            row.addWidget(widget)
        row.setStretch(2, 1)
        controls.addLayout(row)
        self.audio_hint = QLabel("Microphone and system audio · local transcription")
        self.audio_hint.setWordWrap(True)
        controls.addWidget(self.audio_hint)
        self.audio_hint.setStyleSheet("color:#aabfc5; font-size:12px;")
        self.history_heading = QLabel("Session history")
        self.history_heading.setObjectName("section")
        controls.addWidget(self.history_heading)
        self.questions_empty = QLabel("Record or type a question. Answers stay here until you close the app.")
        controls.addWidget(self.questions_empty)
        self.question_list = QListWidget()
        self.question_list.setAccessibleName("Session questions")
        self.question_list.setMinimumHeight(86)
        self.question_list.currentItemChanged.connect(self._show_selected_question)
        controls.addWidget(self.question_list)
        self.question_list.hide()
        self.answer_header_hint = QLabel("")
        self.answer_header_hint.setTextFormat(Qt.TextFormat.PlainText)
        self.answer_header_hint.setWordWrap(True)
        controls.addWidget(self.answer_header_hint)
        composer = QHBoxLayout()
        self.question = QLineEdit()
        self.question.setPlaceholderText("Ask a question…")
        self.question.returnPressed.connect(self.ask)
        self.ask_button = QPushButton("Ask")
        self.ask_button.setIcon(glyph("ask"))
        self.ask_button.setObjectName("primaryButton")
        self.ask_button.clicked.connect(self.ask)
        composer.addWidget(self.question, 1)
        composer.addWidget(self.ask_button)
        controls.addLayout(composer)
        self.settings_page = SettingsPage(self.shortcuts, None, self._save_shortcuts,
                                         self._replace_api_key, self._close_settings,
                                         apply_appearance=self._save_appearance)
        self.settings_page.attach.clicked.connect(self.upload_resume)
        self.settings_page.refresh_models.connect(self._refresh_models)
        self.settings_page.provider.currentIndexChanged.connect(self._provider_selected)
        self.settings_page.drop_zone.selected.connect(self._index_resume)
        self.settings_page.drop_zone.rejected.connect(self._invalid_drop)
        self.settings_scroll = QScrollArea()
        self.settings_page.tabs.currentChanged.connect(self._tab_changed)
        self.settings_scroll.setWidgetResizable(True)
        self.settings_scroll.setWidget(self.settings_page)
        self.settings_page.setStyleSheet(self.settings_page.styleSheet() +
                                         "SettingsPage {background:#101619;}")
        self.pages.addWidget(self.settings_scroll)
        QApplication.instance().focusChanged.connect(self._editing_keys)

    def _tab_changed(self, index):
        self._dismiss_lists()
        self.settings_scroll.verticalScrollBar().setValue(0)

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_capture_privacy()

    def _toggle_capture_privacy(self):
        self._dismiss_lists()
        self._capture_privacy_enabled = not self._capture_privacy_enabled
        self._apply_capture_privacy()
        if self._capture_privacy_state != "unavailable":
            self._set_status("Capture protection " + self._capture_privacy_state)

    def _apply_capture_privacy(self):
        enabled = self._capture_privacy_enabled
        ok, detail = set_window_capture_exclusion(self, enabled)

        if enabled and not ok:
            state = "unavailable"
            label = "SCREEN CAPTURE PROTECTION: UNAVAILABLE"
        elif enabled:
            state = "on"
            label = "SCREEN CAPTURE PROTECTION: ON"
        else:
            state = "off"
            label = "SCREEN CAPTURE PROTECTION: OFF"

        self._capture_privacy_state = state if ok else "unavailable"
        if not ok and not enabled:
            label = "SCREEN CAPTURE PROTECTION: UNAVAILABLE"
            state = "unavailable"
        self.privacy_button.setAccessibleName(label)
        self.bar.set_protection(state)
        self.privacy_button.setProperty("privacyState", state)
        self.privacy_button.style().unpolish(self.privacy_button)
        self.privacy_button.style().polish(self.privacy_button)
        self._refresh_focus_appearance()
        if not ok:
            self._set_status("Capture protection unavailable", True)
        elif self.status.text() == "Capture protection unavailable":
            self._set_status("Ready")

    def _setup_tray(self):
        if not self._tray_mode:
            return
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("AI Meeting Assistant")
        self.tray_menu = QMenu(self)
        self.tray_menu.addAction("Restore window", self._restore_window)
        self.tray_menu.addAction("Quit AI Meeting Assistant", self.close)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._restore_window()

    def _minimize_window(self):
        if self.tray is not None:
            if self.isVisible():
                self._toggle_window_visibility()
        else:
            self.showMinimized()

    def _toggle_window_visibility(self):
        if self.isVisible() and not self.isMinimized():
            self._dismiss_lists()
            if isinstance(QApplication.focusWidget(), ShortcutCapture):
                self.bar.settings.setFocus()
                self._bind_keys()
            self.settings_page.show_key.setChecked(False)
            popup = QApplication.activePopupWidget()
            if popup:
                popup.close()
            self.hide()
            return
        self._restore_window()

    def _restore_window(self):
        if self._closing:
            return
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def _setup_audio(self):
        try:
            from audio.controller import AudioController

            self.audio = AudioController()
            self.audio.recording_changed.connect(self._recording_changed)
            self.audio.transcript_ready.connect(self._audio_transcript_ready)
            self.audio.error.connect(self._audio_error)
            self.microphone.currentIndexChanged.connect(self._microphone_changed)
            self._refresh_microphones()
        except Exception as exc:
            self.audio_hint.setText(
                "Audio dependencies unavailable. Install requirements-audio-windows.txt"
            )
            self.record_button.setEnabled(False)

    def _refresh_microphones(self):
        if self.audio is None:
            return
        try:
            selected = self.microphone.currentData()
            self.microphone.blockSignals(True)
            self.microphone.clear()
            self.microphone.addItem("System default (Windows)", None)
            for index, name, is_default in self.audio.list_input_devices():
                label = name + (" · Windows default" if is_default else "")
                self.microphone.addItem(label, index)
            target = self.microphone.findData(selected)
            self.microphone.setCurrentIndex(target if target >= 0 else 0)
            self.microphone.blockSignals(False)
            self.audio.set_input_device(self.microphone.currentData())
        except Exception as exc:
            self.microphone.blockSignals(False)
            self.audio_hint.setText("Could not list microphones: " + str(exc))

    def _microphone_changed(self, _index):
        if self.audio is None:
            return
        try:
            self.audio.set_input_device(self.microphone.currentData())
            self.audio_hint.setText("Microphone: " + self.microphone.currentText())
        except Exception as exc:
            self.audio_hint.setText("Microphone selection failed: " + str(exc))

    def _start_worker(self, worker):
        # QRunnable auto-deletion is disabled; keep the Python wrapper and its
        # signal object alive until the worker has posted all result/error events.
        self._active_workers.add(worker)
        worker.signals.finished.connect(self._release_worker)
        self.pool.start(worker)

    def _release_worker(self, worker):
        self._active_workers.discard(worker)

    def _set_status(self, text, warning=False):
        color = "#ff939d" if warning else "#b8e7d8"
        for label in (self.status, self.settings_page.connection_status):
            label.setStyleSheet(f"color:{color}; font-size:13px; font-weight:600;")
            label.setText(text)

    def upload_resume(self):
        if self._uploading or self._checking:
            return
        self._dismiss_lists()
        self._picker_origin = self.pages.currentWidget()
        picker = QFileDialog(self, "Select resume", str(Path.home()),
                             "Documents (*.pdf *.docx *.txt *.md)")
        picker.setOption(QFileDialog.Option.DontUseNativeDialog)
        places = QStandardPaths.StandardLocation
        shortcuts = [QStandardPaths.writableLocation(location) for location in
                     (places.DownloadLocation, places.DocumentsLocation, places.DesktopLocation, places.HomeLocation)]
        picker.setSidebarUrls([QUrl.fromLocalFile(path) for path in dict.fromkeys(shortcuts) if path]
                              + [QUrl("file:")])
        picker.setFileMode(QFileDialog.FileMode.ExistingFile)
        picker.setWindowFlags(Qt.WindowType.Widget)
        picker.setStyleSheet("""
            QFileDialog { background:#131d21; }
            QTreeView, QListView { background:#182328; selection-background-color:#245349; }
            QHeaderView::section { background:#203036; color:#dce9ea; padding:6px; border:none; }
            QToolButton { background:#25373c; padding:5px; }
            QToolButton:hover { background:#355157; }
            QLabel#location { color:#b8e7d8; padding:6px; }
        """)
        # The standard file dialog creates extra popup windows for these lists.
        # Show the path and the single supported filter as inline labels instead.
        for combo in picker.findChildren(QComboBox):
            location = combo.objectName() == "lookInCombo"
            text = picker.directory().absolutePath() if location else combo.currentText()
            label = QLabel(text, picker)
            label.setObjectName("location")
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            picker.layout().replaceWidget(combo, label)
            combo.hide()
            if location:
                picker.directoryEntered.connect(label.setText)
                combo.currentTextChanged.connect(label.setText)
        for edit in picker.findChildren(QLineEdit):
            edit.setCompleter(None)
        picker.setLabelText(QFileDialog.DialogLabel.Accept, "Attach resume")
        self.pages.addWidget(picker)
        self.pages.setCurrentWidget(picker)
        picker.fileSelected.connect(self._index_resume)
        picker.finished.connect(self._picker_closed)

    def _picker_closed(self, _result):
        picker = self.sender()
        self.pages.setCurrentWidget(self._picker_origin)
        self.pages.removeWidget(picker)
        picker.deleteLater()

    def _invalid_drop(self, message):
        self.settings_page.display_resume(self.rag.resume_name(), message, True)

    def _index_resume(self, path):
        if self._checking:
            self._invalid_drop("Finish checking the provider before attaching your resume.")
            return
        if self._uploading or not path:
            return
        self._uploading = True
        self.upload.setEnabled(False)
        self.settings_page.drop_zone.setEnabled(False)
        self.settings_page.display_resume(self.rag.resume_name(), "Reading resume…")
        self.audio_hint.setStyleSheet("")
        self.audio_hint.clear()
        self._set_status("Reading resume…")
        worker = FunctionWorker(self.rag.add_file, path)
        worker.signals.result.connect(self._resume_done)
        worker.signals.error.connect(self._resume_error)
        self._start_worker(worker)

    def _resume_done(self, count):
        self._uploading = False
        self.upload.setEnabled(True)
        self.settings_page.drop_zone.setEnabled(True)
        self.settings_page.display_resume(self.rag.resume_name(), "Resume ready · " + ("local keyword index" if self.rag.last_index_mode == "keyword" else "semantic index"))
        if self.setup_step == 2:
            self._close_settings()
        self._set_status(f"Resume ready · {count} sections indexed" if is_configured(self.gemini) else "Resume ready · Add a key in Settings")

    def _resume_error(self, error):
        self._uploading = False
        self.upload.setEnabled(True)
        self._set_status("Resume upload failed", True)
        self.audio_hint.setStyleSheet("color:#ff939d")
        self.audio_hint.setTextFormat(Qt.TextFormat.PlainText)
        self.audio_hint.setText(error.removeprefix("ValueError: ")[:220] if error.startswith("ValueError:")
                                else "Could not index this resume. Check provider access and try again.")

        self.settings_page.drop_zone.setEnabled(True)
        self.settings_page.display_resume(self.rag.resume_name(), self.audio_hint.text(), True)

    def ask(self):
        question = self.question.text().strip()
        if not question:
            return
        if self._transcribing or (self.audio and self.audio.is_recording) or not self.ask_button.isEnabled() or self._checking:
            return
        if not is_configured(self.gemini):
            self._open_settings(api_tab=True)
            return
        self.bar.latency.begin()
        self.question.clear()
        question_id = self._add_question(question)
        self._active_question_id = question_id
        self.ask_button.setEnabled(False)
        self._set_status("Preparing response…")
        self._begin_answer_stream(question_id)
        worker = FunctionWorker(
            self.generator.answer,
            question,
            list(self.history),
            with_progress=True,
            with_stage=True,
        )
        worker.signals.stage.connect(self._answer_stage)
        worker.signals.progress.connect(self._answer_progress)
        worker.signals.result.connect(
            lambda answer, qid=question_id: self._answer_done(qid, question, answer)
        )
        worker.signals.error.connect(
            lambda error, qid=question_id: self._question_error(qid, error)
        )
        self._start_worker(worker)

    @staticmethod
    def _question_label_from_transcript(transcript):
        source = transcript
        marker = "[OTHER PARTICIPANTS / SYSTEM AUDIO]"
        if marker in transcript:
            source = transcript.split(marker, 1)[1]
        sentences = [
            part.strip()
            for part in re.split(r"(?<=[?.!])\s+", source)
            if part.strip()
        ]
        questions = [part for part in sentences if part.endswith("?")]
        label = questions[-1] if questions else (sentences[-1] if sentences else source.strip())
        label = " ".join(label.split())
        if not label:
            label = "Interview recording"
        return label[:117].rstrip() + ("…" if len(label) > 120 else "")

    def _audio_transcript_ready(self, transcript):
        if self._closing:
            return
        self._transcribing = False
        question = self._question_label_from_transcript(transcript)
        question_id = self._add_question(question)
        self._active_question_id = question_id
        self.ask_button.setEnabled(False)
        self._set_status("Finding relevant context…")
        self._begin_answer_stream(question_id)
        worker = FunctionWorker(
            self.generator.answer_from_transcript,
            transcript,
            list(self.history),
            with_progress=True,
            with_stage=True,
        )
        worker.signals.stage.connect(self._answer_stage)
        worker.signals.progress.connect(self._audio_answer_progress)
        worker.signals.result.connect(
            lambda result, qid=question_id, label=question:
                self._audio_answer_done(qid, label, result)
        )
        worker.signals.error.connect(
            lambda error, qid=question_id: self._question_error(qid, error)
        )
        self._start_worker(worker)

    def _add_question(self, question):
        question = " ".join(str(question).split())
        question_id = self._next_question_id
        self._next_question_id += 1
        self.question_items[question_id] = {
            "question": question,
            "answer": "",
            "status": "pending",
        }
        visible = question if len(question) <= 105 else question[:102].rstrip() + "…"
        item = QListWidgetItem(f"Q{question_id:02d}  {visible}")
        item.setData(Qt.ItemDataRole.UserRole, question_id)
        self.question_list.addItem(item)
        self.history_heading.setText(f"Session history   ·   {self.question_list.count()}")
        self.question_list.setVisible(True)
        self.questions_empty.hide()
        self.question_list.setCurrentItem(item)
        self.question_list.scrollToBottom()
        return question_id

    def _show_selected_question(self, current, _previous):
        if current is None:
            self._selected_question_id = None
            return
        question_id = current.data(Qt.ItemDataRole.UserRole)
        entry = self.question_items.get(question_id)
        if entry is None:
            return
        self._selected_question_id = question_id
        question = entry["question"]
        self.answer_header_hint.setText(question)
        if entry["status"] == "pending" and question_id == self._active_question_id and self._streamed_answer:
            self._render_streamed_answer()
        elif entry["status"] == "pending":
            self.answer_view.setHtml(
                "<p style='color:#9fb7d6;'>Generating answer…</p>"
            )
        elif entry["status"] == "partial_error":
            warning = (
                "<hr><div style='color:#ffb4a8;'>"
                "<b>Generation stopped before the answer was complete.</b> "
                "The response above has been retained. You can continue by asking a follow-up."
                "</div>"
            )
            self.answer_view.setHtml(format_response_html(entry["answer"]) + warning)
        elif entry["status"] == "error":
            self.answer_view.setHtml(
                "<p style='color:#ffb4a8;'>This answer could not be generated.</p>"
            )
        elif entry["answer"]:
            self.answer_view.setHtml(format_response_html(entry["answer"]))
        else:
            self.answer_view.clear()

    def _question_error(self, question_id, error):
        if self._closing:
            return
        entry = self.question_items.get(question_id)
        self.bar.latency.fail()
        partial_answer = self._streamed_answer if question_id == self._active_question_id else ""
        if entry is not None:
            # Keep whatever the provider streamed before the request failed.
            entry["answer"] = partial_answer
            entry["status"] = "partial_error" if partial_answer.strip() else "error"
        self._stream_render_timer.stop()
        self.ask_button.setEnabled(True)
        self._set_status(
            "Response interrupted" if partial_answer.strip() else "Error",
            warning=True,
        )
        if self._selected_question_id == question_id:
            safe_error = html.escape(str(error)[:3000])
            if partial_answer.strip():
                self.answer_view.setHtml(
                    format_response_html(partial_answer)
                    + "<hr><div style='color:#ffb4a8;'>"
                    "<b>Generation stopped unexpectedly.</b> "
                    "Your partial response is saved above; it has not been discarded."
                    "<br><span style='color:#9fb7a6;'>Technical details:</span>"
                    f"<pre style='white-space:pre-wrap;color:#ffd7d2;'>{safe_error}</pre>"
                    "</div>"
                )
            else:
                self.answer_view.setHtml(
                    "<div style='color:#ffb4a8;'>"
                    "<h3>Response generation failed</h3>"
                    "<p>No response text was received. Technical details:</p>"
                    f"<pre style='white-space:pre-wrap;color:#ffd7d2;'>{safe_error}</pre>"
                    "<p style='color:#9fb7a6;'>You can try again. Full details are saved in the application log.</p>"
                    "</div>"
                )

    def _answer_stage(self, stage):
        self._set_status(stage)

    def _answer_progress(self, token):
        if self._closing:
            return
        self._streamed_answer += token
        if self.bar.latency.timer.isActive():
            if not token.strip():
                return
            self.bar.latency.first_text()
            self._set_status("Answering…")
            if self._selected_question_id == self._active_question_id:
                self._render_streamed_answer()
            return
        if self._selected_question_id == self._active_question_id and not self._stream_render_timer.isActive():
            self._stream_render_timer.start()

    def _audio_answer_progress(self, token):
        self._answer_progress(token)

    def _begin_answer_stream(self, question_id):
        self.bar.latency.begin()
        self._stream_render_timer.stop()
        self._streamed_answer = ""
        if self._selected_question_id == question_id:
            self.answer_header_hint.setText(
                self.question_items[question_id]["question"]
            )
            self.answer_view.setHtml(
                "<p style='color:#9fb7d6;'>Generating answer…</p>"
            )

    def _render_streamed_answer(self):
        if not self._streamed_answer:
            return
        if self._selected_question_id != self._active_question_id:
            return
        scrollbar = self.answer_view.verticalScrollBar()
        keep_at_bottom = scrollbar.value() >= scrollbar.maximum() - 8
        self.answer_view.setHtml(format_response_html(self._streamed_answer))
        if keep_at_bottom:
            scrollbar.setValue(scrollbar.maximum())

    def _finish_answer_stream(self, question_id, answer):
        if answer.strip():
            self.bar.latency.first_text()
        else:
            self.bar.latency.fail()
        self._stream_render_timer.stop()
        entry = self.question_items.get(question_id)
        if entry is not None:
            entry["answer"] = answer
            entry["status"] = "complete"
        self._streamed_answer = answer
        if self._selected_question_id == question_id:
            self.answer_header_hint.setText(entry["question"] if entry else "Answer")
            self.answer_view.setHtml(format_response_html(answer))
            self.answer_view.verticalScrollBar().setValue(0)

    def _audio_answer_done(self, question_id, question, result):
        if self._closing:
            return
        transcript, answer = result
        self.history.extend([
            {"role": "user", "content": "Live interview transcript:\n" + transcript},
            {"role": "assistant", "content": answer},
        ])
        self._finish_answer_stream(question_id, answer)
        self.ask_button.setEnabled(True)
        self._set_status("Ready")

    def _recording_changed(self, active):
        if self._closing:
            return
        if active:
            self.bar.latency.reset()
            from audio.transcriber import warm_up
            warm_up()
        else:
            self.bar.latency.begin()
        self.audio_hint.setStyleSheet("")
        self._transcribing = not active
        self.record_button.setProperty("recording", bool(active))
        self.record_button.style().unpolish(self.record_button)
        self.record_button.style().polish(self.record_button)
        self.bar.set_recording(active)
        self.record_button.setAccessibleName("Stop recording" if active else "Start recording")
        self.audio_hint.setText(
            f"Recording · {self.shortcuts['record']} stop · {self.shortcuts['visibility']} hide window"
            if active else "Transcribing locally…"
        )
        self.microphone.setEnabled(not active)
        self.refresh_microphones_button.setEnabled(not active)
        self._set_status("Recording…" if active else "Transcribing locally…")

    def _toggle_recording(self):
        if self.audio is not None:
            if not self.audio.is_recording and self.pages.currentWidget() is not self.workspace_page:
                return
            if not self.audio.is_recording and (self._transcribing or self._checking or not self.ask_button.isEnabled()):
                return
            if not self.audio.is_recording and not is_configured(self.gemini):
                self._open_settings(api_tab=True)
                return
            if self.audio.is_recording:
                self.bar.latency.begin()
            self.audio.toggle_recording()

    def _audio_error(self, message):
        if message.startswith("Local transcription failed"):
            self.bar.latency.fail()
            self._transcribing = False
        # Audio warnings can arrive while microphone-only recording continues.
        # Do not make the record button look stopped when the mic is still active.
        recording = bool(self.audio and self.audio.is_recording)
        self._set_status(
            "Recording (microphone only)" if recording else "Audio error",
            warning=True,
        )
        self.audio_hint.setStyleSheet("color:#ff939d")
        self.audio_hint.setText(message)
        self.record_button.setProperty("recording", recording)
        self.record_button.style().unpolish(self.record_button)
        self.record_button.style().polish(self.record_button)
        self.bar.set_recording(recording)
        self.record_button.setAccessibleName("Stop recording" if recording else "Start recording")

    def _answer_done(self, question_id, question, answer):
        if self._closing:
            return
        self.history.extend([
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer},
        ])
        self._finish_answer_stream(question_id, answer)
        self.ask_button.setEnabled(True)
        self._set_status("Ready")

    def closeEvent(self, event):
        self._closing = True
        self.bar.latency.reset()
        self.settings_page.clear_sensitive_fields()
        self._dismiss_lists()
        self.history.clear()
        self.question_items.clear()
        self.question_list.clear()
        self.answer_view.clear()
        self._streamed_answer = ""
        QApplication.instance().focusChanged.disconnect(self._editing_keys)
        self.hotkeys.clear()
        if self.pages.currentWidget() is self.settings_scroll:
            self.settings_page.flush_appearance()
        self._stream_render_timer.stop()
        if self.audio is not None:
            self.audio.shutdown()
        event.accept()
        if self.tray is not None:
            self.tray.hide()
            QTimer.singleShot(0, QApplication.instance().quit)
