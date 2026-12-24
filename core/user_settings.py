"""Local preferences for the desktop application."""
import json
import re
import sys
from pathlib import Path

from dotenv import dotenv_values, set_key

DEFAULT_SHORTCUTS = {"record": "Ctrl+Alt+R", "visibility": "Alt+Q"}
MODIFIERS = ("Ctrl", "Alt", "Shift")


def config_dir():
    if (getattr(sys, "frozen", False) or getattr(sys, "assistant_portable", False)):
        return Path(sys.executable).resolve().parent / "data"
    return Path(__file__).resolve().parents[1]


def normalize_shortcut(value):
    parts = [part.strip().lower() for part in value.split("+")]
    if len(parts) < 2 or len(set(parts)) != len(parts):
        raise ValueError("Use at least one modifier and one key, e.g. Ctrl+Alt+R.")
    mods = parts[:-1]
    key = parts[-1]
    if any(mod not in {"ctrl", "alt", "shift"} for mod in mods):
        raise ValueError("Use Ctrl, Alt or Shift as modifiers.")
    if not any(mod in {"ctrl", "alt"} for mod in mods):
        raise ValueError("Include Ctrl or Alt to avoid triggering while typing.")
    if not re.fullmatch(r"[a-z0-9]|f(?:[1-9]|1[0-2])", key):
        raise ValueError("Use a letter, digit or F1–F12 as the final key.")
    return "+".join([mod for mod in MODIFIERS if mod.lower() in mods] + [key.upper()])


def validate_shortcuts(record, visibility):
    result = {"record": normalize_shortcut(record), "visibility": normalize_shortcut(visibility)}
    if result["record"] == result["visibility"]:
        raise ValueError("Choose different shortcuts for each action.")
    return result


def pynput_shortcut(value):
    parts = normalize_shortcut(value).lower().split("+")
    return "+".join([f"<{part}>" for part in parts[:-1]] + [
        f"<{parts[-1]}>" if len(parts[-1]) > 1 else parts[-1]
    ])


def load_shortcuts():
    try:
        data = json.loads((config_dir() / "shortcuts.json").read_text(encoding="utf-8"))
        return validate_shortcuts(data["record"], data["visibility"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return DEFAULT_SHORTCUTS.copy()


def save_shortcuts(shortcuts):
    values = validate_shortcuts(shortcuts["record"], shortcuts["visibility"])
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "shortcuts.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(values, indent=2), encoding="utf-8")
    temporary.replace(path)


def saved_api_key(name="GEMINI_API_KEY"):
    return dotenv_values(config_dir() / ".env", interpolate=False).get(name) or None


def clean_key(value, name="GEMINI_API_KEY"):
    value = re.sub(r"[\u200b-\u200d\ufeff]", "", value).strip()
    value = re.sub(r"^(?:export\s+)?" + re.escape(name) + r"\s*=\s*", "", value, flags=re.I)
    value = re.sub(r"^Bearer\s+", "", value, flags=re.I).strip()
    if len(value) >= 2 and (value[0], value[-1]) in [('"', '"'), ("'", "'"), ("“", "”")]:
        value = value[1:-1].strip()
    if not value or not value.isascii() or not value.isprintable() or " " in value:
        raise ValueError("Paste one API key. Check for internal spaces or line breaks.")
    if re.match(r"^[A-Z_]+_API_KEY=", value, re.I):
        raise ValueError("Choose the matching provider before pasting this key.")
    return value


def save_api_key(key, name="GEMINI_API_KEY", model=None):
    key = clean_key(key, name)
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ".env"
    temporary = folder / ".env.tmp"
    try:
        temporary.write_bytes(path.read_bytes() if path.exists() else b"")
        pairs = {name: key}
        if model:
            pairs[name.removesuffix("_API_KEY") + "_MODEL"] = model
            pairs["ASSISTANT_PROVIDER"] = name.removesuffix("_API_KEY")
        for field, value in pairs.items():
            if not set_key(str(temporary), field, value)[0]:
                raise OSError("Could not save API settings.")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


DEFAULT_APPEARANCE = {"transparency": 50, "restore_on_hover": False}


def normalize_appearance(values):
    if not isinstance(values, dict):
        return DEFAULT_APPEARANCE.copy()
    amount = values.get("transparency", 50)
    hover = values.get("restore_on_hover", False)
    if type(amount) is not int:
        amount = 50
    return {"transparency": max(0, min(100, amount)),
            "restore_on_hover": hover if type(hover) is bool else False}


def load_appearance():
    try:
        return normalize_appearance(json.loads(
            (config_dir() / "appearance.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return DEFAULT_APPEARANCE.copy()


def save_appearance(values):
    values = normalize_appearance(values)
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "appearance.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(values, indent=2), encoding="utf-8")
    temporary.replace(path)
