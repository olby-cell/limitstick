"""Обновление приложения по кнопке.

Программа читает последний выпуск на GitHub и берёт установщик оттуда: только по HTTPS, только из этого репозитория и
только более новую версию. Скачанный файл сверяется с контрольной суммой, которую показывает GitHub.
Сама ничего не ставит: скачивание начинается после нажатия кнопки.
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

REPO = "olby-cell/limitstick"
API = os.environ.get("LIMITSTICK_UPDATE_URL") or f"https://api.github.com/repos/{REPO}/releases/latest"
EVERY = 24 * 3600
FILE, MAX_FILE = "LimitStick-Setup.exe", 300_000_000
FILES_AT = os.environ.get("LIMITSTICK_UPDATE_FILES") or f"https://github.com/{REPO}/releases/download/"   # другое — для проверки


def number(version):
    """'3.10' -> (3, 10): сравниваем по частям, а не как текст."""
    if not re.fullmatch(r"\d{1,4}(\.\d{1,4}){1,2}", str(version)):
        raise ValueError("version")
    return tuple(map(int, version.split(".")))


def notes(body):
    """Пункты списка из описания выпуска: сначала английские, после черты --- русские."""
    parts = [[x[2:].strip()[:300] for x in part.splitlines() if x.startswith("- ")][:12] for part in str(body or "").split("\n---")]
    en, ru = parts[0], parts[1] if len(parts) > 1 and parts[1] else parts[0]
    return {"en": "\n".join(en), "ru": "\n".join(ru)}


class Updates:
    def __init__(self, settings, current=config.VERSION, api=API):
        self.settings, self.current, self.api = settings, current, api
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.info = None          # сведения о новой версии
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
        self.checked = int(time.time())
        version = str(rel.get("tag_name", "")).removeprefix("v")
        if number(version) <= number(self.current):
            self.info = None
            return None
        file = next((a for a in rel.get("assets", []) if a.get("name") == FILE), None)
        if not file:              # выпуск есть, а установщик ещё не приложен
            return None
        digest = re.fullmatch(r"sha256:([0-9a-f]{64})", str(file.get("digest")))
        url, size = str(file["browser_download_url"]), int(file["size"])
        if not digest or not url.startswith(FILES_AT) or not 0 < size <= MAX_FILE:
            raise ValueError("release")
        self.info = {"version": version, "sha256": digest.group(1), "size": size, "url": url, "notes": notes(rel.get("body"))}
        log.info("Есть версия %s", version)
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
