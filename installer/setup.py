"""LimitStick-Setup.exe: ставит приложение, прошивает стик, передаёт ему Wi-Fi по кабелю и подключает Claude.

Окно — страница, которую показывает Edge без адресной строки. Сервер слушает только этот компьютер,
каждый запрос подтверждается случайным ключом, вшитым в страницу.
"""
import ctypes
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
import winreg
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import serial
from serial.tools import list_ports

VERSION = "3.7"
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
PAYLOAD = HERE / "payload"
TARGET = Path(os.environ.get("LIMITSTICK_TARGET") or Path(os.environ["LOCALAPPDATA"]) / "Programs" / "LimitStick")
APP = "http://127.0.0.1:8770"
USB = {(0x1A86, 0x55D4): "plus2", (0x0403, 0x6001): "plus"}
CHIPS = {"ESP32-PICO-V3-02": "plus2", "ESP32-PICO-D4": "plus"}
REG = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\LimitStick"
NO_WINDOW = 0x08000000
TOKEN = secrets.token_urlsafe(24)
log = logging.getLogger("setup")


class Fail(Exception):
    """Понятная человеку ошибка: код, по которому страница покажет текст."""


# ---------- приложение ----------
def app(path, body=None, timeout=5):
    r = urllib.request.Request(APP + path, None if body is None else json.dumps(body).encode(), {"X-LimitStick": "1"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as x:
            data = x.read()
            return json.loads(data) if data else {}
    except urllib.error.HTTPError as e:
        try:
            code = json.loads(e.read())["error"]
        except (ValueError, KeyError):
            code = "app"
        raise Fail(code)
    except (OSError, ValueError):
        raise Fail("app_off")


def app_running():
    try:
        return app("/api/state", timeout=2)
    except Fail:
        return None


def install_app(job, _):
    job(5, "close")
    if app_running():
        try:
            app("/api/quit", {})
        except Fail:       # версии до 3.4 так закрываться не умеют
            pass
        for _i in range(20):
            if not app_running():
                break
            time.sleep(0.5)
        else:
            raise Fail("app_busy")
    job(20, "copy")
    new, old = TARGET.with_name("LimitStick.new"), TARGET.with_name("LimitStick.old")
    for p in (new, old):
        shutil.rmtree(p, ignore_errors=True)
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copytree(PAYLOAD / "app", new)
        job(60, "copy")
        if TARGET.exists():
            TARGET.rename(old)
        new.rename(TARGET)
    except OSError as e:
        log.exception("Копирование")
        if old.exists() and not TARGET.exists():
            old.rename(TARGET)
        raise Fail("copy") from e
    shutil.rmtree(old, ignore_errors=True)
    job(75, "links")
    if "LIMITSTICK_TARGET" not in os.environ:
        register()
    job(85, "start")
    if getattr(sys, "frozen", False):          # приложение не должно искать библиотеки во временной папке установщика
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    subprocess.Popen([str(TARGET / "LimitStick.exe"), "--quiet"], cwd=str(TARGET), close_fds=True,
                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    for _i in range(60):
        state = app_running()
        if state:
            return {"has_key": state["has_key"], "version": state["version"], "autostart": state["autostart"]}
        time.sleep(0.5)
    raise Fail("app_off")


def register():
    """Ярлыки и строка в «Установленных приложениях». Автозапуска нет."""
    exe = TARGET / "LimitStick.exe"
    script = ("$s=New-Object -ComObject WScript.Shell; foreach($d in 'Desktop','Programs'){"
              "$p=Join-Path ([Environment]::GetFolderPath($d)) 'LimitStick.lnk'; $l=$s.CreateShortcut($p);"
              "$l.TargetPath=$env:LS_EXE; $l.WorkingDirectory=$env:LS_DIR; $l.Save(); [Console]::WriteLine($p)}")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script],
                       env={**os.environ, "LS_EXE": str(exe), "LS_DIR": str(TARGET)}, capture_output=True, creationflags=NO_WINDOW)
    links = r.stdout.decode("utf-8-sig", "replace").splitlines() + ["", ""]
    size = sum(f.stat().st_size for f in TARGET.rglob("*") if f.is_file()) // 1024
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG) as k:
        for name, value in {"DisplayName": "LimitStick", "DisplayVersion": VERSION, "Publisher": "LimitStick", "DisplayIcon": str(exe),
                            "InstallLocation": str(TARGET), "UninstallString": f'"{exe}" --uninstall',
                            "DesktopLink": links[0], "MenuLink": links[1]}.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        for name, value in {"NoModify": 1, "NoRepair": 1, "EstimatedSize": size}.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)


