"""Локальная часть выпуска: проверка версий, тесты, прошивки для обеих моделей и LimitStick-Setup.exe.

  py installer/make.py --dry-run                              показать шаги, ничего не запуская
  py installer/make.py                                        выполнить всё
  py installer/make.py --fw-plus2 ПАПКА --fw-plus ПАПКА       взять уже собранные прошивки

Скрипт ничего не публикует: не создаёт метки и выпуски, не отправляет код.
Нужны arduino-cli с пакетом плат m5stack, pyinstaller и библиотеки из start.bat.
Промежуточные файлы лежат в build/ или в папке из переменной LS_WORK.
"""
import argparse
import hashlib
import importlib.util
import os
import re
import shutil
import string
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("LS_WORK") or ROOT / "build").resolve()
SKETCH = ROOT / "firmware/limitstick"
SETUP = ROOT / "LimitStick-Setup.exe"
BOARDS = {"plus2": "m5stack:esp32:m5stack_stickc_plus2",
          "plus": "m5stack:esp32:m5stack_stickc_plus:PartitionScheme=huge_app"}
FW_FILES = ("limitstick.ino.bin", "limitstick.ino.bootloader.bin", "limitstick.ino.partitions.bin")
MODULES = {"PyInstaller": "pyinstaller", "PIL": "pillow", "pystray": "pystray", "serial": "pyserial", "curl_cffi": "curl_cffi"}


def read_version(path, name="VERSION"):
    found = re.search(rf'\b{name} = "([\d.]+)"', path.read_text("utf-8"))
    if not found:
        sys.exit(f"Не найдена строка {name} в {path}")
    return found.group(1)


def newest(folder, pattern):
    """Файл из папки с самой большой версией: 3.3.10 новее 3.3.9."""
    files = [f for f in folder.glob(pattern) if f.is_file()]
    return max(files, key=lambda f: [int(n) for n in re.findall(r"\d+", str(f.relative_to(folder)))], default=None)


def find_cli():
    on_path = shutil.which("arduino-cli")
    if on_path:
        return Path(on_path)
    inside = "resources/app/lib/backend/resources/arduino-cli.exe"      # arduino-cli из состава Arduino IDE 2
    places = [Path(os.environ[v]) for v in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)") if os.environ.get(v)]
    drives = [Path(f"{c}:/") for c in string.ascii_uppercase if os.path.isdir(f"{c}:/")]
    for base, prefixes in [(p, ("", "Programs/")) for p in places] + [(d, ("", "*/", "*/*/")) for d in drives]:
        for prefix in prefixes:
            for name in ("Arduino CLI/arduino-cli.exe", "arduino-cli/arduino-cli.exe", f"Arduino IDE/{inside}", f"arduino-ide/{inside}"):
                try:
                    hit = next((f for f in base.glob(prefix + name) if f.is_file()), None)
                except OSError:
                    hit = None
                if hit:
                    return hit
    return None


def prefix_maps():
    """Флаги, которые заменяют личные папки в __FILE__ на «src»."""
    home = Path.home()
    folders = [home] + ([] if ROOT.is_relative_to(home) else [ROOT])
    flags = [f"-fmacro-prefix-map={form}=src" for f in folders for form in (str(f), f.as_posix())]
    return " ".join(f'"{f}"' if " " in f else f for f in flags)


def check_firmware(folder, version):
    """Все файлы на месте, версия та же, что в исходнике, личных папок внутри нет."""
    for name in FW_FILES:
        if not (folder / name).is_file():
            sys.exit(f"Нет файла {folder / name}")
    if version.encode() not in (folder / FW_FILES[0]).read_bytes():
        sys.exit(f"Прошивка в {folder} собрана не из версии {version}")
    for name in FW_FILES:
        data = (folder / name).read_bytes().lower()
        for path in (Path.home(), ROOT):
            if any(form.lower().encode() in data for form in (str(path), path.as_posix())):
                sys.exit(f"В файле {folder / name} остался путь к личной папке")


