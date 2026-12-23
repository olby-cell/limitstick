"""Собирает LimitStick-Setup.exe в корне проекта.

  py installer/build.py --fw-plus2 ПАПКА --fw-plus ПАПКА --esptool esptool.exe --boot-app0 boot_app0.bin

Папки прошивок — результат «arduino-cli compile --output-dir». Нужны pyinstaller и библиотеки из start.bat.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("LS_WORK") or ROOT / "build")


def icon(path):
    from PIL import Image, ImageDraw
    k = 16
    im = Image.new("RGBA", (32 * k, 32 * k))
    d = ImageDraw.Draw(im)
    for x, y, rx, ry, c in ((8.5, 7.5, 5, 5, "#C97A38"), (23.5, 7.5, 5, 5, "#C97A38"), (8.5, 7.8, 2.5, 2.5, "#F0A0A0"), (23.5, 7.8, 2.5, 2.5, "#F0A0A0"),
                            (16, 17, 13, 12, "#EBA45A"), (7.5, 21, 7, 6, "#FCE6C6"), (24.5, 21, 7, 6, "#FCE6C6"),
                            (11, 14.5, 2.1, 2.1, "#23150D"), (21, 14.5, 2.1, 2.1, "#23150D"), (16, 19, 2.1, 1.5, "#C9566B")):
        d.ellipse([(x - rx) * k, (y - ry) * k, (x + rx) * k, (y + ry) * k], fill=c)
    im.resize((256, 256), Image.LANCZOS).save(path, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])


def run(*args):
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "--workpath", str(WORK / "tmp"), *map(str, args)], check=True)


def main():
    p = argparse.ArgumentParser()
    for name in ("--fw-plus2", "--fw-plus", "--esptool", "--boot-app0"):
        p.add_argument(name, required=True, type=Path)
    a = p.parse_args()
    payload = WORK / "payload"
    shutil.rmtree(payload, ignore_errors=True)
    payload.mkdir(parents=True)
    os.environ["LS_ICON"] = str(WORK / "pip.ico")
    icon(WORK / "pip.ico")
    run("--distpath", payload / "x", ROOT / "installer/app.spec")
    (payload / "x/LimitStick").rename(payload / "app")
    (payload / "x").rmdir()
    for model, src in (("plus2", a.fw_plus2), ("plus", a.fw_plus)):
        dst = payload / "app/firmware" / model
        dst.mkdir(parents=True)
        for part, name in (("bootloader", "bootloader.bin"), ("partitions", "partitions.bin"), (None, "limitstick.bin")):
            shutil.copy2(src / ("limitstick.ino." + (part + "." if part else "") + "bin"), dst / name)
        shutil.copy2(a.boot_app0, dst / "boot_app0.bin")
    version = (a.fw_plus2 / "limitstick.ino.bin").read_bytes()
    found = re.search(r'FW = "([\d.]+)"', (ROOT / "firmware/limitstick/limitstick.ino").read_text("utf-8")).group(1)
    assert found.encode() in version, "прошивка собрана из другой версии кода"
    (payload / "app/firmware/info.json").write_text('{"version": "%s"}' % found, "ascii")
    shutil.copy2(a.esptool, payload / "app/esptool.exe")
    lic = payload / "app/licenses"
    lic.mkdir()
    shutil.copy2(a.esptool.with_name("LICENSE"), lic / "esptool-GPL-2.0.txt")
    (lic / "NOTICE.txt").write_text("Установщик запускает esptool (Espressif, GPL-2.0) как отдельную программу без изменений.\n"
                                    "Исходный код: https://github.com/espressif/esptool\n", "utf-8")
    run("--onefile", "--windowed", "--name", "LimitStick-Setup", "--icon", WORK / "pip.ico", "--distpath", ROOT, "--specpath", WORK,
        "--paths", ROOT / "app", "--add-data", f"{payload};payload", "--add-data", f"{ROOT / 'installer/setup.html'};.", ROOT / "installer/setup.py")
    out = ROOT / "LimitStick-Setup.exe"
    code = {f: re.search(r'VERSION = "([\d.]+)"', (ROOT / f).read_text("utf-8")).group(1) for f in ("app/config.py", "installer/setup.py")}
    assert set(code.values()) == {found}, f"версии различаются: {code}, прошивка {found}"
    (WORK / "built.json").write_text(json.dumps({"version": found, "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}), "ascii")
    print(out, round(out.stat().st_size / 2**20, 1), "МБ")


if __name__ == "__main__":
    main()
