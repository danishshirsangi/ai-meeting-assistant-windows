import pytest
from core import user_settings as settings


def test_shortcut_normalization():
    assert settings.normalize_shortcut("alt+CTRL+r") == "Ctrl+Alt+R"
    assert settings.pynput_shortcut("Ctrl+F8") == "<ctrl>+<f8>"


@pytest.mark.parametrize("value", ["R", "Shift+A", "Ctrl+Ctrl+R", "Ctrl+R+H", "Ctrl+F99"])
def test_invalid_shortcuts(value):
    with pytest.raises(ValueError):
        settings.normalize_shortcut(value)


def test_duplicates():
    with pytest.raises(ValueError):
        settings.validate_shortcuts("Ctrl+Alt+R", "alt+ctrl+r")


def test_preferences_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    assert settings.load_shortcuts() == settings.DEFAULT_SHORTCUTS
    values = settings.validate_shortcuts("Ctrl+F8", "Alt+F9")
    settings.save_shortcuts(values)
    assert settings.load_shortcuts() == values
    (tmp_path / "shortcuts.json").write_text("invalid")
    assert settings.load_shortcuts() == settings.DEFAULT_SHORTCUTS


def test_key_replacement_preserves_other_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    path = tmp_path / ".env"
    path.write_text("GEMINI_MODEL=example-model\n")
    settings.save_api_key("example_value_123456")
    settings.save_api_key("replacement_value_123456")
    assert settings.saved_api_key() == "replacement_value_123456"
    assert "GEMINI_MODEL=example-model" in path.read_text()


def test_migrate_and_replace(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    path = tmp_path / ".env"
    path.write_text("GROQ_API_KEY='example.groq123'\nGEMINI_API_KEY=example.gemini123\nOTHER=ok\n")
    settings.migrate_keys(["GROQ", "GEMINI"])
    encrypted = path.read_text()
    assert "example." not in encrypted and "OTHER=ok" in encrypted
    assert settings.saved_api_key("GROQ_API_KEY") == "example.groq123"
    assert settings.saved_api_key() == "example.gemini123"
    settings.migrate_keys(["GROQ", "GEMINI"])
    assert encrypted == path.read_text()
    settings.save_api_key("new-key-example", "GROQ_API_KEY", "my-model")
    assert "new-key-example" not in path.read_text()
    assert settings.saved_api_key("ASSISTANT_PROVIDER") == "GROQ"
    assert settings.saved_api_key("GROQ_MODEL") == "my-model"
    assert settings.saved_api_key("GROQ_API_KEY") == "new-key-example"
    path.write_text(encrypted.replace("GROQ_API_KEY", "OPENAI_API_KEY"))
    assert settings.saved_api_key("OPENAI_API_KEY") is None


def test_failed_encryption_preserves_existing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    path = tmp_path / ".env"
    path.write_text("OTHER=ok\n")
    def fail(*args):
        raise OSError("unavailable")
    monkeypatch.setattr(settings, "protect", fail)
    with pytest.raises(OSError):
        settings.save_api_key("dummy-key")
    assert path.read_text() == "OTHER=ok\n"
    assert list(tmp_path.iterdir()) == [path]


def test_new_shortcuts_preserve_user_preferences(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    assert settings.load_shortcuts() == {"record":"Alt+S", "visibility":"Alt+Q"}
    settings.save_shortcuts({"record":"Ctrl+Alt+R", "visibility":"Alt+Q"})
    assert settings.load_shortcuts()["record"] == "Ctrl+Alt+R"
