"""LimitStick: точка входа. Запуск: start.bat (значок появится в трее)."""
import logging
import os
import socket
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler

import config
from config import DATA, PORT, log
from monitor import Monitor
from projects import Projects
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


# ---------- трей ----------
def icon_image(cur, err):
    from PIL import Image, ImageDraw, ImageFont
    S = 64
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, S - 2, S - 2), fill=(18, 20, 26, 255))
    box = (5, 5, S - 5, S - 5)
    if cur and not err:
        left = round(100 - cur["session_used"])
        col = (61, 220, 151) if left > 50 else (255, 181, 71) if left > 20 else (255, 90, 95)
        d.arc(box, 0, 360, fill=(45, 50, 62), width=7)
        if left > 0:
            d.arc(box, -90, -90 + 3.6 * left, fill=col, width=7)
        txt = str(left)
    else:
        d.arc(box, 0, 360, fill=(217, 119, 87), width=7)
        txt = "…" if err and err[0] == "init" else "!"
    try:
        font = ImageFont.truetype("arialbd.ttf", 26 if len(txt) < 3 else 20)
    except OSError:
        font = ImageFont.load_default()
    d.text((S / 2, S / 2), txt, font=font, fill=(242, 239, 234), anchor="mm")
    return img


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
        log.info("Выключено из трея")
        icon.stop()

    menu = Menu(
        Item(lambda _: status(), None, enabled=False),
        Menu.SEPARATOR,
        Item(lambda _: t("Открыть панель", "Open dashboard"), lambda: webbrowser.open(URL), default=True),
        Item(lambda _: t("Обновить сейчас", "Refresh now"), lambda: monitor.refresh()),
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
    icon.run()


def main():
    if "--uninstall" in sys.argv:
        import uninstall
        return uninstall.main()
    setup_log()
    if running():
        log.info("Уже запущено, открываю панель")
        webbrowser.open(URL)
        return
    settings = config.Settings()
    monitor, projects = Monitor(settings), Projects()
    httpd = make_server(monitor, settings, projects)

    def scan():
        while True:
            try:
                projects.scan()
            except Exception:
                log.exception("Журналы Claude Code")
            time.sleep(120)

    for job in (httpd.serve_forever, discovery, monitor.run, monitor.pc.run, monitor.uac.run, scan):
        threading.Thread(target=job, daemon=True).start()
    log.info("LimitStick %s: %s", config.VERSION, URL)
    if not config.DEMO and not monitor.key_source and "--quiet" not in sys.argv:
        webbrowser.open(URL)  # первый запуск: сразу показываем настройку
    if "--no-tray" in sys.argv:
        stop = threading.Event()
        httpd.on_quit = stop.set
        return stop.wait()
    run_tray(monitor, settings, httpd)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log.exception("Приложение остановилось")
        raise
