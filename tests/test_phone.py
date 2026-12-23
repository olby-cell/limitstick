"""Страница для телефона. Запуск: py tests\\test_phone.py — без интернета, стика и настоящего ключа."""
import http.client
import io
import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

if "config" not in sys.modules:       # при общем запуске папку и порт уже выбрал test_app.py
    TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    os.environ.update(LIMITSTICK_DATA=TMP.name, LIMITSTICK_PORT="8793", LIMITSTICK_DISCOVERY_PORT="8794")
    os.environ.pop("LIMITSTICK_DEMO", None)
sys.path.insert(0, str(Path(__file__).parents[1] / "app"))

import config  # noqa: E402
import history  # noqa: E402
import phone  # noqa: E402
import projects  # noqa: E402
import web  # noqa: E402
from monitor import Monitor  # noqa: E402

BIN = config.DATA / "phone.bin"
LAN = "192.168.1.77"
PROJECT = "ZebraSecretProject"
KEYS = {"now", "ts", "lang", "demo", "ok", "error", "stale", "session_left", "session_reset", "week_left", "week_reset", "eta",
        "warn1", "warn2", "week1", "week2", "pip_set", "party_sec", "claude"}
CLAUDE_KEYS = {"st", "sec", "count", "done_ago"}
PAGES = ("/m", "/m/pip.js", "/m/icon.png", "/m/data")


def fresh():
    """Настройка выключена, ключа ещё не было."""
    BIN.unlink(missing_ok=True)
    s = config.Settings()
    s.update({"phone": False, "lang": "ru"})
    return s


def put(m, used, week, reset=None, wreset=None, error=None):
    now = int(time.time())
    c = {"session_used": used, "session_reset": now + 3600 if reset is None else reset,
         "week_used": week, "week_reset": now + 86400 if wreset is None else wreset, "ts": now}
    with m.lock:
        m.cur, m.fc, m.error, m.active = c, history.forecast([], c, now), error, "key"
    return c


class TestToken(unittest.TestCase):
    def setUp(self):
        self.s = fresh()
        self.p = phone.Phone(self.s)

    def tearDown(self):
        fresh()

    def test_off_by_default(self):
        self.assertEqual(config.SCHEMA["phone"], (False, bool))
        self.assertNotIn("phone", config.STICK_KEYS)
        self.assertFalse(self.p.on)
        self.assertEqual(self.p.info(), {"on": False, "url": None, "qr": None})
        for v in ("", None, "x"):
            self.assertFalse(self.p.check(v), repr(v))

    def test_created_once_and_kept(self):
        self.p.set_enabled(True)
        t = self.p.token
        self.assertRegex(t, r"^[\w-]{22}$")
        self.assertTrue(self.p.on and self.s["phone"] and self.p.check(t))
        again = phone.Phone(config.Settings())     # перезапуск
        self.assertTrue(again.on)
        self.assertEqual(again.token, t)
        self.assertTrue(again.check(t))
        self.p.set_enabled(False)
        self.assertFalse(self.p.on or self.p.check(t))
        self.assertFalse(phone.Phone(config.Settings()).check(t))
        self.p.set_enabled(True)
        self.assertEqual(self.p.token, t)

    def test_encrypted_on_disk(self):
        self.p.set_enabled(True)
        raw, t = BIN.read_bytes(), self.p.token
        self.assertNotIn(t.encode(), raw)
        self.assertNotIn(t.encode("utf-16-le"), raw)
        for f in config.DATA.iterdir():
            if f.is_file() and f.suffix in (".json", ".tmp", ".log", ".txt"):
                self.assertNotIn(t.encode(), f.read_bytes(), f.name)

    def test_reset(self):
        self.p.set_enabled(True)
        old = self.p.token
        self.p.reset()
        new = self.p.token
        self.assertNotEqual(old, new)
        self.assertRegex(new, r"^[\w-]{22}$")
        self.assertFalse(self.p.check(old))
        self.assertTrue(self.p.check(new))
        again = phone.Phone(config.Settings())
        self.assertEqual((again.check(old), again.check(new)), (False, True))

    def test_reset_does_not_enable(self):
        self.p.set_enabled(True)
        self.p.set_enabled(False)
        self.p.reset()
        self.assertFalse(self.p.on or config.Settings()["phone"] or self.p.check(self.p.token))

    def test_wrong_values(self):
        self.p.set_enabled(True)
        t = self.p.token
        for v in (None, "", " ", t[:-1], t + "x", " " + t, t.swapcase(), "ключ", "\xff" * 22, "\ud800", "x" * 100000):
            self.assertIs(self.p.check(v), False, repr(v)[:40])

    def test_broken_file(self):
        """Настройка включена, а ключ не прочитать: никого не пускаем и не падаем."""
        self.p.set_enabled(True)
        old = self.p.token
        for junk in (b"", b"junk"):
            BIN.write_bytes(junk)
            p = phone.Phone(config.Settings())
            for v in ("", None, "None", old):
                self.assertFalse(p.check(v), repr(v))
        p.set_enabled(True)
        self.assertTrue(p.check(p.token))

    def test_info(self):
        self.p.set_enabled(True)
        i = self.p.info()
        self.assertEqual((set(i), i["on"]), ({"on", "url", "qr"}, True))
        if i["url"] is None:            # компьютер без сети
            return self.assertIsNone(i["qr"])
        m = re.fullmatch(r"http://(\d+\.\d+\.\d+\.\d+):(\d+)/m#(.+)", i["url"])
        self.assertTrue(m)
        self.assertEqual((m[2], m[3]), (str(config.PORT), self.p.token))
        self.assertFalse(m[1].startswith("127."))
        self.assertTrue(all(len(r) == len(i["qr"]) and set(r) <= {"0", "1"} for r in i["qr"]))
        self.assertGreaterEqual(len(i["qr"]), 21)


