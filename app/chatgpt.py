"""Лимиты ChatGPT. Их отдаёт Codex — официальная программа OpenAI, лимит у неё и у ChatGPT общий.

Документация: https://learn.chatgpt.com/docs/app-server.md
Запускаем «codex app-server», спрашиваем лимиты и закрываем. Вход в аккаунт хранит сам Codex, его ключей мы не читаем.
"""
import glob
import json
import os
import shutil
import subprocess
import threading
import time
import winreg
from pathlib import Path

import config
from config import DATA, log
from source import FetchError, to_epoch

TIMEOUT = 25
NO_WINDOW = 0x08000000
NAMES = ("codex.exe", "codex-x86_64-pc-windows-msvc.exe", "codex-aarch64-pc-windows-msvc.exe", "codex.cmd")   # второе имя даёт winget
_login = None


def _user_path():
    """PATH из реестра: программу могли поставить уже после запуска LimitStick."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return os.path.expandvars(winreg.QueryValueEx(k, "Path")[0])
    except OSError:
        return ""


def find_codex():
    own = os.environ.get("LIMITSTICK_CODEX")
    if own:
        return own if os.path.isfile(own) else None
    path = os.environ.get("PATH", "") + os.pathsep + _user_path()
    for name in NAMES:
        if hit := shutil.which(name, path=path):
            return hit
    local, roaming = os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", "")
    for mask in (local + r"\Microsoft\WinGet\Packages\OpenAI.Codex_*\codex*windows-msvc.exe", local + r"\Programs\OpenAI\Codex\bin\codex.exe",
                 roaming + r"\npm\codex.cmd"):
        if hits := glob.glob(mask):
            return hits[0]
    return None


def ask(exe):
    """Один вопрос к app-server: строки JSON в обе стороны, без поля jsonrpc."""
    try:
        p = subprocess.Popen([exe, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             cwd=DATA, creationflags=NO_WINDOW)
    except OSError as e:
        raise FetchError("codex_fail", f"Codex не запустился: {type(e).__name__}")
    guard = threading.Timer(TIMEOUT, p.kill)
    guard.start()

    def send(**msg):
        p.stdin.write(json.dumps(msg).encode() + b"\n")
        p.stdin.flush()

    def answer(rid):
        for line in p.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("id") == rid and "method" not in d:
                return d
        raise FetchError("codex_fail", "Codex не ответил")

    try:
        send(id=0, method="initialize", params={"clientInfo": {"name": "limitstick", "title": "LimitStick", "version": config.VERSION}})
        answer(0)
        send(method="initialized", params={})
        send(id=1, method="account/rateLimits/read")
        return answer(1)
    except OSError:
        raise FetchError("codex_fail", "Codex закрылся раньше времени")
    finally:
        guard.cancel()
        try:
            p.stdin.close()          # по концу ввода app-server закрывается сам
        except OSError:
            pass
        try:
            p.wait(3)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        p.stdout.close()


def parse(answer, now):
    """Ответ Codex в общем виде. Окно, единственное на этом плане (Pro: только неделя), становится главным."""
    if err := answer.get("error"):
        text = str(err.get("message", "") if isinstance(err, dict) else err)
        if "authentication required" in text.lower():
            raise FetchError("codex_login", "в Codex не выполнен вход в ChatGPT")
        raise FetchError("codex_fail", "Codex не получил лимиты")      # сам текст может содержать данные аккаунта
    res = answer.get("result") if isinstance(answer.get("result"), dict) else {}
    snap = (res.get("rateLimitsByLimitId") or {}).get("codex") or res.get("rateLimits") or {}
    wins = []
    for key, mins in (("primary", 300), ("secondary", 10080)):
        w = snap.get(key)
        if isinstance(w, dict):
            used, reset = max(0.0, min(100.0, float(w.get("usedPercent") or 0))), to_epoch(w.get("resetsAt"))
            wins.append((int(w.get("windowDurationMins") or mins) * 60, *((0.0, 0) if reset and reset <= now else (used, reset))))
    if not wins:
        raise FetchError("no_limits", "у этого плана ChatGPT нет лимитов")
    wins.sort()
    a, b = wins[0], wins[-1]
    return {"session_used": a[1], "session_reset": a[2], "week_used": b[1], "week_reset": b[2], "win": a[0], "ts": int(now)}


class CodexSource:
    name = "codex"

    def fetch(self):
        exe = find_codex()
        if not exe:
            raise FetchError("no_codex", "Codex не установлен")
        return parse(ask(exe), time.time())


def login():
    """Открывает вход в ChatGPT в браузере: человек входит сам, пароль к нам не попадает. Возвращает код ошибки или None."""
    global _login
    exe = find_codex()
    if not exe:
        return "no_codex"
    if _login and _login.poll() is None:
        _login.kill()                # прошлая попытка держит порт входа
        _login.wait()
    try:
        _login = subprocess.Popen([exe, "login"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except OSError as e:
        log.warning("Вход в ChatGPT не открыт: %s", type(e).__name__)
        return "codex_fail"
    late = threading.Timer(600, _login.kill)      # вход бросили на полпути: не оставляем программу висеть
    late.daemon = True
    late.start()
    return None
