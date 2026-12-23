"""LimitStick: точка входа. Запуск: start.bat (значок появится в трее)."""
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler

import claude
import config
from config import DATA, PORT, log
from monitor import Monitor
from flasher import StickUpdate
from projects import Projects
from updates import Updates
from web import discovery, make_server

URL = f"http://localhost:{PORT}/"
LOG = DATA / "app.log"


def setup_log():
    handlers = [RotatingFileHandler(LOG, maxBytes=500_000, backupCount=1, encoding="utf-8")]
    if sys.stdout:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%d.%m %H:%M:%S", handlers=handlers)


def running():
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def open_panel():
    """Панель в своём окне: на панели задач у неё значок Пипа, а не браузера. Без Edge — обычная вкладка."""
    for root in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        edge = os.path.join(root or "C:\\", "Microsoft", "Edge", "Application", "msedge.exe")
        if os.path.exists(edge):
            try:
                subprocess.Popen([edge, f"--app={URL}", "--window-size=1180,880"], close_fds=True)
                return
            except OSError:
                break
    webbrowser.open(URL)


# ---------- трей ----------
def icon_image(cur, err):
    """Пип, под ним полоска остатка: зелёная, жёлтая или красная."""
    from PIL import Image, ImageDraw
    k = 8
    img = Image.new("RGBA", (32 * k, 32 * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for x, y, rx, ry, c in ((8, 6, 5, 5, "#C97A38"), (24, 6, 5, 5, "#C97A38"), (8, 6.3, 2.5, 2.5, "#F0A0A0"), (24, 6.3, 2.5, 2.5, "#F0A0A0"),
                            (16, 14, 13, 11, "#EBA45A"), (7.5, 18, 6.5, 5.5, "#FCE6C6"), (24.5, 18, 6.5, 5.5, "#FCE6C6"),
                            (11, 12, 2.3, 2.3, "#23150D"), (21, 12, 2.3, 2.3, "#23150D"), (16, 16.5, 2.2, 1.6, "#C9566B")):
        d.ellipse([(x - rx) * k, (y - ry) * k, (x + rx) * k, (y + ry) * k], fill=c)
    d.rounded_rectangle([k, 27 * k, 31 * k, 31.5 * k], 2 * k, fill="#5A4A3C")
    if cur and not err:
        left = max(0, min(100, 100 - cur["session_used"]))
        col = "#3DDC97" if left > 50 else "#FFB547" if left > 20 else "#FF5A5F"
        if left >= 5:
            d.rounded_rectangle([k, 27 * k, (1 + 0.3 * left) * k, 31.5 * k], 2 * k, fill=col)
    return img.resize((64, 64), Image.LANCZOS)


def run_tray(monitor, settings, httpd):
    import pystray
    from pystray import Menu, MenuItem as Item

    def t(ru, en):
        return ru if settings["lang"] == "ru" else en

    def status():
        cur, _, err, _, now = monitor.snapshot()
        if err or not cur:
            return t("Лимиты пока не получены", "No usage data yet")
        s = max(0, cur["session_reset"] - now)
        tail = t(f", сброс через {s // 3600}:{s % 3600 // 60:02d}", f", resets in {s // 3600}:{s % 3600 // 60:02d}") if s else ""
        return t("Осталось", "Left") + f" {100 - cur['session_used']:.0f}%" + tail

    def quit_app(icon, _):
        if httpd.flashing():
            return icon.notify(t("Стик обновляется. Выключить можно, когда закончится.", "The stick is updating. You can quit when it's done."), "LimitStick")
        log.info("Выключено из трея")
        icon.stop()

    menu = Menu(
        Item(lambda _: status(), None, enabled=False),
        Menu.SEPARATOR,
        Item(lambda _: t("Открыть панель", "Open dashboard"), lambda: open_panel(), default=True),
        Item(lambda _: t("Обновить данные", "Refresh data"), lambda: monitor.refresh()),
        Item(lambda _: t("Уведомления", "Notifications"),
             lambda: settings.update({"notify": not settings["notify"]}), checked=lambda _: settings["notify"]),
        Item(lambda _: t("Открыть лог", "Open log"), lambda: os.startfile(LOG)),
        Menu.SEPARATOR,
        Item(lambda _: t("Выключить", "Quit"), quit_app),
    )

    def update():
        cur, _, err, _, _ = monitor.snapshot()
        icon.icon = icon_image(cur, err)
        icon.title = ("DEMO · " if config.DEMO else "") + "LimitStick: " + status()
        icon.update_menu()

    cur, _, err, _, _ = monitor.snapshot()
    icon = pystray.Icon("limitstick", icon_image(cur, err), "LimitStick", menu)
    monitor.listeners.append(update)
    httpd.on_quit = icon.stop
    try:                                       # выключение компьютера: успеваем убрать сигналы из Claude Code
        icon._message_handlers[0x0011] = lambda wparam, _: 1      # выключению не мешаем
        icon._message_handlers[0x0016] = lambda wparam, _: hooks_off(settings) if wparam else None
    except AttributeError:
        pass
    icon.run()


def hooks_on(settings):
    """Сигналы в настройках Claude Code есть, только пока приложение работает: иначе Claude сообщал бы, что ему не ответили."""
    if config.DEMO:
        return
    try:
        if claude.connected() and not settings["hooks"]:
            settings.update({"hooks": True})      # подключали в версии до 3.8
        if settings["hooks"]:
            claude.connect()
    except (OSError, ValueError, AttributeError) as e:
        log.warning("Сигналы Claude Code не включены: %s", e)


def hooks_off(settings):
    if config.DEMO or not settings["hooks"]:
        return
    try:
        claude.disconnect()
    except (OSError, ValueError, AttributeError) as e:
        log.warning("Сигналы Claude Code не отключены: %s", e)


def main():
    if "--uninstall" in sys.argv:
        import uninstall
        return uninstall.main()
    setup_log()
    if running():
        log.info("Уже запущено, открываю панель")
        open_panel()
        return
    settings = config.Settings()
    monitor, projects = Monitor(settings), Projects()
    updates, stick = Updates(settings), StickUpdate(log)
    updates.blocked, stick.blocked = lambda: stick.job["busy"], lambda: updates.job["busy"]
    httpd = make_server(monitor, settings, projects, updates, stick)
    httpd.cleanup = lambda: hooks_off(settings)
    hooks_on(settings)

    def scan():
        while True:
            try:
                projects.scan()
            except Exception:
                log.exception("Журналы Claude Code")
            time.sleep(120)

    for job in (httpd.serve_forever, discovery, monitor.run, monitor.pc.run, monitor.uac.run, updates.run, scan):
        threading.Thread(target=job, daemon=True).start()
    log.info("LimitStick %s: %s", config.VERSION, URL)
    if not config.DEMO and not monitor.key_source and "--quiet" not in sys.argv:
        open_panel()  # первый запуск: сразу показываем настройку
    if "--no-tray" in sys.argv:
        stop = threading.Event()
        httpd.on_quit = stop.set
        stop.wait()
        return hooks_off(settings)
    run_tray(monitor, settings, httpd)
    hooks_off(settings)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log.exception("Приложение остановилось")
        raise
