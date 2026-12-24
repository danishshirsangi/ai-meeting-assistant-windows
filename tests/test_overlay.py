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
    monkeypatch.setattr(user_settings, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(ui, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(ui, "profile", lambda name: (None, "gemini-test"))
    monkeypatch.setattr(ui.MainWindow, "_setup_audio", lambda self: None)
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


@pytest.mark.parametrize("provider", [p for p in providers.PROVIDERS if p != "GEMINI"])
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
