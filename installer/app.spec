# Приложение без Python: LimitStick.exe (трей) и limitstick-statusline.exe (строка состояния Claude Code)
import glob
import os
APP = os.path.join(SPECPATH, "..", "app")
a = Analysis([os.path.join(APP, "main.py")], pathex=[APP], datas=[(os.path.join(APP, f), ".") for f in ("panel.html", "phone.html", "pip.js")]
             + [(f, "m") for f in glob.glob(os.path.join(APP, "m", "*.js"))],
             hiddenimports=["uninstall", "pystray._win32"], excludes=["tkinter", "unittest", "pydoc"])
b = Analysis([os.path.join(APP, "statusline.py")], pathex=[APP], excludes=["tkinter", "unittest", "pydoc"])
icon = os.environ["LS_ICON"]
exe_a = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="LimitStick", console=False, icon=icon)
exe_b = EXE(PYZ(b.pure), b.scripts, exclude_binaries=True, name="limitstick-statusline", console=True, icon=icon)
COLLECT(exe_a, a.binaries, a.datas, exe_b, b.binaries, b.datas, name="LimitStick")
