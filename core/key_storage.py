"""Windows current-user DPAPI. Never use an unencrypted fallback."""
import base64
import ctypes as ct
from ctypes import wintypes
import sys

PREFIX = "dpapi:v1:"


class Blob(ct.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ct.POINTER(ct.c_ubyte))]


def _crypt(data, encrypt):
    if sys.platform != "win32":
        raise OSError("Windows credential protection is unavailable.")
    buffer = (ct.c_ubyte * len(data)).from_buffer_copy(data)
    source, target = Blob(len(data), buffer), Blob()
    api = ct.WinDLL("crypt32", use_last_error=True)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ct.c_void_p]
    kernel.LocalFree.restype = ct.c_void_p
    operation = api.CryptProtectData if encrypt else api.CryptUnprotectData
    operation.argtypes = [ct.POINTER(Blob), ct.c_void_p, ct.c_void_p, ct.c_void_p,
                          ct.c_void_p, wintypes.DWORD, ct.POINTER(Blob)]
    operation.restype = wintypes.BOOL
    try:
        # UI forbidden, current user scope. No machine-wide decryption.
        if not operation(ct.byref(source), None, None, None, None, 1, ct.byref(target)):
            raise OSError("Windows could not access this credential.")
        return ct.string_at(target.data, target.size)
    finally:
        ct.memset(buffer, 0, len(buffer))
        if target.data:
            ct.memset(target.data, 0, target.size)
            kernel.LocalFree(target.data)


def protect(name, value):
    # Bind ciphertext to its provider so swapping entries can't forward credentials.
    payload = (name + "\0" + value).encode()
    ciphertext = _crypt(payload, True)
    if _crypt(ciphertext, False) != payload:
        raise OSError("Could not verify encrypted credential.")
    return PREFIX + base64.b64encode(ciphertext).decode("ascii")


def recover(name, encoded):
    if not encoded.startswith(PREFIX):
        return None
    try:
        data = base64.b64decode(encoded[len(PREFIX):], validate=True)
        provider, value = _crypt(data, False).decode().split("\0", 1)
        return value if provider == name else None
    except (OSError, ValueError):
        return None
