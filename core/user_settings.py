"""Local preferences for the desktop application."""
import json
import re
import sys
from pathlib import Path

from io import StringIO
from tempfile import NamedTemporaryFile
from dotenv import dotenv_values
from dotenv.parser import parse_stream
from core.key_storage import protect, recover, PREFIX

DEFAULT_SHORTCUTS = {"record": "Alt+S", "visibility": "Alt+Q"}
MODIFIERS = ("Ctrl", "Alt", "Shift")


def config_dir():
    if (getattr(sys, "frozen", False) or getattr(sys, "assistant_portable", False)):
        return Path(sys.executable).resolve().parent / "data"
    return Path(__file__).resolve().parents[1]


def normalize_shortcut(value):
    parts = [part.strip().lower() for part in value.split("+")]
    if len(parts) < 2 or len(set(parts)) != len(parts):
        raise ValueError("Use at least one modifier and one key, e.g. Alt+S.")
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
    try:
        value = dotenv_values(config_dir() / ".env", interpolate=False, encoding="utf-8-sig").get(name)
    except (OSError, UnicodeError):
        return None
    if value and name.endswith("_API_KEY"):
        return recover(name, value)
    return value or None


def migrate_keys(providers):
    """Encrypt legacy entries in a single atomic rewrite, preserving unrelated settings."""
    path = config_dir() / ".env"
    if not path.exists():
        return
    fields = {code + "_API_KEY" for code in providers}
    _update_config({}, fields)


def _update_config(pairs, migrate=()):
    folder = config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ".env"
    source = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    rows = []
    updated = False
    for binding in parse_stream(StringIO(source)):
        name, value = binding.key, binding.value
        if name in pairs:
            continue
        if name in migrate and value and not value.startswith(PREFIX):
            rows.append(f"{name}={protect(name, value)}\n")
            updated = True
        else:
            rows.append(binding.original.string)
    if not pairs and not updated:
        return
    output = "".join(rows)
    if output and not output.endswith("\n"):
        output += "\n"
    output += "".join(f"{k}={v}\n" for k, v in pairs.items())
    with NamedTemporaryFile(dir=folder, delete=False) as temp:
        temporary = Path(temp.name)
    try:
        temporary.write_text(output, encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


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
    if not re.fullmatch(r"[A-Z0-9_]+_API_KEY", name):
        raise ValueError("Invalid provider.")
    pairs = {name: protect(name, key)}
    if model:
        if not re.fullmatch(r"[\w.:/-]{1,160}", model):
            raise ValueError("Invalid model ID.")
        pairs[name.removesuffix("_API_KEY") + "_MODEL"] = model
        pairs["ASSISTANT_PROVIDER"] = name.removesuffix("_API_KEY")
    _update_config(pairs)


def save_local_provider(provider, model, key=None):
    if provider not in {"OLLAMA", "LMSTUDIO"} or not re.fullmatch(r"[\w.:/-]{1,160}", model):
        raise ValueError("Invalid local provider or model ID.")
    name = provider + "_API_KEY"
    pairs = {"ASSISTANT_PROVIDER": provider, provider + "_MODEL": model}
    pairs[name] = protect(name, clean_key(key, name)) if key and provider == "LMSTUDIO" else ""
    _update_config(pairs)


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
