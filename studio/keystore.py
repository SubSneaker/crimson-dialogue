"""Service keys for translation, kept on this PC only.

The keys sit in %APPDATA%\\CDBanter Studio\\keys.dat, encrypted with Windows' own per-user protection
(DPAPI: only this Windows user on this PC can read them back). Never in the studio's data folder (that
folder may be shared), never in a log or an error message. The page only ever learns whether a key is
saved and its last 4 characters (status()).
"""
import base64
import ctypes
import json
import os
import sys
import threading

ENTROPY = b"CDBanter Studio translation keys v1"


class KeyStoreError(Exception):
    pass


def default_folder():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    return os.path.join(base, "CDBanter Studio")


if sys.platform == "win32":
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _crypt32.CryptProtectData.argtypes = [ctypes.POINTER(_Blob), wintypes.LPCWSTR, ctypes.POINTER(_Blob),
                                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
                                            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p
    _UI_FORBIDDEN = 0x1

    def _blob(b):
        buf = ctypes.create_string_buffer(b, len(b))
        return _Blob(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def _call(fn, data):
        src, _k1 = _blob(data)
        ent, _k2 = _blob(ENTROPY)
        out = _Blob()
        if not fn(ctypes.byref(src), None, ctypes.byref(ent), None, None, _UI_FORBIDDEN, ctypes.byref(out)):
            raise KeyStoreError("Windows could not protect or read the saved keys.")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)

    def protect(data):
        return _call(_crypt32.CryptProtectData, data)

    def unprotect(data):
        return _call(_crypt32.CryptUnprotectData, data)
else:  # pragma: no cover - the studio runs on Windows
    def protect(data):
        raise KeyStoreError("Saving keys needs Windows.")

    def unprotect(data):
        raise KeyStoreError("Saving keys needs Windows.")


class KeyStore:
    def __init__(self, folder=None):
        self.folder = folder or default_folder()
        self.path = os.path.join(self.folder, "keys.dat")
        self._lock = threading.Lock()

    def _load(self):
        try:
            with open(self.path, "rb") as f:
                raw = f.read()
        except OSError:
            return {}
        try:
            d = json.loads(unprotect(base64.b64decode(raw)).decode("utf-8"))
            return d if isinstance(d, dict) else {}
        except Exception:
            # unreadable (other Windows user, damaged file): behave as "no key saved"; never show content
            return {}

    def _store(self, d):
        os.makedirs(self.folder, exist_ok=True)
        blob = base64.b64encode(protect(json.dumps(d).encode("utf-8")))
        tmp = self.path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(blob)
        os.replace(tmp, self.path)

    def save(self, service, key):
        key = (key or "").strip()
        if not key:
            raise KeyStoreError("The key is empty.")
        if len(key) > 500 or any(c.isspace() for c in key):
            raise KeyStoreError("That does not look like a service key: it should be one line without spaces.")
        with self._lock:
            d = self._load()
            d[str(service)] = key
            self._store(d)
        return self.status(service)

    def get(self, service):
        """The key itself. For the translation call only; never send it to the page."""
        with self._lock:
            return self._load().get(str(service)) or ""

    def delete(self, service):
        with self._lock:
            d = self._load()
            if d.pop(str(service), None) is not None:
                if d:
                    self._store(d)
                else:
                    try:
                        os.remove(self.path)
                    except OSError:
                        pass
        return self.status(service)

    def status(self, service):
        k = self.get(service)
        return {"service": str(service), "saved": bool(k), "last4": k[-4:] if len(k) >= 8 else ""}