class TestData(unittest.TestCase):
    """Monitor.phone(): что именно видит телефон."""
    def setUp(self):
        self.s = fresh()
        self.m = Monitor(self.s, notify=lambda *a: None)
        self.addCleanup(self.m.history.db.close)

    def get(self):
        d = self.m.phone()
        self.assertEqual(set(d), KEYS)
        self.assertEqual(set(d["claude"]), CLAUDE_KEYS)
        for k in ("now", "session_reset", "week_reset", "eta", "warn1", "warn2", "week1", "week2", "party_sec"):
            self.assertIs(type(d[k]), int, k)
        for k in ("demo", "ok", "stale"):
            self.assertIs(type(d[k]), bool, k)
        for k in ("session_left", "week_left"):
            self.assertIn(type(d[k]), (int, type(None)), k)
        for k in ("sec", "count"):
            self.assertIs(type(d["claude"][k]), int, k)
        return d

    def test_good_data(self):
        c = put(self.m, 25.4, 60.0)
        d = self.get()
        self.assertEqual((d["ok"], d["error"], d["stale"], d["demo"], d["lang"]), (True, None, False, config.DEMO, "ru"))
        self.assertEqual((d["session_left"], d["week_left"]), (75, 40))
        self.assertEqual((d["session_reset"], d["week_reset"]), (c["session_reset"], c["week_reset"]))
        self.assertEqual([d[k] for k in ("warn1", "warn2", "week1", "week2", "pip_set", "party_sec")],
                         [self.s[k] for k in ("warn1", "warn2", "week1", "week2", "pip_set", "party_sec")])
        self.assertLess(abs(d["now"] - time.time()), 5)

    def test_clamped(self):
        for used, left in ((130.0, 0), (100.0, 0), (0.0, 100), (-7.0, 100)):
            put(self.m, used, used)
            d = self.get()
            self.assertEqual((d["session_left"], d["week_left"]), (left, left), used)

    def test_no_data(self):
        for code in ("init", "no_source"):
            self.m.error = (code, "C:\\Users\\someone\\private")
            d = self.get()
            self.assertEqual((d["ok"], d["error"], d["session_left"], d["week_left"]), (False, code, None, None))
            self.assertEqual((d["session_reset"], d["week_reset"], d["eta"]), (0, 0, 0))
            self.assertNotIn("private", json.dumps(d))

    def test_old_data_with_error(self):
        put(self.m, 30.0, 50.0, error=("net", "подробности 10.1.2.3"))
        d = self.get()
        self.assertEqual((d["ok"], d["error"], d["stale"], d["session_left"], d["week_left"]), (False, "net", True, 70, 50))
        self.assertNotIn("10.1.2.3", json.dumps(d))

    def test_expired_window(self):
        put(self.m, 97.0, 95.0, reset=int(time.time()) - 5)
        self.m.fc["eta"] = int(time.time()) + 60
        d = self.get()
        self.assertEqual((d["session_left"], d["session_reset"], d["eta"], d["week_left"]), (100, 0, 0, 5))

    def test_claude_without_project_names(self):
        put(self.m, 10.0, 10.0)
        now = int(time.time())
        self.assertEqual(self.get()["claude"], {"st": "idle", "sec": 0, "count": 0, "done_ago": None})
        def ev(name, t, sid="sid-Private", **k):
            self.m.claude.event({"hook_event_name": name, "session_id": sid, "cwd": "C:\\w\\" + PROJECT, **k}, now + t)
        seen = []
        def look():
            d = self.get()
            seen.append(d["claude"]["st"])
            text = json.dumps(d, ensure_ascii=False)
            for bad in (PROJECT, "sid-Private", "npm", "C:\\"):
                self.assertNotIn(bad, text)
            return d["claude"]
        ev("UserPromptSubmit", -100)
        c = look()
        self.assertTrue(99 <= c["sec"] <= 105 and c["count"] == 1, c)
        ev("PermissionRequest", -90, tool_name="Bash", tool_input={"command": "npm test"})
        look()
        ev("PostToolUse", -80, tool_name="Bash")
        ev("Stop", -20, background_tasks=[{"status": "running", "description": "npm watch"}])
        look()
        ev("Stop", -10, background_tasks=[])
        c = look()
        self.assertEqual(seen, ["work", "wait", "bg", "done"])
        self.assertTrue(9 <= c["done_ago"] <= 15, c)


