"""HTTP: панель (только с этого компьютера), данные для стика и страница для телефона (только локальная сеть), автопоиск."""
import ipaddress
import json
import os
import socket
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import autostart
import chatgpt
import claude
import config
import flasher
import phone as phone_page
from config import DISCOVERY_PORT, PORT, log
from source import FetchError, KeySource

PAGE = Path(__file__).with_name("panel.html")
CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
       "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'")
PHONE_CSP = CSP.replace("script-src 'unsafe-inline'", "script-src 'unsafe-inline' 'self'").replace("img-src data:", "img-src 'self' data:")
PHONE_FILES = {f"/m/{n}.js": PAGE.parent / "m" / f"{n}.js" for n in ("net", "ui", "charts", "projects", "pc", "stick", "settings", "ask")}
PHONE_FILES["/m/pip.js"] = PAGE.with_name("pip.js")
PHONE_BODY = 8192                # самый длинный запрос с телефона
HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}


def is_lan(ip):
    a = ipaddress.ip_address(ip)
    return a.is_private or a.is_loopback


class Handler(BaseHTTPRequestHandler):
    monitor = settings = projects = updates = stick_update = phone = None
    timeout = 15

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", csp=CSP):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", csp)
        self.end_headers()
        self.wfile.write(body)

    def _local(self):
        """Панель открывается только на самом компьютере. Проверка Host не пускает чужие сайты (DNS rebinding)."""
        return ipaddress.ip_address(self.client_address[0]).is_loopback and self.headers.get("Host", "") in HOSTS

    def _device(self):
        """Адреса для стика. Браузерам здесь делать нечего: иначе чужой сайт мог бы менять настройки стика обычной картинкой.
        По http на адрес в локальной сети браузер не шлёт Sec-Fetch-Site, поэтому узнаём его и по User-Agent.
        На localhost шлёт, поэтому там ответ для стика можно открыть в браузере и посмотреть."""
        h = self.headers
        return (self._lan() and not h.get("Origin") and not h.get("Referer") and h.get("Sec-Fetch-Site", "none") == "none"
                and ("mozilla" not in h.get("User-Agent", "").lower() or ipaddress.ip_address(self.client_address[0]).is_loopback))

    def _lan(self):
        """Запрос из локальной сети и по IP, а не по чужому имени сайта (DNS rebinding)."""
        if not is_lan(self.client_address[0]):
            return False
        host, _, port = self.headers.get("Host", "").rpartition(":")
        try:
            return port == str(PORT) and (host == "localhost" or bool(ipaddress.ip_address(host)))
        except ValueError:
            return False

    def do_GET(self):
        url = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/usage":
            if not self._device():
                return self._send(403, {"error": "lan"})
            self._stick_seen(q)
            self._stick_settings(q.get("set", ""))
            return self._send(200, self.monitor.usage(q.get("pc") == "1"))
        if url.path == "/answer":
            ok = self._device() and self.monitor.approvals.answer(q.get("id", ""), q.get("d", ""), q.get("mac", ""))
            return self._send(200 if ok else 403, {"ok": ok})
        if url.path == "/m" or url.path.startswith("/m/"):
            return self._phone(url.path)
        if not self._local():
            return self._send(403, {"error": "local"})
        if url.path == "/api/phone":
            return self._send(200, self.phone.info())
        if url.path == "/":
            return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if url.path == "/api/state":
            return self._send(200, {**self.monitor.dashboard(), "settings": self.settings.values, "autostart": autostart.enabled(),
                                    "update": self.updates.summary() if self.updates else None, "stick_update": self._stick_update()})
        if url.path == "/api/live":
            return self._send(200, {**self.monitor.live(), "hooks": claude.connected(),
                                    "paired": bool(self.monitor.approvals.key) and claude.connected(True)})
        if url.path == "/api/history":
            return self._send(200, (self.monitor.gpt if q.get("svc") == "chatgpt" and self.settings["show"] == "both" else self.monitor.main).history.series(phone_page.RANGES.get(q.get("range"), 86400)))
        if url.path == "/api/insights":
            return self._send(200, self.monitor.insights())
        if url.path == "/api/projects":
            return self._send(200, self.projects.summary())
        self._send(404, {"error": "not_found"})

    def _phone(self, path):
        """Файлы страницы для телефона. Секретов в них нет, поэтому открываются и с выключенным доступом: страница объяснит, что делать."""
        if not self._lan():
            return self._send(403, {"error": "lan"})
        if path == "/m":
            return self._send(200, PAGE.with_name("phone.html").read_bytes(), "text/html; charset=utf-8", PHONE_CSP)
        if path in PHONE_FILES:
            try:
                return self._send(200, PHONE_FILES[path].read_bytes(), "text/javascript; charset=utf-8", PHONE_CSP)
            except FileNotFoundError:
                return self._send(404, {"error": "not_found"})
        if path == "/m/icon.png":
            return self._send(200, phone_page.icon_png(), "image/png", PHONE_CSP)
        self._send(404, {"error": "not_found"})

    def _phone_api(self):
        """Запросы страницы для телефона: зашифрованы и подписаны ключом из ссылки."""
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        # немного лишнего дочитываем, иначе Windows оборвёт соединение раньше, чем телефон прочитает ответ
        raw = self.rfile.read(min(size, 65536)) if size > 0 else b""
        origin = self.headers.get("Origin")
        if not self._lan() or origin not in (None, "http://" + self.headers["Host"]):
            return self._send(403, {"error": "lan"})
        if not self.phone.on:
            return self._send(403, {"error": "off"})
        try:
            if not 0 < size <= PHONE_BODY or self.headers.get_content_type() != "application/json":
                raise ValueError
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self._send(400, {"error": "bad_request"})
        code, out = self.phone.handle(body, self.monitor, self.projects)
        self._send(code, out, csp=PHONE_CSP)

    def _stick_update(self):
        s = self.stick_update
        return {"version": s.version(), "usb": bool(s.version() and not s.job["busy"] and flasher.find_stick()), **s.job} if s else None

    def _stick_settings(self, text):
        """Настройки, изменённые кнопками стика: «bright:120,wait_sound:squeak»."""
        for part in text.split(",")[:40]:
            key, _, raw = part.partition(":")
            if key not in config.STICK_KEYS:
                continue
            default = config.SCHEMA[key][0]
            try:
                value = raw == "1" if isinstance(default, bool) else int(raw) if isinstance(default, int) else raw
                if isinstance(default, str) and raw.isdigit():
                    value = config.SCHEMA[key][1][int(raw)]   # стик присылает номер варианта
                self.settings.update({key: value})
            except (ValueError, IndexError):
                log.warning("Стик прислал неверную настройку: %s", key[:20])

    def _stick_seen(self, q):
        if "bat" not in q:
            return
        def num(k, lo, hi):
            try:
                return max(lo, min(hi, int(q[k])))
            except (KeyError, ValueError):
                return None
        self.monitor.stick = {"seen": int(time.time()), "ip": self.client_address[0], "bat": num("bat", 0, 100),
                              "chg": q.get("chg") == "1", "rssi": num("rssi", -120, 0), "fw": q.get("fw", "")[:12],
                              "screen": q.get("scr", "")[:12]}

    def do_POST(self):
        if urlsplit(self.path).path == "/m/api":
            return self._phone_api()
        # X-LimitStick не может поставить обычная форма с чужого сайта
        if not self._local() or self.headers.get("X-LimitStick") != "1":
            return self._send(403, {"error": "local"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 <= size <= (20_000_000 if self.path == "/hook" else 10000):
                raise ValueError
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._send(400, {"error": "bad_request"})
        m, path = self.monitor, urlsplit(self.path).path
        if path == "/hook":
            m.claude.event(body)
            answer = m.approvals.handle(body, self.connection)
            try:
                return self._send(200, answer or b"")
            except OSError:      # Claude Code уже закрыл запрос
                return None
        if path == "/api/stick/pair" and not config.DEMO:
            error = m.approvals.pair()
            if not error:
                try:
                    claude.connect()
                    self.settings.update({"hooks": True})
                except (OSError, ValueError):
                    error = "claude_settings"
            return self._send(400 if error else 200, {"error": error} if error else {"ok": True})
        if path == "/api/stick/unpair":
            m.approvals.unpair()
            return self._send(200, {"ok": True})
        if path in ("/api/hooks/connect", "/api/hooks/disconnect") and not config.DEMO:
            try:
                on = path.endswith("/connect")
                (claude.connect if on else claude.disconnect)()
                self.settings.update({"hooks": on})
            except (OSError, ValueError) as e:
                log.warning("Настройки Claude Code не изменены: %s", e)
                return self._send(400, {"error": "claude_settings"})
            return self._send(200, {"ok": True})
        if path == "/api/stick/test":
            if body.get("ev") not in phone_page.EVENTS:
                return self._send(400, {"error": "bad_value"})
            m.send_test(body["ev"])
            return self._send(200, {"ok": True})
        if path in ("/api/phone", "/api/phone/reset"):
            changes = {k: body[k] for k in ("on", "control", "approve") if k in body}
            if path == "/api/phone" and not (changes and all(isinstance(v, bool) for v in changes.values())):
                return self._send(400, {"error": "bad_value"})
            try:
                self.phone.reset() if path.endswith("/reset") else self.phone.set_enabled(**changes)
            except OSError as e:
                log.warning("Доступ с телефона не изменён: %s", type(e).__name__)
                return self._send(400, {"error": "other"})
            return self._send(200, self.phone.info())
        if path == "/api/settings":
            for k in ("phone", "phone_control", "phone_approve"):     # доступ с телефона включают только через /api/phone
                if k in body:
                    return self._send(400, {"error": "bad_value", "field": k})
            try:
                self.settings.update(body)
            except ValueError as e:
                return self._send(400, {"error": "bad_value", "field": str(e)})
            if "source" in body or "show" in body:
                m.refresh()
            return self._send(200, self.settings.values)
        if path == "/api/autostart" and not config.DEMO:
            if not isinstance(body.get("on"), bool):
                return self._send(400, {"error": "bad_value"})
            try:
                autostart.set_enabled(body["on"])
            except OSError as e:
                log.warning("Автозапуск не изменён: %s", e)
                return self._send(400, {"error": "autostart"})
            return self._send(200, {"on": autostart.enabled()})
        if path == "/api/quit" and self.server.flashing():
            return self._send(409, {"error": "flashing"})
        if path == "/api/quit":          # установщик закрывает приложение перед обновлением
            self._send(200, {"ok": True})
            log.info("Выключено установщиком")
            self.server.cleanup()
            return self.server.on_quit()
        if path in ("/api/statusline/connect", "/api/statusline/disconnect") and not config.DEMO:
            try:
                (claude.connect_statusline if path.endswith("/connect") else claude.disconnect_statusline)()
            except FileExistsError:
                return self._send(400, {"error": "statusline_busy"})
            except (OSError, ValueError):
                return self._send(400, {"error": "claude_settings"})
            return self._send(200, {"ok": True})
        if path == "/api/update/check" and self.updates:
            try:
                return self._send(200, {"version": (self.updates.check() or {}).get("version")})
            except Exception as e:
                log.info("Обновления не проверены: %s", type(e).__name__)
                return self._send(400, {"error": "net"})
        if path == "/api/update/install" and self.updates:
            ok = self.updates.start()
            return self._send(200 if ok else 400, {"ok": ok})
        if path == "/api/stick/update" and self.stick_update:
            ok = self.stick_update.start()
            return self._send(200 if ok else 400, {"ok": ok})
        if path == "/api/chatgpt/login" and not config.DEMO:
            error = chatgpt.login()
            return self._send(400 if error else 200, {"error": error} if error else {"ok": True})
        if path == "/api/refresh":
            m.refresh()
            return self._send(200, {"ok": True})
        if path == "/api/key" and not config.DEMO:
            return self._set_key(body)
        if path == "/api/key/delete" and not config.DEMO:
            config.delete_key()
            m.set_key(None)
            m.refresh()
            return self._send(200, {"ok": True})
        if path == "/api/stick/ping":
            m.send_ping()
            return self._send(200, {"ok": True})
        if path == "/api/stick/message":
            text = " ".join(str(body.get("text", "")).split())[:80]
            if not text:
                return self._send(400, {"error": "empty"})
            m.send_message(text)
            return self._send(200, {"ok": True})
        self._send(404, {"error": "not_found"})

    def _set_key(self, body):
        key = config.clean_key(body.get("key"))
        if not key:
            return self._send(400, {"error": "key_format"})
        src = KeySource(key)
        try:
            src.fetch()  # сохраняем только рабочий ключ
        except FetchError as e:
            return self._send(400, {"error": e.code})
        except Exception:
            log.exception("Проверка ключа")
            return self._send(400, {"error": "other"})
        config.save_key(key)
        self.monitor.key_source = src
        self.monitor.refresh()
        self._send(200, {"ok": True})


class Server(ThreadingHTTPServer):
    daemon_threads = True
    cleanup = staticmethod(lambda: None)
    flashing = staticmethod(lambda: bool(Handler.stick_update and Handler.stick_update.job["busy"]))
    on_quit = staticmethod(lambda: os._exit(0))   # пока значок в трее не готов, закрываемся сразу
    allow_reuse_address = False  # иначе Windows позволит запустить две копии на одном порту
    LAN_MAX, IP_MAX = 48, 12     # одновременных запросов из сети: всего и с одного адреса

    def __init__(self, *a):
        self.busy, self.busy_lock = Counter(), threading.Lock()
        super().__init__(*a)

    def process_request(self, request, client_address):
        """Одно устройство в сети не должно занять все потоки. Свой компьютер не ограничиваем: hook ждёт ответа до 10 минут."""
        ip = client_address[0]
        if not ipaddress.ip_address(ip).is_loopback:
            with self.busy_lock:
                if self.busy[ip] >= self.IP_MAX or self.busy.total() >= self.LAN_MAX:
                    return self.shutdown_request(request)
                self.busy[ip] += 1
        try:
            super().process_request(request, client_address)
        except BaseException:        # поток не создан
            self._release(ip)
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._release(client_address[0])

    def _release(self, ip):
        with self.busy_lock:
            if self.busy[ip] > 1:
                self.busy[ip] -= 1
            else:
                del self.busy[ip]


def make_server(monitor, settings, projects, updates=None, stick_update=None, phone=None):
    Handler.monitor, Handler.settings, Handler.projects = monitor, settings, projects
    Handler.updates, Handler.stick_update = updates, stick_update
    Handler.phone = phone or phone_page.Phone(settings)
    return Server(("0.0.0.0", PORT), Handler)


def discovery():
    """Стик спрашивает всю сеть «LIMITSTICK?», мы отвечаем номером порта."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("0.0.0.0", DISCOVERY_PORT))
    except OSError as e:
        return log.error("Автопоиск не запущен: %s", e)
    while True:
        try:
            data, addr = s.recvfrom(64)
            if data.strip() == b"LIMITSTICK?" and is_lan(addr[0]):
                s.sendto(f"LIMITSTICK:{PORT}".encode(), addr)
                log.info("Стик ищет компьютер, ответили %s", addr[0])
        except OSError:
            time.sleep(0.2)
