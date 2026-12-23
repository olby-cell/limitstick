"""Обновление приложения по кнопке.

Сведения о версии подписаны (RSA-3072, SHA-256). Программа ставит только файл, у которого совпали подпись и контрольная
сумма, и только более новую версию. Сама ничего не ставит: скачивание начинается после нажатия кнопки.
"""
import ctypes
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request

import config
from config import DATA, log
from update_keys import KEYS

REPO = "olby-cell/limitstick"
API = os.environ.get("LIMITSTICK_UPDATE_URL") or f"https://api.github.com/repos/{REPO}/releases/latest"
EVERY = 24 * 3600
MAX_INFO, MAX_FILE = 100_000, 300_000_000
PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")   # SHA-256 в формате PKCS#1 v1.5


def number(version):
    """'3.10' -> (3, 10): сравниваем по частям, а не как текст."""
    if not re.fullmatch(r"\d{1,4}(\.\d{1,4}){1,2}", str(version)):
        raise ValueError("version")
    return tuple(map(int, version.split(".")))


def verify(data, signature, keys=KEYS):
    """Подпись подходит, если её сделали любым из ключей: основным или запасным."""
    for n in keys:
        size = (n.bit_length() + 7) // 8
        if len(signature) != size or int.from_bytes(signature, "big") >= n:
            continue
        got = pow(int.from_bytes(signature, "big"), 65537, n).to_bytes(size, "big")
        tail = PREFIX + hashlib.sha256(data).digest()
        want = b"\x00\x01" + b"\xff" * (size - len(tail) - 3) + b"\x00" + tail
        if hmac.compare_digest(got, want):
            return True
    return False


class Updates:
    def __init__(self, settings, current=config.VERSION, api=API):
        self.settings, self.current, self.api = settings, current, api
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.info = None          # проверенные сведения о новой версии
        self.checked = 0
        self.job = {"busy": False, "pct": 0, "error": None}
        self.can_install = getattr(sys, "frozen", False)
        self.blocked = lambda: False      # идёт прошивка стика: прерывать её нельзя

    def _get(self, url, limit, progress=None, out=None):
        if not url.startswith("https://") and "LIMITSTICK_UPDATE_URL" not in os.environ:
            raise ValueError("https")
        req = urllib.request.Request(url, headers={"User-Agent": "LimitStick", "Accept": "application/octet-stream, application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            size, body = 0, []
            while chunk := r.read(262144):
                size += len(chunk)
                if size > limit:
                    raise ValueError("size")
                out.write(chunk) if out else body.append(chunk)
                if progress:
                    progress(size)
            return b"".join(body)

    def check(self):
        """Ошибка сети — не событие: просто попробуем позже."""
        rel = json.loads(self._get(self.api, 1_000_000))
        files = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
        self.checked = int(time.time())
        if "update.json" not in files or "update.sig" not in files:
            return None
        raw = self._get(files["update.json"], MAX_INFO)
        if not verify(raw, self._get(files["update.sig"], MAX_INFO)):
            log.warning("Обновление не подписано нашим ключом, пропускаю")
            return None
        d = json.loads(raw)
        if d.get("app") != "LimitStick" or number(d["version"]) <= number(self.current):
            self.info = None
            return None
        if not re.fullmatch(r"[0-9a-f]{64}", d["sha256"]) or not 0 < int(d["size"]) <= MAX_FILE or d["file"] not in files:
            raise ValueError("update.json")
        self.info = {"version": d["version"], "sha256": d["sha256"], "size": int(d["size"]), "url": files[d["file"]],
                     "notes": {k: str(v)[:1500] for k, v in (d.get("notes") or {}).items() if k in ("ru", "en")}}
        log.info("Есть версия %s", d["version"])
        return self.info

    def run(self):
        while not config.DEMO:
            if self.settings["check_updates"]:
                try:
                    self.check()
                except Exception as e:
                    log.info("Обновления не проверены: %s", type(e).__name__)
            self.wake.wait(EVERY)
            self.wake.clear()

    def summary(self):
        i = self.info
        return {"version": i and i["version"], "notes": i and i["notes"], "job": self.job, "can_install": self.can_install,
                "url": f"https://github.com/{REPO}/releases/latest"}

    def start(self):
        with self.lock:
            if self.job["busy"] or not self.info or not self.can_install or self.blocked():
                return False
            self.job = {"busy": True, "pct": 0, "error": None}
        threading.Thread(target=self._install, daemon=True).start()
        return True

    def download(self):
        info, folder = self.info, DATA / "update"
        folder.mkdir(exist_ok=True)
        path = folder / f"LimitStick-Setup-{info['version']}.exe"
        for old in folder.glob("LimitStick-Setup-*"):
            old.unlink(missing_ok=True)
        part = path.with_suffix(".part")
        with open(part, "wb") as f:
            self._get(info["url"], info["size"], lambda n: self.job.update(pct=round(95 * n / info["size"])), f)
        digest = hashlib.sha256()
        with open(part, "rb") as f:
            while chunk := f.read(1 << 20):
                digest.update(chunk)
        if part.stat().st_size != info["size"] or not hmac.compare_digest(digest.hexdigest(), info["sha256"]):
            part.unlink()
            raise ValueError("checksum")
        os.replace(part, path)
        return path

    def _install(self):
        try:
            path = self.download()
            self.job.update(pct=100)
            log.info("Ставлю версию %s", self.info["version"])
            # дальше работает установщик: закроет приложение, заменит файлы и запустит новую версию
            ctypes.windll.kernel32.SetDllDirectoryW(None)      # установщику нужны свои библиотеки, а не наши
            subprocess.Popen([str(path), "--update"], close_fds=True, cwd=str(path.parent), env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
            time.sleep(90)
            self.job.update(busy=False, error="install")     # сюда доходим, только если установщик не справился
        except Exception as e:
            log.warning("Обновление не установлено: %s", e)
            self.job.update(busy=False, error="checksum" if str(e) == "checksum" else "download")
