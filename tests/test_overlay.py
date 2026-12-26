from types import SimpleNamespace
import pytest
from PySide6.QtCore import Qt, QPoint, QEvent, QCoreApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog
from ui import main_window as ui
from ui.window_chrome import resized_geometry
from core import user_settings, providers
from core.document_loader import isolated_text
from ui.hotkeys import key_codes


@pytest.fixture
def window(qt_app, monkeypatch, tmp_path):
    def offline(*args, **kwargs):
        raise providers.requests.ConnectionError("Offline test")
    monkeypatch.setattr(providers.requests, "get", offline)
    monkeypatch.setattr(providers.requests.Session, "get", offline)
    monkeypatch.setattr(user_settings, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(ui, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(ui, "profile", lambda name: (None, "gemini-test"))
    monkeypatch.setattr(ui.MainWindow, "_setup_audio", lambda self: None)
    monkeypatch.setattr(ui.QSystemTrayIcon, "isSystemTrayAvailable", lambda: False)
    monkeypatch.setattr(ui, "set_window_capture_exclusion", lambda w, enabled: (True, "mock"))
    monkeypatch.setattr(ui.Hotkeys, "__init__", lambda self, w: self.__dict__.update(api=None, registered={}))
    w = ui.MainWindow()
    w.show()
    qt_app.processEvents()
    yield w
    w.pool.waitForDone(5000)
    qt_app.processEvents()
    w.close()
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize("protected", [True, False])
@pytest.mark.parametrize("index", range(8))
def test_drag(window, qt_app, protected, index):
    if not protected:
        window.privacy_button.click()
    assert window._capture_privacy_state == ("on" if protected else "off")
    handle = window.centralWidget().handles[index]
    assert handle.isVisible()
    origin = window.geometry()
    delta = QPoint(15, 10)
    point = handle.rect().center()
    assert window.childAt(handle.mapTo(window, point)) == handle
    QTest.mousePress(handle, Qt.MouseButton.LeftButton, pos=point)
    QTest.mouseMove(handle, point + delta)
    QTest.mouseRelease(handle, Qt.MouseButton.LeftButton, pos=point + delta)
    qt_app.processEvents()
    assert window.geometry() == resized_geometry(origin, delta, handle.edges,
                                                window.minimumSize(), window.maximumSize())
    assert handle._start is None


def test_hide_restore(window, qt_app):
    initial = window.geometry()
    assert initial.width() == round(window.screen().availableGeometry().width() * .6)
    assert initial.height() == round(window.screen().availableGeometry().height() * .3)
    for page in ("answer", "tools", "picker", 0, 1, 2):
        if page == "tools":
            window.bar.tools.click()
        elif page == "picker":
            window.upload.click()
            assert isinstance(window.pages.currentWidget(), QFileDialog)
            assert not window.pages.currentWidget().isWindow()
        elif isinstance(page, int):
            if page == 0:
                window.bar.settings.click()
            window.settings_page.tabs.setCurrentIndex(page)
        current = window.pages.currentWidget()
        window._toggle_window_visibility()
        assert not window.isVisible() and not current.isVisible()
        window._toggle_window_visibility()
        qt_app.processEvents()
        assert current.isVisible()
    window._close_settings()
    window._toggle_tools()
    assert window.geometry() == initial
    window.showMinimized()
    window._toggle_window_visibility()
    assert window.isVisible() and not window.isMinimized()


def test_upload_worker(window, tmp_path, qt_app):
    window.rag.embedding_client = object()
    file = tmp_path / "resume.txt"
    for text in ("data engineering", " ", "new resume"):
        file.write_text(text)
        window._index_resume(str(file))
        window._index_resume(str(file))
        assert len(window._active_workers) == 1
        assert window.pool.waitForDone(5000)
        qt_app.processEvents()
        assert window.isVisible() and window.upload.isEnabled()
        assert ("failed" in window.status.text()) == (not text.strip())
        if not text.strip():
            assert window.rag.retrieve("data") == ["data engineering"]
    assert window.rag.retrieve("resume") == ["new resume"]


def test_parser(tmp_path):
    from docx import Document
    import pymupdf
    path = tmp_path / "Résumé 1.docx"
    doc = Document()
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Engineer"
    doc.save(path)
    assert isolated_text(path) == "Engineer"
    pdf = tmp_path / "Resume.pdf"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((70, 100), "Analyst")
        doc.save(pdf)
    assert "Analyst" in isolated_text(pdf)
    for path in (pdf, path):
        path.write_bytes(b"broken")
        with pytest.raises(ValueError):
            isolated_text(path)


def test_paste_and_registration():
    assert user_settings.clean_key(' GEMINI_API_KEY="AQ.abc+/123=\u200b" ') == "AQ.abc+/123="
    for bad in ("", "   ", "abc def", "a\nb", "OPENAI_API_KEY=key"):
        with pytest.raises(ValueError):
            user_settings.clean_key(bad)
    assert key_codes("Alt+Q") == (0x4001, 81)
    assert key_codes("Ctrl+Alt+R") == (0x4003, 82)


@pytest.mark.parametrize("provider", [p for p in providers.PROVIDERS if p != "GEMINI" and p not in providers.LOCAL_PROVIDERS])
def test_chat(provider, monkeypatch):
    client = providers.make_client(provider, "test", providers.PROVIDERS[provider][1])
    def request(method, url, **opts):
        assert url.startswith(providers.PROVIDERS[provider][2] + "/")
        assert not opts["allow_redirects"]
        if method == "GET":
            data = {"data": []}
        elif provider == "ANTHROPIC":
            assert opts["json"]["system"] == "rules"
            data = {"content": [{"text": "ok"}]}
        else:
            assert opts["json"]["messages"][0]["role"] == "system"
            data = {"choices": [{"message": {"content": "ok"}}]}
        return SimpleNamespace(status_code=200, json=lambda: data)
    monkeypatch.setattr(providers.requests, "request", request)
    client.health()
    assert client.chat([{"role":"system", "content":"rules"}, {"role":"user", "content":"question"}]) == "ok"


def test_key_validation(window, qt_app, monkeypatch):
    window._open_settings()
    page = window.settings_page
    page.provider.setCurrentIndex(page.provider.findData("GROQ"))
    page.api.setText("dummy.key=")
    for status in (401, 200):
        monkeypatch.setattr(providers.requests, "request",
                            lambda *a, **k: SimpleNamespace(status_code=status, json=lambda: {"data":[]}))
        page.save_api()
        assert window.pool.waitForDone(5000)
        qt_app.processEvents()
        assert page.api.isEnabled()
        assert (user_settings.saved_api_key("GROQ_API_KEY") == "dummy.key=") == (status == 200)
        assert ("#ff949e" in page.api_status.styleSheet()) == (status != 200)


def test_alpha_and_buttons(window, qt_app):
    calls = []
    window.audio = SimpleNamespace(is_recording=False, toggle_recording=lambda: calls.append(True),
                                   shutdown=lambda: None)
    window.gemini.api_key = "fake"
    for amount, expected in ((50, 128), (0, 255), (100, 1)):
        window.appearance["transparency"] = amount
        window._refresh_focus_appearance(False)
        qt_app.processEvents()
        image = window.grab().toImage()
        assert image.pixelColor(image.width()//2, image.height()//2).alpha() == expected
        QTest.mouseClick(window.record_button, Qt.MouseButton.LeftButton)
    assert len(calls) == 3
    window.privacy_button.click()
    qt_app.processEvents()
    image = window.grab().toImage()
    assert image.pixelColor(image.width()//2, image.height()//2).alpha() == 255


def test_hotkey_conflict(window):
    held = set()
    def register(hwnd, number, flags, key):
        if key == ord("Q"):
            return False
        held.add(number)
        return True
    keys = window.hotkeys
    keys.api = SimpleNamespace(RegisterHotKey=register,
                               UnregisterHotKey=lambda h, n: held.discard(n))
    keys.hwnd = 1
    assert len(keys.available_alt()) == 35 and not held
    assert keys.bind(user_settings.DEFAULT_SHORTCUTS) == ["Alt+Q"]
    keys.clear()
    assert not held


def test_failed_native_parser(monkeypatch, tmp_path):
    import subprocess
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "reader")
    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(ValueError, match="processing failed"):
        isolated_text(tmp_path / "example.pdf")


def test_worker_answer(window, qt_app):
    window.gemini.api_key = "fake"
    def answer(question, history, on_chunk, on_stage):
        on_stage("Ready")
        on_chunk("Yes")
        return "Yes"
    window.generator.answer = answer
    window.question.setText("Question")
    window.ask()
    assert window.pool.waitForDone(5000)
    qt_app.processEvents()
    assert window.answer_view.toPlainText().strip() == "Yes"
    assert window.ask_button.isEnabled()


@pytest.mark.parametrize("protected", [False, True])
@pytest.mark.parametrize("provider", [False, True])
def test_inline_choices(window, qt_app, protected, provider):
    if not protected:
        window._toggle_capture_privacy()
    if provider:
        window._open_settings(api_tab=True)
        field = window.settings_page.provider
    else:
        window._toggle_tools()
        field = window.microphone
        field.addItems(["first", "second"])
    qt_app.processEvents()
    QTest.mouseClick(field, Qt.MouseButton.LeftButton)
    qt_app.processEvents()
    choices = field.options
    assert choices and choices.isVisible() and choices.window() is window
    assert not choices.isWindow() and qt_app.activePopupWidget() is None
    index = 1 if field.currentIndex() != 1 else 0
    point = choices.visualItemRect(choices.item(index)).center()
    QTest.mouseClick(choices.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert field.currentIndex() == index and field.options is None
    field.showPopup()
    QTest.keyClick(field.options, Qt.Key.Key_Escape)
    assert field.options is None
    field.showPopup()
    window._toggle_window_visibility()
    assert field.options is None
    window._toggle_window_visibility()
    field.showPopup()
    window._toggle_capture_privacy()
    assert field.options is None
    field.showPopup()
    if provider:
        window.settings_page.tabs.setCurrentIndex(3)
    else:
        window._toggle_tools()
    assert field.options is None


def test_setup_skip_and_attach_later(window, qt_app, tmp_path):
    window.gemini.api_key = None
    window.start_setup()
    page = window.settings_page
    assert window.setup_step == 1 and page.tabs.currentIndex() == 1
    page.api.setText("unsaved")
    page.back.click()
    assert window.setup_step == 2 and page.tabs.currentIndex() == 3
    assert not page.api.text()
    page.back.click()
    assert window.pages.currentWidget() is window.workspace_page
    assert window.setup_step is None
    window.bar.settings.click()
    page.nav_buttons[3].click()
    page.attach.click()
    picker = window.pages.currentWidget()
    assert isinstance(picker, QFileDialog)
    assert not any(c.isVisible() for c in picker.findChildren(ui.QComboBox))
    picker.reject()
    assert window.pages.currentWidget() is window.settings_scroll
    assert page.tabs.currentIndex() == 3
    path = tmp_path / "cv.txt"
    path.write_text("Python engineer")
    window._index_resume(str(path))
    assert window.pool.waitForDone(5000)
    qt_app.processEvents()
    assert "cv.txt" in page.resume_name.text()
    page.back.click()
    window.gemini.api_key = "example"
    window.start_setup()
    assert window.pages.currentWidget() is window.workspace_page


def test_history_survives_switch(window, qt_app):
    first = window._add_question("Earlier question")
    window._answer_done(first, "Earlier question", "Earlier answer")
    window._open_settings()
    candidate = providers.make_client("GROQ", "example", "test-model")
    window._checking = ("GROQ", candidate)
    window._provider_ready({})
    assert not window.history
    window._close_settings()
    second = window._add_question("Latest question")
    window._answer_done(second, "Latest question", "Latest answer")
    window._toggle_tools()
    window.question_list.setCurrentRow(0)
    assert "Earlier answer" in window.answer_view.toPlainText()
    window._toggle_window_visibility()
    window._toggle_window_visibility()
    assert window.question_list.count() == 2
    window.question_list.setCurrentRow(1)
    assert "Latest answer" in window.answer_view.toPlainText()


def test_setup_success(window, tmp_path, qt_app):
    window.gemini.api_key = None
    window.start_setup()
    window._checking = ("GROQ", providers.make_client("GROQ", "example", "test-model"))
    window._provider_ready({})
    assert window.setup_step == 2
    path = tmp_path / "sample.txt"
    path.write_text("Analyst")
    window._index_resume(str(path))
    assert window.pool.waitForDone(5000)
    qt_app.processEvents()
    assert window.setup_step is None
    assert window.pages.currentWidget() is window.workspace_page


@pytest.mark.parametrize("provider", list(providers.PROVIDERS))
def test_provider_click_and_reopen(window, qt_app, provider):
    window._open_settings(api_tab=True)
    qt_app.processEvents()
    page = window.settings_page
    combo = page.provider
    QTest.mouseClick(combo, Qt.MouseButton.LeftButton)
    qt_app.processEvents()
    choices = combo.options
    item = choices.item(combo.findData(provider))
    choices.scrollToItem(item)
    QTest.mouseClick(choices.viewport(), Qt.MouseButton.LeftButton,
                     pos=choices.visualItemRect(item).center())
    qt_app.processEvents()
    assert combo.currentData() == provider
    assert page.model.currentText() == providers.PROVIDERS[provider][1]
    page.tabs.setCurrentIndex(2)
    page.tabs.setCurrentIndex(1)
    assert combo.currentData() == provider


def test_catalog_order_and_key_field(window, qt_app):
    window._open_settings(api_tab=True)
    page = window.settings_page
    page.provider.setCurrentIndex(page.provider.findData("GROQ"))
    page.api.set_saved("test-secret-ABC123")
    assert page.api.text() == "" and page.api.placeholderText().startswith("*")
    page.show_key.trigger()
    assert page.api.saved_suffix == "ABC123"
    assert page.api.echoMode() == ui.QLineEdit.EchoMode.Password
    window.catalog_versions.update(GROQ=2, GEMINI=1)
    window._catalog_ready(("GEMINI", 1, ["different"]))
    window._catalog_ready(("GROQ", 2, ["new", "model-2"]))
    window._catalog_ready(("GROQ", 1, ["wrong"]))
    assert page.model.findText("new") >= 0
    assert page.model.findText("wrong") == page.model.findText("different") == -1
    page.model.showPopup()
    choices = page.model.options
    point = choices.visualItemRect(choices.item(1)).center()
    QTest.mouseClick(choices.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert page.model.currentText() == "new"
    window._toggle_window_visibility()
    assert not page.show_key.isChecked()


def test_completed_setup_on_relaunch(window, qt_app, tmp_path, monkeypatch):
    user_settings.save_api_key("test-credential", "GROQ_API_KEY", "saved-model")
    path = tmp_path / "resume.md"
    path.write_text("Python and SQL")
    window.rag.embedding_client = object()
    window.rag.add_file(path)
    monkeypatch.setattr(ui, "profile", providers.profile)
    second = ui.MainWindow()
    seen = []
    monkeypatch.setattr(second, "_request_catalog", lambda code, key: seen.append(code))
    second.show()
    second.start_setup()
    assert "GROQ" in seen
    assert second.provider == "GROQ" and second.gemini.chat_model == "saved-model"
    assert second.pages.currentWidget() is second.workspace_page
    second.close()
    second.deleteLater()


def test_resume_drop(window, qt_app, tmp_path):
    from PySide6.QtCore import QMimeData, QUrl, QPointF
    from PySide6.QtGui import QDropEvent
    window.gemini.api_key = None
    window.start_setup()
    page = window.settings_page
    page.back.click()
    path = tmp_path / "my resume.txt"
    path.write_text("GCP engineer")
    data = QMimeData()
    def drop(urls):
        data.setUrls(urls)
        event = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, data,
                           Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        page.drop_zone.dropEvent(event)
        return event.isAccepted()
    url = QUrl.fromLocalFile(str(path))
    assert not drop([url, url])
    assert not drop([QUrl("https://example.com/cv.pdf")])
    assert not drop([QUrl.fromLocalFile(str(tmp_path))])
    assert drop([url])
    assert window.pool.waitForDone(5000)
    qt_app.processEvents()
    assert window.rag.resume_name() == path.name
    assert window.setup_step is None


def test_picker_shortcuts(window, qt_app, tmp_path, monkeypatch):
    folders = {}
    locations = ui.QStandardPaths.StandardLocation
    for place in (locations.DownloadLocation, locations.DocumentsLocation,
                  locations.DesktopLocation, locations.HomeLocation):
        folder = tmp_path / place.name
        folder.mkdir()
        folders[place] = str(folder)
    monkeypatch.setattr(ui.QStandardPaths, "writableLocation", lambda name: folders[name])
    window._toggle_tools()
    window.upload_resume()
    picker = window.pages.currentWidget()
    urls = [url.toLocalFile() for url in picker.sidebarUrls()]
    from pathlib import Path
    assert [Path(url) for url in urls[:3]] == [Path(f) for f in list(folders.values())[:3]]
    picker.reject()


@pytest.mark.parametrize("elapsed,label", [(1.5, "Fast"), (2.5, "Moderate"), (4, "Slow")])
def test_first_text_latency(window, monkeypatch, elapsed, label):
    clock = [0]
    monkeypatch.setattr("ui.latency.time", SimpleNamespace(monotonic=lambda: clock[0]))
    indicator = window.bar.latency
    window._recording_changed(False)
    clock[0] = 1
    qid = window._add_question("Test")
    window._active_question_id = qid
    window._begin_answer_stream(qid)
    window._answer_progress(" ")
    assert indicator.timer.isActive()
    clock[0] = elapsed
    indicator.refresh()
    assert ("Slow" if elapsed >= 4 else "Waiting") in indicator.accessibleDescription()
    window._answer_progress("First")
    assert "First" in window.answer_view.toPlainText()
    assert not indicator.timer.isActive()
    assert label in indicator.accessibleDescription()
    clock[0] = 10
    window._answer_progress(" part")
    assert indicator.seconds == elapsed
    window._question_error(qid, "disconnected")
    assert "Interrupted" in indicator.accessibleDescription()
    assert window.question_items[qid]["answer"].strip() == "First part"
    window._recording_changed(False)
    window._audio_error("Local transcription failed")
    assert not indicator.timer.isActive()
    assert "Failed" in indicator.accessibleDescription()


def test_dropdown_wheel_and_mouse(window, qt_app):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QWheelEvent
    window._toggle_tools()
    field = window.microphone
    field.clear()
    field.addItems([f"Microphone {i}" for i in range(50)])
    QTest.mouseClick(field, Qt.MouseButton.LeftButton)
    qt_app.processEvents()
    popup = field.options
    assert popup is not None
    viewport = popup.viewport()
    point = viewport.rect().center()
    event = QWheelEvent(QPointF(point), QPointF(viewport.mapToGlobal(point)), QPoint(),
                        QPoint(0, -480), Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QCoreApplication.sendEvent(viewport, event)
    qt_app.processEvents()
    assert field.options is popup
    assert popup.verticalScrollBar().value() > 0
    item = popup.itemAt(point)
    assert item is not None
    index = popup.row(item)
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=point)
    assert field.currentIndex() == index and field.options is None


def test_empty_key_eye(window):
    field = window.settings_page.api
    field.set_saved(None)
    assert not field.eye.isEnabled()
    field.eye.setChecked(True)
    assert not field.eye.isChecked()
    assert field.placeholderText() == "Enter API key"
    field.setText("secret-example")
    assert field.eye.isEnabled()
    field.eye.setChecked(True)
    field.clear()
    assert not field.eye.isChecked() and not field.eye.isEnabled()


def test_refresh_does_not_close_open_model_dropdown(window, qt_app):
    window._open_settings(api_tab=True)
    page = window.settings_page
    page.provider.setCurrentIndex(page.provider.findData("GROQ"))
    page.catalogs["GROQ"] = ["a-model", "b-model"]
    page.update_models("GROQ")
    page.model.showPopup()
    popup = page.model.options
    assert popup is not None
    generation = window.catalog_versions.get("GROQ", 0) + 1
    window.catalog_versions["GROQ"] = generation
    window._catalog_ready(("GROQ", generation, ["new-model"], ""))
    assert page.model.options is popup
    item = popup.item(1)
    point = popup.visualItemRect(item).center()
    QTest.mouseClick(popup.viewport(), Qt.MouseButton.LeftButton, pos=point)
    qt_app.processEvents()
    assert page.model.currentText() == "a-model"
    assert page.model.findText("new-model") >= 0


def test_local_provider_ui(window):
    window._open_settings(api_tab=True)
    page = window.settings_page
    page.provider.setCurrentIndex(page.provider.findData("OLLAMA"))
    assert not page.api.isEnabled() and not page.paste.isEnabled()
    assert "Free" in page.provider.currentText()
    page.provider.setCurrentIndex(page.provider.findData("LMSTUDIO"))
    assert page.api.isEnabled() and "Optional" in page.api.placeholderText()


def test_minimize_fallback_and_restore(window, qt_app):
    window._minimize_window()
    qt_app.processEvents()
    assert window.isMinimized()
    window._restore_window()
    qt_app.processEvents()
    assert window.isVisible() and not window.isMinimized()
