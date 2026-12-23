"""Запуск вместе с Windows: запись в разделе Run текущего пользователя. По умолчанию её нет."""
import sys
import winreg
from pathlib import Path

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "LimitStick"


def command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --quiet'
    return f'"{Path(sys.executable).with_name("pythonw.exe")}" "{Path(__file__).with_name("main.py")}" --quiet'


def enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN) as k:
            return winreg.QueryValueEx(k, NAME)[0] == command()
    except OSError:
        return False


def set_enabled(on):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN) as k:
        if on:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(k, NAME)
            except FileNotFoundError:
                pass