# ---------- стик ----------
def find_stick():
    return next((p.device for p in list_ports.comports() if (p.vid, p.pid) in USB), None)


def esptool(port, args, on_percent=None):
    """Запускает esptool и возвращает его вывод."""
    cmd = [str(PAYLOAD / "esptool.exe"), "--chip", "esp32", "--port", port, "--baud", "460800", *args]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
                         env={**os.environ, "PYTHONUNBUFFERED": "1", "NO_COLOR": "1"})
    out, tail = [], b""
    while chunk := p.stdout.read1(400):
        out.append(chunk)
        tail = (tail + chunk)[-300:]
        found = re.findall(rb"0x([0-9a-f]+)[^\r\n%]*?(\d{1,3}(?:\.\d+)?)\s?%", tail)
        if found and on_percent:
            on_percent(int(found[-1][0], 16), float(found[-1][1]))
    text = b"".join(out).decode("utf-8", "replace")
    if p.wait():
        log.error("esptool %s:\n%s", args[0], text[-3000:])
        raise Fail("usb_busy" if "PermissionError" in text or "Access is denied" in text else "flash")
    return text


def flash(job, _):
    port = find_stick()
    if not port:
        raise Fail("no_usb")
    job(3, "chip")
    text = esptool(port, ["flash-id"])
    model = next((m for chip, m in CHIPS.items() if chip in text), None)
    log.info("Стик %s: %s", port, model)
    if not model:
        raise Fail("model")
    fw = PAYLOAD / "firmware" / model
    parts = [("0x1000", "bootloader.bin"), ("0x8000", "partitions.bin"), ("0xe000", "boot_app0.bin"), ("0x10000", "limitstick.bin")]
    args = ["write-flash", "-z", "--flash-mode", "keep", "--flash-freq", "keep", "--flash-size", "keep"]
    for addr, name in parts:
        args += [addr, str(fw / name)]
    job(8, "write", model=model)
    total = (fw / "limitstick.bin").stat().st_size
    def progress(addr, _pct):
        if addr >= 0x10000:                    # почти всё время занимает сама программа
            job(8 + 80 * min(1, (addr - 0x10000) / total), "write")
    for attempt in (1, 2):                     # кабель мог шевельнуться: одна повторная попытка
        try:
            esptool(find_stick() or port, args, progress)
            break
        except Fail:
            if attempt == 2:
                raise
            time.sleep(2)
    job(92, "boot")
    return {"model": model, "fw": hello()}


class Link:
    """Разговор со стиком по кабелю."""
    def __enter__(self):
        port = find_stick()
        if not port:
            raise Fail("no_usb")
        self.s = serial.Serial(None, 921600, timeout=0.5, write_timeout=2)
        self.s.port, self.s.dtr, self.s.rts = port, False, False
        try:
            self.s.open()
        except (OSError, serial.SerialException) as e:
            raise Fail("usb_busy") from e
        return self

    def __exit__(self, *_):
        self.s.close()

    def ask(self, data, prefix, seconds):
        try:
            self.s.reset_input_buffer()
            self.s.write(data)
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                line = self.s.readline().strip()
                if line.startswith(prefix):
                    return line[len(prefix):].decode("utf-8", "replace").strip()
        except (OSError, serial.SerialException) as e:
            raise Fail("no_usb") from e
        return None


def hello(seconds=25):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            with Link() as l:
                answer = l.ask(b"?", b"LIMITSTICK ", 1.5)
                if answer:
                    return answer
        except Fail:
            pass
        time.sleep(0.5)
    raise Fail("no_reply" if find_stick() else "no_usb")


def networks(job, _):
    job(20, "scan")
    hello(12)
    with Link() as l:
        answer = l.ask(b"N", b"NETS ", 20)
    try:
        found = json.loads(answer or "null")
    except ValueError:
        found = None
    if found is None:
        raise Fail("no_reply")
    return {"nets": sorted(found, key=lambda n: -n.get("r", -100))}


def wifi(job, body):
    name, password = str(body.get("s", "")), str(body.get("p", ""))
    if not 1 <= len(name.encode()) <= 32 or len(password.encode()) > 63 or 0 < len(password) < 8:
        raise Fail("wifi_bad")
    job(20, "join")
    hello(12)
    with Link() as l:
        answer = l.ask(b"C" + json.dumps({"s": name, "p": password}, ensure_ascii=False).encode() + b"\n", b"WIFI ", 28)
    if not answer:
        raise Fail("no_reply")
    if not answer.startswith("OK"):
        raise Fail("wifi")
    job(60, "meet")
    for _i in range(50):                       # стик должен сам найти приложение по сети
        state = app_running()
        if state and state["stick"].get("online"):
            return {"online": True}
        time.sleep(0.7)
    return {"online": False}