def main():
    p = argparse.ArgumentParser(description="Локальная сборка выпуска. Ничего не публикует.")
    p.add_argument("--fw-plus2", type=Path, metavar="ПАПКА", help="готовая прошивка StickC Plus2")
    p.add_argument("--fw-plus", type=Path, metavar="ПАПКА", help="готовая прошивка StickC Plus")
    p.add_argument("--arduino-cli", type=Path, metavar="ФАЙЛ")
    p.add_argument("--arduino-config", type=Path, metavar="ФАЙЛ", help="arduino-cli.yaml; по умолчанию настройки Arduino IDE, если они есть")
    p.add_argument("--esptool", type=Path, metavar="ФАЙЛ", help="esptool.exe, рядом должен лежать его LICENSE")
    p.add_argument("--boot-app0", type=Path, metavar="ФАЙЛ")
    p.add_argument("--dry-run", action="store_true", help="только показать шаги")
    a = p.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1", "LS_WORK": str(WORK)}

    def step(title):
        print(f"\n== {title}", flush=True)

    def run(*args):
        args = [str(x) for x in args]
        print("  " + subprocess.list2cmdline(args), flush=True)
        if not a.dry_run and (code := subprocess.run(args, cwd=ROOT, env=env).returncode):
            sys.exit(f"Остановлено: команда завершилась с кодом {code}")

    step("Версии")
    versions = {f: read_version(ROOT / f) for f in ("app/config.py", "installer/setup.py")}
    fw_version = read_version(SKETCH / "limitstick.ino", "FW")
    for name, value in versions.items():
        print(f"  {name}: {value}")
    print(f"  прошивка: {fw_version}")
    if len(set(versions.values())) != 1:
        sys.exit("Версии приложения и установщика различаются")

    step("Инструменты")
    problems = []
    packages = Path(os.environ.get("ARDUINO_DIRECTORIES_DATA") or Path(os.environ.get("LOCALAPPDATA", "")) / "Arduino15") / "packages/m5stack"
    ready = {"plus2": a.fw_plus2, "plus": a.fw_plus}

    def tool(title, given, search, option):
        path = given.resolve() if given else search()
        if path and path.is_file():
            print(f"  {title}: {path}")
            return path
        problems.append(f"{title}: " + (f"нет файла {path}" if given else f"не найден, укажите {option}"))
        return None

    cli = config = None
    if not all(ready.values()):
        cli = tool("arduino-cli", a.arduino_cli, find_cli, "--arduino-cli")
        ide = Path.home() / ".arduinoIDE/arduino-cli.yaml"
        if a.arduino_config or ide.is_file():
            config = tool("настройки arduino-cli", a.arduino_config or ide, None, "--arduino-config")
    esptool = tool("esptool", a.esptool, lambda: newest(packages / "tools/esptool_py", "*/esptool.exe"), "--esptool")
    if esptool and not esptool.with_name("LICENSE").is_file():
        problems.append(f"рядом с {esptool} нет файла LICENSE")
    boot = tool("boot_app0.bin", a.boot_app0, lambda: newest(packages / "hardware/esp32", "*/tools/partitions/boot_app0.bin"), "--boot-app0")
    missing = [pip for module, pip in MODULES.items() if importlib.util.find_spec(module) is None]
    if missing:
        problems.append(f"в этом Python нет библиотек: {' '.join(missing)}")
    for text in problems:
        print(f"  ! {text}")
    if problems and not a.dry_run:
        sys.exit("Остановлено: не хватает инструментов")

    # готовые прошивки проверяются до тестов, чтобы не ждать зря
    for model, folder in ready.items():
        if folder:
            ready[model] = folder.resolve()
            check_firmware(ready[model], fw_version)

    step("Тесты")
    run(sys.executable, "-m", "unittest", "discover", "-s", "tests")

    for model, board in BOARDS.items():
        if ready[model]:
            step(f"Прошивка {model}: готовая, проверена")
            print(f"  {ready[model]}")
            continue
        step(f"Прошивка {model}")
        out = ready[model] = WORK / "firmware" / model
        maps = prefix_maps()
        run(cli or "arduino-cli", *(("--config-file", config) if config else ()), "compile", "-b", board, "--jobs", "0",
            "--build-path", WORK / "firmware" / f"{model}-tmp", "--output-dir", out,
            "--build-property", f"compiler.cpp.extra_flags={maps}", "--build-property", f"compiler.c.extra_flags={maps}", SKETCH)
        if not a.dry_run:
            check_firmware(out, fw_version)

    step("Установщик")
    run(sys.executable, ROOT / "installer/build.py", "--fw-plus2", ready["plus2"], "--fw-plus", ready["plus"],
        "--esptool", esptool or "esptool.exe", "--boot-app0", boot or "boot_app0.bin")

    step("Итог")
    if a.dry_run:
        print("  размер и SHA-256 файла LimitStick-Setup.exe")
        print("\nПоказаны только шаги, ничего не запускалось." + (" Для сборки не хватает инструментов, см. строки с «!»." if problems else ""))
        return 1 if problems else 0
    data = SETUP.read_bytes()
    print(f"  {SETUP}\n  версия:  {versions['app/config.py']}\n  размер:  {len(data)} байт ({len(data) / 2**20:.1f} МБ)\n  SHA-256: {hashlib.sha256(data).hexdigest()}")
    print("\nНичего не опубликовано.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
