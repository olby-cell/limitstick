"""Страница для телефона: ссылка с ключом доступа, только просмотр и только в домашней сети. По умолчанию выключена."""
import hmac
import ipaddress
import os
import secrets
import socket
import threading
from functools import lru_cache
from io import BytesIO

import config
from config import DATA, PORT, log

FILE = DATA / "phone.bin"
HOME = [ipaddress.ip_network(n) for n in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")]
_icon_lock = threading.Lock()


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

    def set_enabled(self, on):
        with self.lock:
            if on and not self.token:
                self._new_token()
            self.settings.update({"phone": on})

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
        return {"on": self.on, "url": url, "qr": self._matrix(url) if url else None}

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
