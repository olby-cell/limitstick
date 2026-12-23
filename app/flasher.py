"""Прошивка стика по USB и разговор с ним. Используют установщик и кнопка «Обновить стик» в панели."""
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import serial
from serial.tools import list_ports

USB = {(0x1A86, 0x55D4): "plus2", (0x0403, 0x6001): "plus"}
CHIPS = {"ESP32-PICO-V3-02": "plus2", "ESP32-PICO-D4": "plus"}
NO_WINDOW = 0x08000000


class Fail(Exception):
    """Понятная человеку ошибка: код, по которому страница покажет текст."""


def find_stick():
    return next((p.device for p in list_ports.comports() if (p.vid, p.pid) in USB), None)


def esptool(tools, port, args, on_percent=None, log=None):
    """Запускает esptool и возвращает его вывод."""
    cmd = [str(Path(tools) / "esptool.exe"), "--chip", "esp32", "--port", port, "--baud", "460800", *args]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
                         env={**os.environ, "PYTHONUNBUFFERED": "1", "NO_COLOR": "1", "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    out, tail = [], b""
    while chunk := p.stdout.read1(400):
        out.append(chunk)
        tail = (tail + chunk)[-300:]
        found = re.findall(rb"0x([0-9a-f]+)[^\r\n%]*?(\d{1,3}(?:\.\d+)?)\s?%", tail)
        if found and on_percent:
            on_percent(int(found[-1][0], 16), float(found[-1][1]))
    text = b"".join(out).decode("utf-8", "replace")
    if p.wait():
        if log:
            log.error("esptool %s:\n%s", args[0], text[-3000:])
        raise Fail("usb_busy" if "PermissionError" in text or "Access is denied" in text else "flash")
    return text


def flash(tools, job, log):
    """tools — папка с esptool.exe и firmware/<модель>. Настройки, Wi-Fi и ключ в стике сохраняются."""
    port = find_stick()
    if not port:
        raise Fail("no_usb")
    job(3, "chip")
    text = esptool(tools, port, ["flash-id"], log=log)
    model = next((m for chip, m in CHIPS.items() if chip in text), None)
    log.info("Стик %s: %s", port, model)
    if not model:
        raise Fail("model")
    fw = Path(tools) / "firmware" / model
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
            esptool(tools, find_stick() or port, args, progress, log)
            break
        except Fail:
            if attempt == 2:
                raise
            time.sleep(2)
    job(92, "boot")
    return {"model": model, "fw": hello(), "known": wifi_known()}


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


def wifi_known():
    """Стик уже знает сеть: после обновления заново настраивать его не нужно."""
    try:
        with Link() as l:
            return l.ask(b"I", b"INFO ", 3) == "wifi"
    except Fail:
        return False


class StickUpdate:
    """Кнопка «Обновить стик»: прошивка лежит рядом с установленным приложением."""
    def __init__(self, log):
        self.log = log
        self.lock = threading.Lock()
        self.blocked = lambda: False      # идёт обновление программы
        self.tools = Path(sys.executable).parent if getattr(sys, "frozen", False) else None
        self.job = {"busy": False, "pct": 0, "stage": "", "error": None, "done": False}

    def version(self):
        try:
            return json.loads((self.tools / "firmware/info.json").read_text("utf-8"))["version"] if self.tools else None
        except (OSError, ValueError, KeyError):
            return None

    def start(self):
        with self.lock:
            if self.job["busy"] or not self.version() or self.blocked():
                return False
            self.job = {"busy": True, "pct": 0, "stage": "chip", "error": None, "done": False}
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self):
        try:
            flash(self.tools, lambda pct, stage, **_: self.job.update(pct=round(pct), stage=stage), self.log)
            self.job.update(busy=False, pct=100, done=True)
        except Fail as e:
            self.job.update(busy=False, error=str(e))
        except Exception:
            self.log.exception("Обновление стика")
            self.job.update(busy=False, error="flash")
