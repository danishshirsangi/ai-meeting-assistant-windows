import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qt_app():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    yield app
    app.closeAllWindows()
    app.processEvents()


@pytest.fixture(autouse=True)
def credential_backend(monkeypatch):
    # Real current-user DPAPI runs on Windows. Other platforms test the
    # storage boundaries with a fresh test-only cipher.
    import sys
    from core import key_storage
    if sys.platform != "win32":
        from cryptography.fernet import Fernet, InvalidToken
        cipher = Fernet(Fernet.generate_key())
        def crypt(data, encrypt):
            try:
                return cipher.encrypt(data) if encrypt else cipher.decrypt(data)
            except InvalidToken:
                raise ValueError("Unreadable credential") from None
        monkeypatch.setattr(key_storage, "_crypt", crypt)
