"""Windows hotkeys work across panels, independently of audio hardware."""
import ctypes
from ctypes import wintypes
import sys

from core.user_settings import normalize_shortcut

ACTIONS = {0x4311: "visibility", 0x4312: "record"}


def key_codes(shortcut):
    *mods, key = normalize_shortcut(shortcut).split("+")
    flags = 0x4000  # MOD_NOREPEAT
    for mod in mods:
        flags |= {"Ctrl": 2, "Alt": 1, "Shift": 4}[mod]
    return flags, ord(key) if len(key) == 1 else 0x70 + int(key[1:]) - 1


class Hotkeys:
    def __init__(self, window):
        self.registered = {}
        self.api = None
        if sys.platform == "win32":
            self.hwnd = wintypes.HWND(int(window.winId()))
            self.api = ctypes.windll.user32

    def clear(self):
        for number in self.registered:
            self.api.UnregisterHotKey(self.hwnd, number)
        self.registered.clear()

    def bind(self, values):
        if not self.api:
            return []
        self.clear()
        failures = []
        for number, name in ACTIONS.items():
            if self.api.RegisterHotKey(self.hwnd, number, *key_codes(values[name])):
                self.registered[number] = name
            else:
                failures.append(values[name])
        return failures

    def available_alt(self):
        if not self.api:
            return []
        free = []
        for key in "QWERTYUIOPASDFGHJKLZXCVBNM1234567890":
            if self.api.RegisterHotKey(self.hwnd, 0x4313, *key_codes("Alt+" + key)):
                self.api.UnregisterHotKey(self.hwnd, 0x4313)
                free.append(key)
        return free

    def action(self, message):
        if self.api:
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312:
                return self.registered.get(msg.wParam)