class TestPhoneWeb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = fresh()
        cls.m = Monitor(cls.s, notify=lambda *a: None)
        put(cls.m, 25.0, 40.0)
        cls.srv = web.make_server(cls.m, cls.s, projects.Projects(config.DATA / "none"))
        cls.quits = []
        cls.srv.on_quit = lambda: cls.quits.append(1)     # иначе ошибка в проверке закроет сами тесты

        class Handler(web.Handler):
            """Обычный обработчик, но адрес клиента задаёт тест."""
            ip = LAN

            def setup(self):
                self.client_address = (type(self).ip, self.client_address[1])
                super().setup()
        cls.H = cls.srv.RequestHandlerClass = Handler
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.m.history.db.close()
        fresh()

    def setUp(self):
        self.api("/api/phone", {"on": False})
        self.assertFalse(self.s["phone"])

    def call(self, path, body=None, ip=LAN, host="", headers=None):
        """host: None — без заголовка, "" — правильный."""
        self.H.ip = ip
        c = http.client.HTTPConnection("127.0.0.1", config.PORT, timeout=5)
        try:
            c.putrequest("GET" if body is None else "POST", path, skip_host=True)
            if host is not None:
                c.putheader("Host", host or f"{'127.0.0.1' if ip == '127.0.0.1' else '192.168.1.5'}:{config.PORT}")
            for k, v in (headers or {}).items():
                c.putheader(k, v)
            data = None if body is None else json.dumps(body).encode()
            if data is not None:
                c.putheader("Content-Length", str(len(data)))
            c.endheaders(data)
            r = c.getresponse()
            self.head = r.headers
            return r.status, r.read()
        finally:
            c.close()

    def js(self, *a, **k):
        code, b = self.call(*a, **k)
        return code, json.loads(b)

    def api(self, path, body=None, **k):
        """Запрос панели с самого компьютера."""
        return self.js(path, body, ip="127.0.0.1", headers={"X-LimitStick": "1"} if body is not None else None, **k)

    def turn_on(self):
        code, d = self.api("/api/phone", {"on": True})
        self.assertEqual((code, d["on"], set(d)), (200, True, {"on", "url", "qr"}))
        return phone.Phone(config.Settings()).token

    def data(self, token=None, path="/m/data", headers=None, **k):
        h = dict(headers or {})
        if token is not None:
            h["X-LimitStick-Phone"] = token
        return self.js(path, headers=h, **k)

    def test_everything_closed_when_off(self):
        t = self.turn_on()
        self.assertEqual(self.data(t)[0], 200)
        self.assertEqual(self.api("/api/phone", {"on": False}), (200, {"on": False, "url": None, "qr": None}))
        self.assertEqual(self.api("/api/phone"), (200, {"on": False, "url": None, "qr": None}))
        for ip in (LAN, "127.0.0.1"):
            self.assertEqual(self.data(t, ip=ip), (403, {"error": "off"}), ip)
            for p in PAGES[:3]:          # сама страница открывается и объясняет, что делать
                self.assertEqual(self.call(p, ip=ip)[0], 200, (ip, p))
        for p in ("/m/", "/m/x"):
            self.assertIn(self.call(p)[0], (403, 404), p)

    def test_data(self):
        t = self.turn_on()
        code, d = self.data(t)
        self.assertEqual((code, set(d), set(d["claude"])), (200, KEYS, CLAUDE_KEYS))
        self.assertEqual((d["session_left"], d["week_left"]), (75, 60))
        self.assertEqual(self.data(t, headers={"Sec-Fetch-Site": "same-origin"})[0], 200)
        self.assertEqual(self.data(t, headers={"Sec-Fetch-Site": "none"})[0], 200)
        self.assertEqual(self.data(t, ip="127.0.0.1", host=f"localhost:{config.PORT}")[0], 200)
        self.assertEqual(self.head["Cache-Control"], "no-store")
        self.assertIsNone(self.head["Access-Control-Allow-Origin"])

    def test_nothing_private_in_answer(self):
        t = self.turn_on()
        self.m.stick = {"seen": int(time.time()), "ip": "192.168.1.200", "bat": 50}
        self.m.claude.event({"hook_event_name": "UserPromptSubmit", "session_id": "z", "cwd": "C:\\w\\" + PROJECT}, int(time.time()) - 5)
        try:
            self.assertIn(PROJECT, json.dumps(self.api("/api/live")[1]))     # панель его видит
            code, b = self.call("/m/data", headers={"X-LimitStick-Phone": t})
            self.assertEqual((code, json.loads(b)["claude"]["st"]), (200, "work"))
            for bad in (PROJECT, "192.168.", t, config.VERSION, "has_key", "stick", str(config.DATA)):
                self.assertNotIn(bad.encode(), b)
        finally:
            self.m.claude.event({"hook_event_name": "SessionEnd", "session_id": "z"})
            self.m.stick = {"seen": 0}

    def test_wrong_tokens(self):
        t = self.turn_on()
        for bad in (None, "", "x", t[:-1], t + "A", t.swapcase(), "ключ".encode(), b"\xff\xfe" * 11):
            self.assertEqual(self.data(bad), (403, {"error": "token"}), bad)
        self.assertEqual(self.data("x", ip="127.0.0.1"), (403, {"error": "token"}))   # и с самого компьютера

    def test_token_only_in_header(self):
        t = self.turn_on()
        for q in ("token", "t", "key", "X-LimitStick-Phone"):
            self.assertEqual(self.data(path=f"/m/data?{q}={t}"), (403, {"error": "token"}), q)
        self.assertEqual(self.data(path="/m/data?" + t), (403, {"error": "token"}))
        self.assertEqual(self.data(headers={"Cookie": "token=" + t, "Authorization": "Bearer " + t}), (403, {"error": "token"}))

    def test_reset_stops_old_token(self):
        old = self.turn_on()
        code, d = self.api("/api/phone/reset", {})
        new = phone.Phone(config.Settings()).token
        self.assertEqual((code, d["on"]), (200, True))
        self.assertNotEqual(old, new)
        if d["url"]:
            self.assertTrue(d["url"].endswith("/m#" + new))
        self.assertEqual(self.data(old), (403, {"error": "token"}))
        self.assertEqual(self.data(new)[0], 200)

    def test_foreign_requests_refused(self):
        t = self.turn_on()
        port = config.PORT
        for host in ("evil.example", f"evil.example:{port}", "192.168.1.5", "192.168.1.5:1", f"localhost.evil.example:{port}", f":{port}", None):
            self.assertEqual(self.data(t, host=host), (403, {"error": "lan"}), host)
        for ip in ("8.8.8.8", "1.1.1.1"):
            self.assertEqual(self.data(t, ip=ip), (403, {"error": "lan"}), ip)
        for h in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": f"http://192.168.1.5:{port}"},
                  {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}):
            self.assertEqual(self.data(t, headers=h)[0], 403, h)
        for p in ("/m", "/m/pip.js", "/m/icon.png"):
            self.assertEqual(self.call(p, ip="8.8.8.8")[0], 403, p)
            self.assertEqual(self.call(p, host=f"evil.example:{port}")[0], 403, p)

    def test_phone_token_opens_nothing_else(self):
        t = self.turn_on()
        h = {"X-LimitStick-Phone": t, "X-LimitStick": "1"}
        before = dict(self.s.values)
        for p in ("/", "/api/state", "/api/live", "/api/history", "/api/insights", "/api/projects", "/api/phone", "/api/settings", "/answer?id=1&d=allow&mac="):
            for host in ("", f"127.0.0.1:{config.PORT}"):       # поддельный Host не помогает
                self.assertEqual(self.call(p, headers=h, host=host)[0], 403, (p, host))
        for p, b in (("/api/settings", {"bright": 77}), ("/api/phone", {"on": False}), ("/api/phone/reset", {}), ("/api/quit", {}),
                     ("/api/key", {"key": "x"}), ("/api/key/delete", {}), ("/api/stick/message", {"text": "x"}), ("/hook", {}), ("/m/data", {}), ("/m", {})):
            for host in ("", f"127.0.0.1:{config.PORT}"):
                self.assertEqual(self.call(p, b, headers=h, host=host)[0], 403, (p, host))
        self.assertEqual((self.s.values, self.quits), (before, []))
        self.assertEqual(self.data(t)[0], 200)

    def test_setting_only_through_its_own_address(self):
        for now in (False, True):
            if now:
                self.turn_on()
            self.api("/api/settings", {"phone": not now})
            self.assertIs(self.s["phone"], now)
            self.api("/api/settings", {"phone": not now, "bright": 90})
            self.assertIs(self.s["phone"], now)
            for v in (int(not now), str(not now).lower()):
                self.assertEqual(self.call(f"/usage?set=phone:{v}")[0], 200)
                self.assertEqual(self.call(f"/usage?bat=50&set=bright:120,phone:{v}")[0], 200)
                self.assertIs(self.s["phone"], now)
        self.assertEqual(self.api("/api/settings", {"bright": 128})[0], 200)       # остальные настройки меняются как раньше

    def test_api_checks(self):
        for bad in ({"on": "yes"}, {"on": 1}, {"on": None}, {}):
            self.assertEqual(self.api("/api/phone", bad), (400, {"error": "bad_value"}), bad)
        for p, b in (("/api/phone", {"on": True}), ("/api/phone/reset", {})):
            self.assertEqual(self.call(p, b, ip="127.0.0.1")[0], 403)               # без X-LimitStick
            self.assertEqual(self.api(p, b, host="evil.example")[0], 403)
        self.assertEqual(self.api("/api/phone", host="evil.example")[0], 403)
        self.assertFalse(self.s["phone"])

    def test_pages(self):
        t = self.turn_on()
        for p, kind in (("/m", "text/html"), ("/m/pip.js", "javascript"), ("/m/icon.png", "image/png")):
            code, b = self.call(p, headers={"Sec-Fetch-Site": "none" if p == "/m" else "same-origin"})
            self.assertEqual(code, 200, p)
            self.assertIn(kind, self.head["Content-Type"])
            self.assertNotIn(t.encode(), b)
            csp = {x.split()[0]: set(x.split()[1:]) for x in self.head["Content-Security-Policy"].split(";") if x.strip()}
            self.assertEqual(csp, {"default-src": {"'none'"}, "style-src": {"'unsafe-inline'"}, "script-src": {"'unsafe-inline'", "'self'"},
                                   "connect-src": {"'self'"}, "img-src": {"'self'", "data:"}, "base-uri": {"'none'"}, "form-action": {"'none'"}}, p)
        from PIL import Image
        img = Image.open(io.BytesIO(b))
        self.assertEqual((img.format, img.size), ("PNG", (180, 180)))
        self.assertEqual(img.convert("RGBA").getextrema()[3], (255, 255))
        self.assertIn(self.call("/m/x")[0], (403, 404))

    def test_token_is_not_logged_or_shown(self):
        out = io.StringIO()
        h, root, level = logging.StreamHandler(out), logging.getLogger(), config.log.level
        root.addHandler(h)
        config.log.setLevel(logging.DEBUG)
        try:
            t = self.turn_on()
            self.data(t)
            self.data(t + "x")
            self.data(path="/m/data?token=" + t)
            state = self.call("/api/state", ip="127.0.0.1")[1] + self.call("/usage")[1]
            self.api("/api/phone/reset", {})
            new = phone.Phone(config.Settings()).token
        finally:
            root.removeHandler(h)
            config.log.setLevel(level)
        for x in (t, new):
            self.assertNotIn(x, out.getvalue())
            self.assertNotIn(x.encode(), state)


