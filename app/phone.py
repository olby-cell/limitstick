"""Страница для телефона: работает по ссылке с ключом доступа и только в домашней сети. По умолчанию выключена.

Ключ из ссылки по сети не передаётся: им подписаны и зашифрованы запросы и ответы, так же как ответы стика.
"""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import threading
import time
from functools import lru_cache
from io import BytesIO

import config
from approvals import crypt, mac
from config import DATA, PORT, log

FILE = DATA / "phone.bin"
HOME = [ipaddress.ip_network(n) for n in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")]
_icon_lock = threading.Lock()
RANGES = {"5h": 5 * 3600, "24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400}
EVENTS = ("wait", "done", "limit", "uac", "bg")
SKEW = 45                        # на столько секунд может расходиться время запроса
REMEMBER, MAX_IDS = 120, 4000    # сколько помним номера запросов. Дольше 2 * SKEW, поэтому старый запрос не повторить
PAD = b" " * 128                 # длиннее ответа «повтор» или «время», см. Phone._seal


def lan_ip():
    """Адрес компьютера в домашней сети. connect у UDP ничего не отправляет, только выбирает сетевую карту."""
    main, found = None, []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            main = s.getsockname()[0]
            found.append(main)
    except OSError:
        pass
    try:                                       # нет выхода в интернет или включён VPN с внешним адресом
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    home = [ip for ip in found if any(ipaddress.ip_address(ip) in net for net in HOME)]
    # адрес на .1 обычно у виртуальных карт (VirtualBox, VMware, WSL); 10.* и 172.* часто выдаёт VPN
    return min(home, key=lambda ip: (ip.endswith(".1"), [ipaddress.ip_address(ip) in net for net in HOME].index(True), ip != main), default=None)


class Phone:
    def __init__(self, settings):
        self.settings = settings
        self.lock = threading.Lock()
        self.token = self._load()
        self._qr = (None, None)
        self._ids, self._ids_lock = {}, threading.Lock()
        self._refreshed = -60.0
        self.started = int(time.time())

    def _load(self):
        try:
            return config._dpapi("CryptUnprotectData", FILE.read_bytes()).decode("ascii") or None
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            log.warning("Ключ телефона не расшифрован: %s", type(e).__name__)
            return None

    def _new_token(self):
        token = secrets.token_urlsafe(16)
        tmp = FILE.with_suffix(".tmp")
        tmp.write_bytes(config._dpapi("CryptProtectData", token.encode()))
        os.replace(tmp, FILE)
        self.token = token

    @property
    def on(self):
        return bool(self.settings["phone"] and self.token)

    def set_enabled(self, on=None, control=None, approve=None):
        with self.lock:
            if on and not self.token:
                self._new_token()
            self.settings.update({k: v for k, v in (("phone", on), ("phone_control", control), ("phone_approve", approve)) if v is not None})

    def reset(self):
        """Новая ссылка, старая сразу перестаёт работать."""
        with self.lock:
            if self.on:
                self._new_token()

    def check(self, value):
        token = self.token
        return bool(self.on and token and isinstance(value, str)
                    and hmac.compare_digest(value.encode("utf-8", "replace"), token.encode()))

    def url(self):
        ip, token = lan_ip(), self.token
        return f"http://{ip}:{PORT}/m#{token}" if ip and token else None

    def info(self):
        url = self.url() if self.on else None
        return {"on": self.on, "control": self.settings["phone_control"], "approve": self.settings["phone_approve"], "url": url, "qr": self._matrix(url) if url else None}

    def _matrix(self, url):
        old, rows = self._qr
        if old != url:
            try:
                import qr
                rows = qr.matrix(url)
            except (ImportError, ValueError) as e:
                log.warning("QR-код не построен: %s", type(e).__name__)
                return None
            self._qr = (url, rows)
        return rows

    # ---------- закрытый обмен ----------
    def handle(self, body, monitor, projects):
        """Тело POST /m/api -> (код, ответ)."""
        token = self.token
        if not self.on or not token:
            return 403, {"error": "off"}
        rid, box, sign = (body.get(k) for k in ("id", "box", "mac"))
        # номер только строчными буквами: иначе тот же запрос прошёл бы второй раз с другой записью номера
        if not all(isinstance(v, str) for v in (rid, box, sign)) or not re.fullmatch("[0-9a-f]{32}", rid) \
                or not re.fullmatch("(?:[0-9a-f]{2})+", box) or not re.fullmatch("[0-9a-f]{64}", sign):
            return 403, {"error": "token"}
        key, box = self._key(token, b"phone-c2s"), bytes.fromhex(box)
        if not hmac.compare_digest(mac(key, b"req", rid, box), bytes.fromhex(sign)):
            return 403, {"error": "token"}
        out = {"ok": False, "now": int(time.time())}
        error = self._remember(rid)
        if error:
            return 200, self._seal(token, rid, {**out, "error": error}, pad=False)
        try:
            req = json.loads(crypt(key, rid, box))
            op, t, args = req["op"], req["t"], req.get("a") or {}
            if not isinstance(op, str) or not isinstance(args, dict) or isinstance(t, bool) or not isinstance(t, (int, float)):
                raise TypeError
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return 200, self._seal(token, rid, {**out, "error": "bad_request"})
        # в таком виде не проходит и NaN; запросы, отправленные до запуска, не принимаем: их номера мы уже не помним
        if not abs(t - out["now"]) <= SKEW or t < self.started:
            return 200, self._seal(token, rid, {**out, "error": "time"})
        try:
            out = {"ok": True, "now": out["now"], "d": self._run(op, args, monitor, projects)}
        except OpError as e:
            out.update(e.args[0])
        except Exception as e:                     # текст ошибки не пишем: в нём могут быть данные запроса
            log.warning("Запрос с телефона не выполнен: %s", type(e).__name__)
            out["error"] = "other"
        return 200, self._seal(token, rid, out)

    @staticmethod
    def _key(token, name):
        return hmac.new(token.encode("ascii"), name, hashlib.sha256).digest()

    def _seal(self, token, rid, out, pad=True):
        """Ответ «повтор» зашифрован тем же потоком, что и первый ответ на этот номер, а его текст легко угадать.
        Поэтому обычный ответ начинается с пробелов: по повтору можно узнать только их."""
        key = self._key(token, b"phone-s2c")
        data = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
        box = crypt(key, rid, PAD + data if pad else data)
        return {"box": box.hex(), "mac": mac(key, b"res", rid, box).hex()}

    def _remember(self, rid):
        now = time.monotonic()
        with self._ids_lock:
            for old in list(self._ids):            # номера лежат по порядку времени
                if now - self._ids[old] <= REMEMBER:
                    break
                del self._ids[old]
            if rid in self._ids:
                return "replay"
            if len(self._ids) >= MAX_IDS:          # забывать свежие номера нельзя, лучше отказать
                return "busy"
            self._ids[rid] = now

    # ---------- что умеет телефон ----------
    def _run(self, op, a, m, projects):
        read = {"home": lambda: {**m.phone(full=True), "control": self.settings["phone_control"], "approve": m.approvals.phone_on()},
                "asks": lambda: self._asks(m),
                "live": m.phone_live, "stick": m.phone_stick, "insights": m.insights, "projects": projects.summary,
                "history": lambda: self._history(a, m), "settings": self._settings}
        change = {"refresh": lambda: self._refresh(m), "ping": m.send_ping, "message": lambda: self._message(a, m),
                  "test": lambda: self._test(a, m), "set": lambda: self._set(a), "answer": lambda: self._answer(a, m)}
        if op in read:
            return read[op]()
        if op not in change:
            raise OpError({"error": "bad_op"})
        if not self.settings["phone_control"]:
            raise OpError({"error": "readonly"})
        return change[op]() or {}

    @staticmethod
    def _history(a, m):
        if a.get("range") not in tuple(RANGES):
            raise bad("range")
        if a.get("svc") not in (None, "chatgpt"):
            raise bad("svc")
        return {"points": m.history_of(a.get("svc")).series(RANGES[a["range"]], 200)[-200:]}

    def _values(self):
        now = self.settings.values
        return {k: now[k] for k in config.SCHEMA if k in config.PHONE_KEYS}

    def _settings(self):
        values = self._values()
        return {"values": values, "rules": {k: "bool" if config.SCHEMA[k][1] is bool else list(config.SCHEMA[k][1]) for k in values}}

    def _set(self, a):
        changes = a.get("changes")
        if not isinstance(changes, dict):
            raise bad("changes")
        for k in changes:
            if k not in config.PHONE_KEYS:
                raise bad(k)
        try:
            self.settings.update(changes)
        except ValueError as e:
            raise bad(str(e)) from None
        return {"values": self._values()}

    def _refresh(self, m):
        now = time.monotonic()
        if now - self._refreshed >= 5:             # частые нажатия не превращаются в частые запросы к сервису
            self._refreshed = now
            m.refresh()

    @staticmethod
    def _asks(m):
        if not m.approvals.phone_on():
            raise OpError({"error": "readonly"})
        return {"items": m.approvals.phone_items()}

    @staticmethod
    def _answer(a, m):
        if not m.approvals.phone_on():
            raise OpError({"error": "readonly"})
        if a.get("d") not in ("allow", "deny"):
            raise bad("d")
        if not m.approvals.decide(str(a.get("id")), a["d"], "phone"):
            raise OpError({"error": "gone"})

    @staticmethod
    def _message(a, m):
        text = a.get("text")
        text = " ".join(text.encode("utf-8", "ignore").decode().split()) if isinstance(text, str) else ""
        if not 1 <= len(text) <= 80:
            raise bad("text")
        m.send_message(text)

    @staticmethod
    def _test(a, m):
        if a.get("ev") not in EVENTS:
            raise bad("ev")
        m.send_test(a["ev"])


class OpError(Exception):
    """Отказ, который увидит телефон."""


def bad(field):
    return OpError({"error": "bad_value", "field": field[:40]})


# ---------- значок ----------
def draw_face(d, k, dx=0, dy=0):
    """Мордочка Пипа в сетке 32x32, k — пикселей на клетку."""
    for x, y, rx, ry, c in ((8, 6, 5, 5, "#C97A38"), (24, 6, 5, 5, "#C97A38"), (8, 6.3, 2.5, 2.5, "#F0A0A0"), (24, 6.3, 2.5, 2.5, "#F0A0A0"),
                            (16, 14, 13, 11, "#EBA45A"), (7.5, 18, 6.5, 5.5, "#FCE6C6"), (24.5, 18, 6.5, 5.5, "#FCE6C6"),
                            (11, 12, 2.3, 2.3, "#23150D"), (21, 12, 2.3, 2.3, "#23150D"), (16, 16.5, 2.2, 1.6, "#C9566B")):
        x, y = x + dx, y + dy
        d.ellipse([(x - rx) * k, (y - ry) * k, (x + rx) * k, (y + ry) * k], fill=c)


def icon_png():
    with _icon_lock:       # несколько первых запросов сразу не рисуют значок по отдельности
        return _icon()


@lru_cache(1)
def _icon():
    """Значок для главного экрана телефона: 180x180, без прозрачности, углы скругляет сам телефон."""
    from PIL import Image, ImageDraw
    k = 18
    img = Image.new("RGB", (40 * k, 40 * k), "#2A1D14")
    draw_face(ImageDraw.Draw(img), k, 4, 7)
    out = BytesIO()
    img.resize((180, 180), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()
