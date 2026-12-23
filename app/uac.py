"""Окно Windows «Разрешить этому приложению вносить изменения?».

Ответить на него программа не может, это запрещает сама Windows. Замечаем только, что окно открыто: его показывает consent.exe.
"""
import ctypes
import time
from ctypes import wintypes

from config import DEMO, log

SETTLE = 2.5     # человек за компьютером обычно отвечает быстрее, тогда не шумим


class _Entry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t),
                ("module", wintypes.DWORD), ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("pri", wintypes.LONG),
                ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]


_k = ctypes.WinDLL("kernel32", use_last_error=True)
_k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_k.Process32FirstW.argtypes = _k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entry)]
_k.CloseHandle.argtypes = [wintypes.HANDLE]


def process_running(name):
    snap = _k.CreateToolhelp32Snapshot(2, 0)
    if snap in (None, wintypes.HANDLE(-1).value):
        return False
    try:
        e = _Entry(size=ctypes.sizeof(_Entry))
        more = _k.Process32FirstW(snap, ctypes.byref(e))
        while more:
            if e.name.lower() == name:
                return True
            more = _k.Process32NextW(snap, ctypes.byref(e))
        return False
    finally:
        _k.CloseHandle(snap)


class UacWatch:
    def __init__(self, check=lambda: process_running("consent.exe")):
        self.check = check
        self.since = 0.0
        self.id = 0
        self.open = False

    def step(self, now=None):
        now = now or time.monotonic()
        if not self.check():
            self.since, self.open = 0.0, False
            return
        self.since = self.since or now
        if not self.open and now - self.since >= SETTLE:
            self.open = True
            self.id += 1

    def summary(self):
        return {"on": self.open, "id": self.id}

    def run(self):
        while not DEMO:
            try:
                self.step()
            except Exception:
                log.exception("Окно Windows")
            time.sleep(1)

