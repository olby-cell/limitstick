"""
Локальный сервер для M5StickC Plus2: берёт лимит Claude с claude.ai и отдаёт его по http.
Плюс уведомления Windows: лимит < 20%, < 10%, лимит сбросился, кука протухла.

Запуск: start.bat (с окном) или run_hidden.vbs (без окна, лог в server.log).
ESP32 опрашивает http://<IP_компьютера>:8765/usage
"""
import base64
import json
import os
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

from curl_cffi import requests

SESSION = os.environ["CLAUDE_SESSION"].strip().strip('"')
ORG = os.environ.get("CLAUDE_ORG")
PORT = 8765
DISCOVERY_PORT = 8766  # UDP, по нему стик сам находит компьютер
POLL_SECONDS = 60  # не чаще раза в минуту

HEADERS = {
    "accept": "application/json",
    "accept-language": "en-US,en;q=0.9",
    "anthropic-client-platform": "web_claude_ai",
    "content-type": "application/json",
    "origin": "https://claude.ai",
    "referer": "https://claude.ai/settings/usage",
}
COOKIES = {"sessionKey": SESSION}

state = {"ok": False, "error": "ещё не загружено", "error_code": "init"}
wake = threading.Event()          # «обновить сейчас» из меню трея
notify_enabled = True
TRAY = os.environ.get("CLAUDE_TRAY") == "1"
tray_icon = None


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------- уведомления Windows ----------
def notify(title, body):
    if os.name != "nt" or not notify_enabled:
        return
    t = title.replace("'", "''")
    b = body.replace("'", "''")
    ps = f"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
$tpl = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$x = $tpl.GetElementsByTagName('text')
$x.Item(0).AppendChild($tpl.CreateTextNode('{t}')) > $null
$x.Item(1).AppendChild($tpl.CreateTextNode('{b}')) > $null
$n = [Windows.UI.Notifications.ToastNotification]::new($tpl)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}}\\WindowsPowerShell\\v1.0\\powershell.exe').Show($n)
"""
    enc = base64.b64encode(ps.encode("utf-16-le")).decode()
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", enc],
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
    except Exception as e:
        log("Уведомление не показано:", e)


# ---------- claude.ai ----------
class FetchError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def get(url):
    try:
        r = requests.get(url, headers=HEADERS, cookies=COOKIES,
                         impersonate="chrome", timeout=20)
    except Exception as e:
        raise FetchError("net", f"нет интернета или claude.ai недоступен: {e}")
    if r.status_code == 200:
        return r.json()
    body = r.text[:300].replace("\n", " ")
    low = body.lower()
    if "just a moment" in low or "cf-chl" in low or "cloudflare" in low:
        raise FetchError("cloudflare", f"HTTP {r.status_code}: Cloudflare блокирует запрос")
    if r.status_code in (401, 403):
        raise FetchError("cookie", f"HTTP {r.status_code}: кука протухла или неверная. Ответ: {body}")
    raise FetchError("http", f"HTTP {r.status_code}: {body}")


def find_org():
    orgs = get("https://claude.ai/api/organizations")
    for o in orgs:
        if "chat" in (o.get("capabilities") or []):
            return o["uuid"]
    return orgs[0]["uuid"]


def to_epoch(iso):
    if not iso:
        return 0
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())


COOKIE_HELP = """
  Как обновить куку:
  1. Edge -> claude.ai -> F12 -> «Приложение» -> «Файлы cookie» -> https://claude.ai
  2. Скопируй значение sessionKey (начинается с sk-ant-sid)
  3. Вставь его в start.bat в строку set CLAUDE_SESSION=...
  4. Перезапусти: закрой сервер (Диспетчер задач -> python) и запусти run_hidden.vbs или start.bat