# ---------- Claude ----------
def key(job, body):
    job(30, "key")
    app("/api/key", {"key": str(body.get("key", ""))}, timeout=60)
    app("/api/settings", {"source": "auto"})    # раньше могли выбрать «без ключа»
    return {}


def nokey(job, _):
    job(50, "nokey")
    app("/api/statusline/connect", {})
    app("/api/settings", {"source": "claude_code"})
    return {}


def signals(job, body):
    job(30, "signals")
    app("/api/hooks/connect", {}, timeout=15)
    if body.get("pair"):
        job(60, "pair")
        hello(12)
        app("/api/stick/pair", {}, timeout=20)
    return {}


def claude_ai(_job, _):
    webbrowser.open("https://claude.ai/settings/usage")
    return {}


def finish(_job, body):
    app("/api/autostart", {"on": body.get("autostart") is True})
    open_window("http://localhost:8770/", "1180,880")
    threading.Timer(1.5, lambda: os._exit(0)).start()
    return {}


ACTIONS = {f.__name__: f for f in (install_app, flash, networks, wifi, key, nokey, signals, claude_ai, finish)}


# ---------- окно ----------
class Setup:
    def __init__(self):
        self.lock = threading.Lock()
        self.job = {"id": 0, "name": "", "pct": 0, "stage": "", "busy": False, "error": None, "result": None}
        self.seen = time.time()

    def start(self, name, body):
        with self.lock:
            if self.job["busy"]:
                return False
            self.job = {"id": self.job["id"] + 1, "name": name, "pct": 0, "stage": "", "busy": True, "error": None, "result": None}
        threading.Thread(target=self._run, args=(name, body), daemon=True).start()
        return True

    def _run(self, name, body):
        def report(pct, stage, **extra):
            self.job.update(pct=round(pct), stage=stage, **extra)
        try:
            result = ACTIONS[name](report, body)
            self.job.update(pct=100, result=result, busy=False)
        except Fail as e:
            log.warning("%s: %s", name, e)
            self.job.update(error=str(e), busy=False)
        except Exception:
            log.exception(name)
            self.job.update(error="other", busy=False)


class Handler(BaseHTTPRequestHandler):
    wizard = None

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in {"Content-Type": ctype + "; charset=utf-8", "Content-Length": str(len(body)), "Cache-Control": "no-store",
                     "X-Frame-Options": "DENY", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                     "script-src 'unsafe-inline'; connect-src 'self'; img-src data:"}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _ok(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self._ok():
            return self._send(403, {})
        if self.path == f"/?{TOKEN}":
            return self._send(200, (HERE / "setup.html").read_text("utf-8").replace("%TOKEN%", TOKEN).encode(), "text/html")
        if self.path == "/state" and self.headers.get("X-Setup") == TOKEN:
            self.wizard.seen = time.time()
            busy = self.wizard.job["busy"]      # во время работы порт не трогаем
            return self._send(200, {"job": self.wizard.job, "stick": None if busy else bool(find_stick()), "version": VERSION})
        self._send(404, {})

    def do_POST(self):
        if not self._ok() or self.headers.get("X-Setup") != TOKEN:
            return self._send(403, {})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10000)) or b"{}")
        except ValueError:
            return self._send(400, {})
        name = self.path.strip("/")
        if name not in ACTIONS or not isinstance(body, dict):
            return self._send(404, {})
        self._send(200 if self.wizard.start(name, body) else 409, {})


def open_window(url, size="820,760"):
    for root in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        edge = Path(root or "C:/") / "Microsoft/Edge/Application/msedge.exe"
        if edge.exists():
            subprocess.Popen([str(edge), f"--app={url}", f"--window-size={size}", "--no-first-run"], close_fds=True)
            return
    webbrowser.open(url)


def main():
    logging.basicConfig(level=logging.INFO, filename=Path(os.environ["TEMP"]) / "LimitStick-Setup.log", encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    Handler.wizard = wizard = Setup()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/?{TOKEN}"
    if "--no-window" in sys.argv:
        Path(os.environ["LIMITSTICK_URL_FILE"]).write_text(url, "ascii")   # для проверки без окна
    else:
        open_window(url)
    while wizard.job["busy"] or time.time() - wizard.seen < 120:   # окно закрыли — выходим
        time.sleep(1)


if __name__ == "__main__":
    main()