class TestLanIp(unittest.TestCase):
    def ip(self, main, names):
        s = mock.MagicMock()
        s.__enter__.return_value.getsockname.return_value = (main, 1)
        with mock.patch("phone.socket.socket", return_value=s), mock.patch("phone.socket.gethostbyname_ex", return_value=("", [], names)):
            return phone.lan_ip()

    def test_vpn_and_virtual_cards(self):
        self.assertEqual(self.ip("192.168.1.5", ["192.168.56.1", "192.168.1.5"]), "192.168.1.5")
        self.assertEqual(self.ip("198.18.0.1", ["198.18.0.1", "192.168.1.5"]), "192.168.1.5")
        self.assertEqual(self.ip("10.8.0.2", ["10.8.0.2", "192.168.1.5"]), "192.168.1.5")
        self.assertEqual(self.ip("10.0.0.5", ["192.168.80.1", "10.0.0.5"]), "10.0.0.5")
        self.assertIsNone(self.ip("127.0.0.1", ["169.254.3.3", "8.8.8.8"]))


class TestLanGuards(unittest.TestCase):
    def test_browser_is_not_a_stick(self):
        """Чужой сайт не должен менять настройки стика картинкой с адресом /usage?set=."""
        def device(ip=LAN, **headers):
            h = web.Handler.__new__(web.Handler)
            h.client_address, h.headers = (ip, 5), {"Host": f"192.168.1.2:{config.PORT}", **headers}
            return h._device()
        self.assertTrue(device(**{"User-Agent": "ESP32HTTPClient"}))
        self.assertTrue(device())
        self.assertFalse(device(**{"User-Agent": "Mozilla/5.0 (iPhone)"}))
        self.assertTrue(device("127.0.0.1", **{"User-Agent": "Mozilla/5.0", "Sec-Fetch-Site": "none"}))
        self.assertFalse(device("127.0.0.1", **{"User-Agent": "Mozilla/5.0", "Sec-Fetch-Site": "cross-site"}))
        self.assertFalse(device(Referer="http://example.com/"))

    def test_one_device_cannot_take_all_threads(self):
        srv = web.Server(("127.0.0.1", 0), web.Handler)
        self.addCleanup(srv.server_close)
        srv.shutdown_request = closed = mock.Mock()
        with mock.patch("web.ThreadingHTTPServer.process_request") as run:
            for _ in range(srv.IP_MAX + 3):
                srv.process_request("s", (LAN, 5))
            self.assertEqual((run.call_count, closed.call_count), (srv.IP_MAX, 3))
            srv.process_request("s", ("192.168.1.78", 5))          # другое устройство не страдает
            for _ in range(100):
                srv.process_request("s", ("127.0.0.1", 5))         # свой компьютер не ограничен
            self.assertEqual(closed.call_count, 3)
        with mock.patch("web.ThreadingHTTPServer.process_request_thread"):
            for _ in range(srv.IP_MAX):
                srv.process_request_thread("s", (LAN, 5))
            srv.process_request_thread("s", ("192.168.1.78", 5))
            srv.process_request_thread("s", ("127.0.0.1", 5))
        self.assertEqual(srv.busy.total(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
