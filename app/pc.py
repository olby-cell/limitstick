"""Нагрузка компьютера: процессор, память и видеокарта NVIDIA. -1 — датчика нет."""
import ctypes
import shutil
import subprocess
import threading
import time
from ctypes import wintypes

from config import DEMO, log

EVERY = 2          # сек между замерами
NEEDED_FOR = 20    # столько продолжаем мерить после последнего запроса
EMPTY = {"cpu": -1, "ram": -1, "ram_used": 0, "ram_total": 0, "gpu": -1, "gpu_temp": -1, "vram_used": 0, "vram_total": 0}


class _Memory(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("load", wintypes.DWORD), ("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong),
                *((n, ctypes.c_ulonglong) for n in ("page_total", "page_free", "virt_total", "virt_free", "ext"))]


def _times():
    idle, kernel, user = (wintypes.FILETIME() for _ in range(3))
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    v = [(t.dwHighDateTime << 32) + t.dwLowDateTime for t in (idle, kernel, user)]
    return v[0], v[1] + v[2]  # время ядра уже включает простой


def parse_gpu(line):
    """'7, 43.69, 846, 12288' -> загрузка, температура, занято и всего памяти (МБ)."""
    out = []
    for part in line.split(","):
        try:
            out.append(round(float(part)))
        except ValueError:
            out.append(-1)  # [N/A]
    return out if len(out) == 4 else None


class PcLoad:
    def __init__(self):
        self.data = dict(EMPTY)
        self.asked = 0.0
        self.wake = threading.Event()
        self.gpu_tool = shutil.which("nvidia-smi")
        self.last = _times()

    def get(self):
        """Последний замер. Пока никто не спрашивает, датчики не опрашиваются."""
        self.asked = time.monotonic()
        self.wake.set()
        return self.data

    def sample(self):
        if DEMO:
            t = time.time()
            wave = lambda lo, hi, sec: round(lo + (hi - lo) * abs((t / sec) % 2 - 1))
            return {"cpu": wave(12, 64, 9), "ram": 58, "ram_used": 18.6, "ram_total": 32.0, "gpu": wave(20, 91, 14),
                    "gpu_temp": wave(48, 71, 40), "vram_used": 7.4, "vram_total": 12.0}
        d = dict(EMPTY)
        idle, total = _times()
        if total > self.last[1]:
            d["cpu"] = max(0, min(100, round(100 * (1 - (idle - self.last[0]) / (total - self.last[1])))))
        self.last = (idle, total)
        m = _Memory(size=ctypes.sizeof(_Memory))
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            d.update(ram=m.load, ram_used=round((m.total - m.free) / 2**30, 1), ram_total=round(m.total / 2**30, 1))
        if self.gpu_tool:
            try:
                r = subprocess.run([self.gpu_tool, "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total",
                                    "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                                   creationflags=0x08000000)
                g = parse_gpu(r.stdout.splitlines()[0]) if r.returncode == 0 and r.stdout else None
                if g:
                    d.update(gpu=g[0], gpu_temp=g[1], vram_used=round(max(g[2], 0) / 1024, 1), vram_total=round(max(g[3], 0) / 1024, 1))
            except (OSError, subprocess.SubprocessError) as e:
                log.warning("Видеокарта не ответила: %s", type(e).__name__)
        return d

    def run(self):
        while True:
            if time.monotonic() - self.asked > NEEDED_FOR:
                self.wake.clear()
                self.wake.wait()
                self.last = _times()
                time.sleep(0.3)
            try:
                self.data = self.sample()
            except Exception:
                log.exception("Замер нагрузки")
            time.sleep(EVERY)
