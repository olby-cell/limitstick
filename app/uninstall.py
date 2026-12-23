"""Удаление LimitStick, поставленного установщиком: LimitStick.exe --uninstall"""
import ctypes
import os
import shutil
import subprocess
import sys
import winreg
from pathlib import Path

import autostart
import claude
import config

REG = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\LimitStick"
YES_NO, YES, ICON_Q, ICON_I = 4, 6, 0x20, 0x40


def ask(text, flags):
    return ctypes.windll.user32.MessageBoxW(None, text, "LimitStick", flags | 0x40000)


def main():
    ru = config.Settings()["lang"] == "ru"
    if ask("Удалить LimitStick с этого компьютера?" if ru else "Remove LimitStick from this computer?", YES_NO | ICON_Q) != YES:
        return
    wipe = ask("Удалить также историю, настройки и сохранённый ключ?" if ru
               else "Also delete history, settings and the saved key?", YES_NO | ICON_Q) == YES
    try:
        claude.disconnect()
        claude.disconnect_statusline()
    except (OSError, ValueError):
        pass  # настройки Claude Code повреждены или заняты: не трогаем
    subprocess.run(["taskkill", "/IM", "LimitStick.exe", "/F", "/FI", f"PID ne {os.getpid()}"],
                   creationflags=0x08000000, capture_output=True)
    home = Path(sys.executable).parent
    try:
        autostart.set_enabled(False)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG) as k:
            for name in ("DesktopLink", "MenuLink"):
                link = Path(winreg.QueryValueEx(k, name)[0])
                if link.name == "LimitStick.lnk":
                    link.unlink(missing_ok=True)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG)
    except OSError:
        pass
    if wipe and config.DATA.name == ".limitstick":
        shutil.rmtree(config.DATA, ignore_errors=True)
    ask("LimitStick удалён." if ru else "LimitStick is removed.", ICON_I)
    # папку, из которой запущены, удаляем после выхода; проверяем, что это действительно наша папка
    if home.name == "LimitStick" and (home / "limitstick-statusline.exe").exists():
        subprocess.Popen(f'cmd /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{home}"', creationflags=0x08000000, cwd=str(home.parent))