"""


def poll():
    global ORG, state
    prev_left = None
    notified = {"20": False, "10": False, "cookie": False}
    while True:
        try:
            if not ORG:
                ORG = find_org()
            u = get(f"https://claude.ai/api/organizations/{ORG}/usage")
            five = u.get("five_hour") or {}
            week = u.get("seven_day") or {}
            used = round(five.get("utilization") or 0)
            state = {
                "ok": True,
                "session_used": used,
                "session_reset": to_epoch(five.get("resets_at")),
                "week_used": round(week.get("utilization") or 0),
                "week_reset": to_epoch(week.get("resets_at")),
                "now": int(time.time()),
            }
            log(state)

            left = 100 - used
            notified["cookie"] = False
            if prev_left is not None:
                if left - prev_left >= 30:
                    notify("Claude: лимит сбросился", f"Снова доступно {left}% на 5 часов.")
                    notified["20"] = notified["10"] = False
                if left <= 10 and not notified["10"]:
                    notify("Claude: осталось меньше 10%", f"Осталось {left}% лимита сессии.")
                    notified["10"] = notified["20"] = True
                elif left <= 20 and not notified["20"]:
                    notify("Claude: осталось меньше 20%", f"Осталось {left}% лимита сессии.")
                    notified["20"] = True
            prev_left = left

        except FetchError as e:
            state = {"ok": False, "error": str(e)[:80], "error_code": e.code, "now": int(time.time())}
            log("Ошибка:", e)
            if e.code == "cookie":
                ORG = None
                print(COOKIE_HELP, flush=True)
                if not notified["cookie"]:
                    notify("Claude Limit: обнови куку", "sessionKey устарел. Вставь новый в start.bat.")
                    notified["cookie"] = True
        except Exception as e:
            state = {"ok": False, "error": str(e)[:80], "error_code": "other", "now": int(time.time())}
            log("Ошибка:", e)
        update_tray()
        wake.wait(POLL_SECONDS)
        wake.clear()



# ---------- значок в трее ----------
def ensure_tray_libs():
    try:
        import pystray  # noqa
        from PIL import Image  # noqa
        return True
    except ImportError:
        log("Ставлю pystray и pillow для значка в трее...")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "pystray", "pillow"],
                           creationflags=0x08000000 if os.name == "nt" else 0)
        try:
            import pystray  # noqa
            from PIL import Image  # noqa
            return True
        except ImportError:
            log("Не удалось поставить pystray/pillow, работаю без трея")
            return False


def level_rgb(left):
    if left > 50:
        return (61, 220, 151)
    if left > 20:
        return (255, 181, 71)
    return (255, 90, 95)


def make_icon_image():
    from PIL import Image, ImageDraw, ImageFont
    S = 64
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, S - 2, S - 2), fill=(18, 20, 26, 255))
    if state.get("ok"):
        left = 100 - state["session_used"]
        col = level_rgb(left)
        d.arc((5, 5, S - 5, S - 5), 0, 360, fill=(45, 50, 62), width=7)
        if left > 0:
            d.arc((5, 5, S - 5, S - 5), -90, -90 + 360 * left / 100, fill=col, width=7)
        txt = str(left)
    else:
        code = state.get("error_code")
        col = (217, 119, 87) if code in ("cookie", "init") else (150, 155, 165)
        d.arc((5, 5, S - 5, S - 5), 0, 360, fill=col, width=7)
        txt = "!" if code == "cookie" else ("…" if code == "init" else "?")
    try:
        font = ImageFont.truetype("arialbd.ttf", 26 if len(txt) < 3 else 20)
    except Exception:
        font = ImageFont.load_default()
    w = d.textlength(txt, font=font)
    d.text(((S - w) / 2, S / 2 - 15), txt, font=font, fill=(242, 239, 234))
    return img


def status_text():
    if state.get("ok"):
        left = 100 - state["session_used"]
        wl = 100 - state["week_used"]
        s = max(0, state["session_reset"] - int(time.time()))
        reset = f"{s // 3600}:{(s % 3600) // 60:02d}" if state["session_reset"] else "--:--"
        return f"Claude: сессия {left}% (сброс через {reset}), неделя {wl}%"
    code = state.get("error_code")
    msg = {"cookie": "обнови куку в start.bat", "cloudflare": "Cloudflare блокирует",
           "net": "нет интернета", "init": "загрузка..."}.get(code, "ошибка claude.ai")
    return f"Claude Limit: {msg}"


def update_tray():
    if tray_icon is None:
        return
    try:
        tray_icon.icon = make_icon_image()
        tray_icon.title = status_text()[:127]
        tray_icon.update_menu()
    except Exception as e:
        log("Трей:", e)


def run_tray():
    global tray_icon, notify_enabled
    import pystray
    import webbrowser
    from pystray import Menu, MenuItem as Item

    here = os.path.dirname(os.path.abspath(__file__))

    def refresh(icon, item):
        wake.set()

    def open_log(icon, item):
        p = os.path.join(here, "server.log")
        if os.path.exists(p):
            os.startfile(p)

    def open_usage(icon, item):
        webbrowser.open("https://claude.ai/settings/usage")

    def toggle_notify(icon, item):
        global notify_enabled
        notify_enabled = not notify_enabled

    def quit_app(icon, item):
        log("Сервер выключен из трея")
        icon.stop()
        os._exit(0)

    menu = Menu(
        Item(lambda item: status_text(), None, enabled=False),
        Menu.SEPARATOR,
        Item("Обновить сейчас", refresh, default=True),
        Item("Открыть лимиты на claude.ai", open_usage),
        Item("Открыть лог", open_log),
        Item("Уведомления", toggle_notify, checked=lambda item: notify_enabled),
        Menu.SEPARATOR,
        Item("Выключить сервер", quit_app),
    )
    tray_icon = pystray.Icon("claude_limit", make_icon_image(), status_text(), menu)

    def tick():                      # обновляем таймер в подсказке раз в минуту
        while True:
            time.sleep(60)
            update_tray()
    threading.Thread(target=tick, daemon=True).start()
    tray_icon.run()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/usage":
            self.send_response(404)
            self.end_headers()
            return
        body = json.dumps(state).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


# ---------- автопоиск: стик спрашивает «кто тут сервер?» на всю сеть ----------
def discovery():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("0.0.0.0", DISCOVERY_PORT))
    except OSError as e:
        log("Автопоиск не запущен:", e)
        return
    while True:
        try:
            data, addr = s.recvfrom(64)
            if data.strip() == b"CLAUDE_LIMIT?":
                s.sendto(f"CLAUDE_LIMIT:{PORT}".encode(), addr)
                log("Стик нашёл сервер, его адрес:", addr[0])
        except OSError as e:
            log("Автопоиск:", e)
            time.sleep(1)


def port_busy(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


if __name__ == "__main__":
    if port_busy(PORT):
        log(f"Сервер уже запущен (порт {PORT} занят). Второй не нужен.")
        sys.exit(0)
    if SESSION.startswith("sk-ant-sid"):
        log("Кука:", SESSION[:14] + "...")
    else:
        log("Кука НЕ похожа на sessionKey (должна начинаться с sk-ant-sid)")
    log(f"Сервер на порту {PORT}")
    httpd = HTTPServer(("0.0.0.0", PORT), Handler)
    use_tray = TRAY and ensure_tray_libs()
    threading.Thread(target=poll, daemon=True).start()
    threading.Thread(target=discovery, daemon=True).start()
    notify("Claude Limit запущен", "Значок в трее справа внизу." if use_tray else "Stick получает данные о лимите.")
    if use_tray:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        run_tray()
    else:
        httpd.serve_forever()
