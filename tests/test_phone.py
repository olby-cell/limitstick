"""Страница для телефона. Запуск: py tests\\test_phone.py — без интернета, стика и настоящего ключа."""
import hashlib
import hmac
import http.client
import io
import json
import logging
import os
import re
import secrets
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
        "warn1", "warn2", "week1", "week2", "pip_set", "party_sec", "claude", "service", "win", "gpt", "pip_svc", "graph_svc"}
CLAUDE_KEYS = {"st", "svc", "sec", "count", "done_ago"}
INFO = {"on", "url", "qr", "control", "approve"}
APP = Path(config.__file__).parent
FILES = ("/m", "/m/pip.js", "/m/icon.png", *(f"/m/{n}.js" for n in ("net", "ui", "charts", "projects", "pc", "stick", "settings")))
READ = ("home", "live", "history", "insights", "projects", "stick", "settings")
ALLOWED = config.STICK_KEYS | {"notify", "warn1", "warn2", "week1", "week2", "warn_forecast", "done_min", "quiet_from", "quiet_to"}


def fresh():
    """Настройка выключена, ключа ещё не было."""
    BIN.unlink(missing_ok=True)
    s = config.Settings()
    s.update({"phone": False, "phone_control": True, "lang": "ru"})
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
        self.assertFalse({"phone", "phone_control", "phone_approve"} & config.STICK_KEYS)
        self.assertFalse(self.p.on)
        self.assertEqual(self.p.info(), {"on": False, "url": None, "qr": None, "control": True, "approve": False})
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
        self.assertEqual((set(i), i["on"]), (INFO, True))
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
        self.assertEqual(self.get()["claude"], {"st": "idle", "svc": "claude", "sec": 0, "count": 0, "done_ago": None})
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


def hm(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()


class Client:
    """Телефон из теста. Шифрование написано по описанию канала отдельно от app/, чтобы проверять сервер, а не его же код."""
    def __init__(self, token):
        self.kc, self.ks = hm(token.encode(), b"phone-c2s"), hm(token.encode(), b"phone-s2c")

    @staticmethod
    def xor(key, rid, data):
        stream = b"".join(hm(key, b"enc" + rid + n.to_bytes(4, "big")) for n in range(len(data) // 32 + 1))
        return bytes(x ^ y for x, y in zip(data, stream))

    def seal(self, inner, rid=None):
        rid = rid or secrets.token_bytes(16)
        box = self.xor(self.kc, rid, inner if isinstance(inner, bytes) else json.dumps(inner, ensure_ascii=False).encode())
        return {"id": rid.hex(), "box": box.hex(), "mac": hm(self.kc, b"req" + rid + box).hex()}

    def request(self, op, a=None, t=None, rid=None):
        return self.seal({"op": op, "t": int(time.time()) if t is None else t, "a": {} if a is None else a}, rid)

    def open(self, req, raw):
        d = json.loads(raw)
        rid, box = bytes.fromhex(req["id"]), bytes.fromhex(d["box"])
        if set(d) != {"box", "mac"} or not hmac.compare_digest(hm(self.ks, b"res" + rid + box).hex(), d["mac"]):
            raise AssertionError("неверная подпись ответа")
        return json.loads(self.xor(self.ks, rid, box))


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
        self.api("/api/phone", {"on": False, "control": True, "approve": False})
        self.assertEqual((self.s["phone"], self.s["phone_control"]), (False, True))

    def call(self, path, body=None, ip=LAN, host="", headers=None):
        """host: None — без заголовка, "" — правильный. body: словарь или готовые байты."""
        self.H.ip = ip
        c = http.client.HTTPConnection("127.0.0.1", config.PORT, timeout=5)
        try:
            c.putrequest("GET" if body is None else "POST", path, skip_host=True)
            if host is not None:
                c.putheader("Host", host or f"{'127.0.0.1' if ip == '127.0.0.1' else '192.168.1.5'}:{config.PORT}")
            for k, v in (headers or {}).items():
                c.putheader(k, v)
            data = body if body is None or isinstance(body, bytes) else json.dumps(body).encode()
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

    def turn_on(self, **more):
        code, d = self.api("/api/phone", {"on": True, **more})
        self.assertEqual((code, d["on"], set(d)), (200, True, INFO))
        self.token = phone.Phone(config.Settings()).token
        self.c = Client(self.token)
        return self.token

    def send(self, req, headers=None, **k):
        """Готовый запрос канала -> (код, сырой ответ). Заодно: ключа нет ни в запросе, ни в ответе."""
        code, raw = self.call("/m/api", req, headers={"Content-Type": "application/json", **(headers or {})}, **k)
        for x in (self.token, self.token.encode().hex()):
            self.assertNotIn(x, req.decode("latin-1") if isinstance(req, bytes) else json.dumps(req))
            self.assertNotIn(x.encode(), raw + str(self.head).encode())
        return code, raw

    def refused(self, req, **k):
        """Отказ до расшифровки: (код, ошибка)."""
        code, raw = self.send(req, **k)
        d = json.loads(raw)
        self.assertEqual(set(d), {"error"})
        return code, d["error"]

    def full(self, op, a=None, t=None, rid=None, **k):
        """Полный расшифрованный ответ."""
        req = self.c.request(op, a, t, rid)
        code, raw = self.send(req, **k)
        self.assertEqual(code, 200, (op, raw[:200]))
        d = self.c.open(req, raw)
        self.assertLess(abs(d["now"] - time.time()), 5)
        self.assertEqual(set(d) - {"field"}, {"ok", "now", "d"} if d["ok"] else {"ok", "now", "error"})
        return d

    def op(self, op, a=None, **k):
        d = self.full(op, a, **k)
        self.assertTrue(d["ok"], (op, d))
        return d["d"]

    def err(self, op, a=None, **k):
        d = self.full(op, a, **k)
        self.assertFalse(d["ok"], (op, d))
        return d["error"]

    # ---------- канал ----------
    def test_everything_closed_when_off(self):
        self.turn_on()
        self.op("home")
        off = {"on": False, "url": None, "qr": None, "control": True, "approve": False}
        self.assertEqual(self.api("/api/phone", {"on": False}), (200, off))
        self.assertEqual(self.api("/api/phone"), (200, off))
        ping = self.m.ping
        for ip in (LAN, "127.0.0.1"):
            for name in ("home", "ping"):
                self.assertEqual(self.refused(self.c.request(name), ip=ip), (403, "off"), ip)
            for p in FILES:          # сама страница открывается и объясняет, что делать
                self.assertEqual(self.call(p, ip=ip)[0], 200, (ip, p))
        self.assertEqual(self.m.ping, ping)

    def test_answer_is_sealed(self):
        self.turn_on()
        req = self.c.request("home")
        code, raw = self.send(req)
        self.assertEqual((code, set(json.loads(raw))), (200, {"box", "mac"}))
        self.assertIn("application/json", self.head["Content-Type"])
        self.assertEqual(self.head["Cache-Control"], "no-store")
        self.assertIsNone(self.head["Access-Control-Allow-Origin"])
        self.assertTrue(self.c.open(req, raw)["ok"])
        with self.assertRaises(AssertionError):          # ответ на другой запрос не подходит
            self.c.open(self.c.request("home"), raw)
        self.assertEqual(self.refused({"id": req["id"], **json.loads(raw)}), (403, "token"))    # ответ нельзя отправить как запрос

    def test_bad_mac_and_form(self):
        self.turn_on()
        ping, good = self.m.ping, lambda: self.c.request("ping")
        flip = lambda h: h[:-1] + ("0" if h[-1] != "0" else "1")
        bad = [{**good(), k: flip(good()[k])} for k in ("id", "box", "mac")]
        for k in ("id", "box", "mac"):
            bad += [{**good(), k: v} for v in ("", "zz" * 16, "abc", "ключ", None, 5, [], {}, True)]
            bad.append({x: v for x, v in good().items() if x != k})
        bad += [{}, {**good(), "mac": good()["mac"][:32]}, Client("x" * 22).request("ping"), Client(self.token.swapcase()).request("ping"),
                self.c.seal({"op": "ping", "t": int(time.time()), "a": {}}, b"\1" * 8), self.c.seal({"op": "ping", "t": int(time.time()), "a": {}}, b"\1" * 32)]
        for r in bad:
            self.assertEqual(self.refused(r), (403, "token"), r)
        self.assertEqual(self.refused(Client("x" * 22).request("ping"), ip="127.0.0.1"), (403, "token"))    # и с самого компьютера
        self.assertEqual(self.m.ping, ping)

    def test_bad_request(self):
        self.turn_on()
        for b in (b"", b"{", b"[]", b"1", b"null", b'"x"', b"\xff\xfe", b"[" * 5000):
            code, raw = self.send(b)
            self.assertIn((code, json.loads(raw)["error"]), {(400, "bad_request"), (403, "token")}, b[:20])
        for kind in ("text/plain", "application/x-www-form-urlencoded"):      # так умеет отправлять и обычная форма с чужого сайта
            self.assertEqual(self.refused(self.c.request("ping"), headers={"Content-Type": kind}), (400, "bad_request"), kind)
        msg = dict(self.m.msg)
        try:
            self.assertEqual(self.refused(self.c.request("message", {"text": "x", "pad": "y" * 8200})), (400, "bad_request"))
        except ConnectionError:      # сервер закрыл соединение, не дочитав тело
            pass
        self.assertEqual(self.m.msg, msg)

    def test_bad_inside(self):
        """Подпись верна, а внутри не то: понятный отказ, а не оборванное соединение."""
        self.turn_on()
        now = int(time.time())
        before, ping = dict(self.s.values), self.m.ping
        for inner in (b"", b"{", b"\xff", b"[]", b"1", b"null", b"[" * 3000, {}, {"op": "ping"}, {"op": "ping", "t": "x", "a": {}}, {"op": "ping", "t": None, "a": {}},
                      b'{"op":"ping","t":NaN,"a":{}}', b'{"op":"ping","t":Infinity,"a":{}}', b'{"op":"ping","t":1e999,"a":{}}',
                      {"t": now, "a": {}}, {"op": ["ping"], "t": now, "a": {}}, {"op": {}, "t": now, "a": {}}, {"op": None, "t": now, "a": {}},
                      {"op": "set", "t": now, "a": []}, {"op": "set", "t": now, "a": None}, {"op": "set", "t": now, "a": {"changes": [1]}}, {"op": "set", "t": now, "a": {}},
                      {"op": "message", "t": now, "a": "x"}, {"op": "test", "t": now, "a": {"ev": []}}):
            req = self.c.seal(inner)
            code, raw = self.send(req)
            if code == 200:
                self.assertFalse(self.c.open(req, raw)["ok"], inner)
            else:
                self.assertIn(code, (400, 403), inner)
        self.assertEqual((self.s.values, self.m.ping), (before, ping))

    def test_replay(self):
        self.turn_on()
        ping, req = self.m.ping, self.c.request("ping")
        self.assertTrue(self.c.open(req, self.send(req)[1])["ok"])
        for r in (req, {**req, "id": req["id"].upper()}):
            code, raw = self.send(r)
            if code == 200:
                self.assertEqual(self.c.open(r, raw)["error"], "replay")
            else:
                self.assertEqual((r is req, code), (False, 403))
        self.assertEqual(self.m.ping, ping + 1)
        self.op("ping")
        rid = bytes.fromhex(req["id"])                    # тот же номер с другим содержимым
        self.assertEqual(self.err("message", {"text": "x"}, rid=rid), "replay")
        self.assertEqual(self.m.ping, ping + 2)

    def test_replay_reveals_nothing(self):
        """Поток шифра у ответа «повтор» тот же, что у первого, а текст угадывается. Узнать по нему можно только пробелы."""
        self.turn_on()
        for name in ("home", "projects"):
            req = self.c.request(name)
            first, again = self.send(req)[1], self.send(req)[1]
            a, b = (bytes.fromhex(json.loads(x)["box"]) for x in (first, again))
            guess = self.c.xor(self.c.ks, bytes.fromhex(req["id"]), b)
            self.assertEqual(json.loads(guess)["error"], "replay")
            seen = bytes(x ^ y ^ z for x, y, z in zip(a, b, guess))
            self.assertEqual(seen.strip(), b"", name)

    def test_replay_at_the_same_moment(self):
        self.turn_on()
        ping, req, out = self.m.ping, self.c.request("ping"), []
        ts = [threading.Thread(target=lambda: out.append(self.c.open(req, self.send(req)[1]))) for _ in range(6)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual((len(out), sum(d["ok"] for d in out), self.m.ping), (6, 1, ping + 1))

    def test_answer_from_phone(self):
        """Работает и без стика, но только после отдельного разрешения в панели."""
        self.turn_on(approve=False)
        a, hook = self.m.approvals, {"hook_event_name": "PermissionRequest", "session_id": "ph", "cwd": "C:/w/shop"}
        self.assertEqual((self.err("asks"), self.err("answer", {"id": "0" * 32, "d": "allow"}), self.op("home")["approve"]), ("readonly", "readonly", False))
        self.assertIsNone(a.handle({**hook, "tool_name": "Bash", "tool_input": {"command": "x"}}, None))
        self.turn_on(approve=True)
        self.addCleanup(lambda: self.api("/api/phone", {"approve": False}))
        self.assertEqual((self.op("home")["approve"], self.op("asks")), (True, {"items": []}))
        def ask(tool="Bash", **inp):
            out = []
            th = threading.Thread(target=lambda: out.append(a.handle({**hook, "tool_name": tool, "tool_input": inp}, None)))
            th.start()
            for _ in range(100):
                items = self.op("asks")["items"]
                if items:
                    return th, out, items[0]
                time.sleep(0.02)
        self.m.claude.idle, old = lambda: 9999, self.m.claude.idle
        try:
            with mock.patch("approvals._closed", return_value=False):
                for d in ("allow", "deny"):
                    th, out, i = ask(command="npm test \u202e" + "y" * 900)
                    self.assertEqual((i["allow"], i["info"], i["project"]), (True, False, "shop"))
                    self.assertIn("\ufffd", i["text"])                       # скрытый знак виден
                    self.assertEqual(self.err("answer", {"id": i["id"], "d": "yes"}), "bad_value")
                    self.assertEqual(self.err("answer", {"id": "0" * 32, "d": d}), "gone")
                    self.op("answer", {"id": i["id"], "d": d})
                    th.join(5)
                    self.assertEqual(out[0]["hookSpecificOutput"]["decision"]["behavior"], d)
                    self.assertEqual(self.err("answer", {"id": i["id"], "d": d}), "gone")
                th, out, i = ask(command="z" * 13000)                        # не поместилось: только запретить
                self.assertEqual((i["allow"], self.err("answer", {"id": i["id"], "d": "allow"})), (False, "gone"))
                self.op("answer", {"id": i["id"], "d": "deny"})
                th.join(5)
        finally:
            self.m.claude.idle = old
        a.phone_seen = 0                                                      # страница закрыта: терминал не ждёт
        self.assertIsNone(a.handle({**hook, "tool_name": "Bash", "tool_input": {"command": "x"}}, None))
        self.assertEqual(self.api("/api/settings", {"phone_approve": True})[0], 400)
        self.assertEqual(self.err("set", {"changes": {"phone_approve": True}}), "bad_value")

    def test_old_time(self):
        self.turn_on()
        ping, now = self.m.ping, int(time.time())
        for t in (0, now - 3600, now - 50, now + 50, now + 86400, -1):
            self.assertEqual(self.err("ping", t=t), "time", t)
        self.assertEqual(self.m.ping, ping)
        web.Handler.phone.started = now - 60
        for t in (now - 35, now + 35):
            self.op("ping", t=t)
        self.assertEqual(self.m.ping, ping + 2)

    def test_request_from_before_restart(self):
        """Номера запросов живут в памяти, поэтому отправленное до запуска программы не выполняем."""
        self.turn_on()
        ping, web.Handler.phone.started = self.m.ping, int(time.time())
        self.assertEqual(self.err("ping", t=int(time.time()) - 5), "time")
        self.assertEqual(self.m.ping, ping)

    def test_reset_stops_old_token(self):
        old = self.turn_on()
        code, d = self.api("/api/phone/reset", {})
        new = phone.Phone(config.Settings()).token
        self.assertEqual((code, d["on"]), (200, True))
        self.assertNotEqual(old, new)
        if d["url"]:
            self.assertTrue(d["url"].endswith("/m#" + new))
        self.assertEqual(self.refused(self.c.request("home")), (403, "token"))
        self.token, self.c = new, Client(new)
        self.op("home")

    def test_foreign_requests_refused(self):
        self.turn_on()
        port, ping = config.PORT, self.m.ping
        get = lambda **k: self.refused(self.c.request("ping"), **k)
        for host in ("evil.example", f"evil.example:{port}", "192.168.1.5", "192.168.1.5:1", f"localhost.evil.example:{port}", f":{port}", None):
            self.assertEqual(get(host=host), (403, "lan"), host)
            self.assertEqual(get(host=host, headers={"Origin": f"http://{host}"}), (403, "lan"), host)
        for ip in ("8.8.8.8", "1.1.1.1"):
            self.assertEqual(get(ip=ip), (403, "lan"), ip)
        for o in ("https://evil.example", "null", "", f"https://192.168.1.5:{port}", "http://192.168.1.5", f"http://192.168.1.6:{port}", f"http://192.168.1.5:{port}.evil.example"):
            self.assertEqual(get(headers={"Origin": o}), (403, "lan"), o)
        self.assertEqual(self.m.ping, ping)
        self.op("ping", headers={"Origin": f"http://192.168.1.5:{port}"})
        self.op("ping", ip="127.0.0.1", host=f"localhost:{port}", headers={"Origin": f"http://localhost:{port}"})
        for p in FILES:
            self.assertEqual(self.call(p, ip="8.8.8.8")[0], 403, p)
            self.assertEqual(self.call(p, host=f"evil.example:{port}")[0], 403, p)

    def test_key_itself_opens_nothing(self):
        """Старый способ с ключом в заголовке или адресе больше не работает."""
        t = self.turn_on()
        h = {"X-LimitStick-Phone": t, "X-LimitStick": "1", "Authorization": "Bearer " + t, "Cookie": "token=" + t}
        before = dict(self.s.values)
        self.assertEqual(self.call("/m/data", headers=h)[0], 404)
        self.assertIn(self.call("/m/api", headers=h)[0], (403, 404, 405))
        self.assertEqual(self.js("/m/api?token=" + t, {"op": "ping", "t": int(time.time()), "a": {}, "token": t}, headers={**h, "Content-Type": "application/json"}), (403, {"error": "token"}))
        for p in ("/", "/api/state", "/api/live", "/api/history", "/api/insights", "/api/projects", "/api/phone", "/api/settings", "/answer?id=1&d=allow&mac="):
            for host in ("", f"127.0.0.1:{config.PORT}"):       # поддельный Host не помогает
                self.assertEqual(self.call(p, headers=h, host=host)[0], 403, (p, host))
        for p, b in (("/api/settings", {"bright": 77}), ("/api/phone", {"on": False}), ("/api/phone", {"control": True, "approve": False}), ("/api/phone/reset", {}), ("/api/quit", {}),
                     ("/api/key", {"key": "x"}), ("/api/key/delete", {}), ("/api/stick/message", {"text": "x"}), ("/hook", {}), ("/m/data", {}), ("/m", {}), ("/m/net.js", {})):
            for host in ("", f"127.0.0.1:{config.PORT}"):
                self.assertIn(self.call(p, b, headers=h, host=host)[0], (403, 404) if p.startswith("/m") else (403,), (p, host))
        self.assertEqual((self.s.values, self.quits), (before, []))
        self.op("home")

    # ---------- чтение ----------
    def test_home(self):
        self.turn_on()
        d = self.op("home")
        self.assertEqual((set(d), set(d["claude"])), (KEYS | {"control", "approve", "forecast", "source"}, CLAUDE_KEYS | {"project"}))
        self.assertEqual((d["session_left"], d["week_left"], d["control"], d["source"]), (75, 60, True, "key"))
        self.assertEqual(set(d["forecast"]), {"rate", "proj", "safe_rate", "week_proj", "week_pace"})
        self.assertTrue(all(v is None or type(v) in (int, float) for v in d["forecast"].values()), d["forecast"])

    def test_live_and_stick(self):
        self.turn_on()
        d = self.op("live")
        self.assertEqual((set(d), set(d["claude"])), ({"pc", "claude"}, CLAUDE_KEYS | {"project"}))
        self.assertEqual(set(d["pc"]), {"cpu", "ram", "ram_used", "ram_total", "gpu", "gpu_temp", "vram_used", "vram_total"})
        keys = {"online", "seen", "bat", "chg", "rssi", "fw", "screen"}
        old = self.m.stick
        try:
            self.m.stick = {"seen": 0}
            d = self.op("stick")
            self.assertEqual((set(d), d["online"], d["seen"], d["bat"], d["rssi"]), (keys, False, 0, None, None))
            self.m.stick = {"seen": int(time.time()), "ip": "192.168.1.200", "bat": 50, "chg": True, "rssi": -60, "fw": "4.0", "screen": "pip"}
            d = self.op("stick")
            self.assertEqual((set(d), d["online"], d["bat"], d["chg"], d["rssi"], d["fw"], d["screen"]), (keys, True, 50, True, -60, "4.0", "pip"))
            self.assertNotIn("192.168.", json.dumps(d))
        finally:
            self.m.stick = old

    def test_history_insights_projects(self):
        self.turn_on()
        now = int(time.time())
        rows = [(now - i * 60, 10.0 + i % 50, now + 3600, 20.0, now + 86400) for i in range(1, 1200)]
        self.m.history.add_many(rows)
        try:
            for r in ("5h", "24h", "7d", "30d"):
                p = self.op("history", {"range": r})["points"]
                self.assertTrue(0 < len(p) <= 200 and all(len(x) == 3 for x in p), (r, len(p)))
                self.assertEqual(p, sorted(p), r)
            self.assertGreaterEqual(self.op("history", {"range": "5h"})["points"][0][0], now - 5 * 3600 - 120)
            for r in ("1y", "", None, 5, [], {}):
                d = self.full("history", {"range": r})
                self.assertTrue(len(d["d"]["points"]) <= 200 if d["ok"] else d["error"] == "bad_value", (r, d["ok"]))
            self.assertEqual(set(self.op("insights")), {"days", "heat", "hits", "since"})
        finally:
            with self.m.history.lock, self.m.history.db:
                self.m.history.db.execute("DELETE FROM samples")
        d = self.op("projects")
        self.assertEqual((set(d), set(d["week"]), set(d["today"]), set(d["all"])), ({"week", "today", "all", "since"}, *[{"projects", "models", "total"}] * 3))

    def test_settings(self):
        self.turn_on()
        d = self.op("settings")
        self.assertEqual((set(d), set(d["values"]), set(d["rules"])), ({"values", "rules"}, ALLOWED, ALLOWED))
        for k, rule in d["rules"].items():
            want = config.SCHEMA[k][1]
            self.assertEqual(rule, "bool" if want is bool else list(want), k)
            self.assertEqual(d["values"][k], self.s[k], k)

    def test_project_name_is_never_readable(self):
        self.turn_on()
        self.m.stick = {"seen": int(time.time()), "ip": "192.168.1.200", "bat": 50}
        self.m.claude.event({"hook_event_name": "UserPromptSubmit", "session_id": "sid-Private", "cwd": "C:\\w\\" + PROJECT}, int(time.time()) - 5)
        week = {"projects": [[PROJECT, 5, 6]], "models": []}
        try:
            with mock.patch.object(web.Handler.projects, "summary", return_value={"week": week, "today": week}):
                for name in READ:
                    req = self.c.request(name, {"range": "24h"} if name == "history" else {})
                    code, raw = self.send(req)
                    d = self.c.open(req, raw)
                    self.assertTrue(code == 200 and d["ok"], (name, d))
                    text = json.dumps(d, ensure_ascii=False)
                    self.assertEqual(PROJECT in text, name in ("home", "live", "projects"), name)
                    for bad in ("sid-Private", "192.168.", self.token, "C:\\\\", "has_key", "sk-ant", str(config.DATA).replace("\\", "\\\\")):
                        self.assertNotIn(bad, text, name)
                    for bad in (PROJECT, PROJECT.encode().hex(), "session_left", "claude", "project"):
                        self.assertNotIn(bad.encode(), raw, name)
                    self.assertNotIn(PROJECT, str(self.head))
        finally:
            self.m.claude.event({"hook_event_name": "SessionEnd", "session_id": "sid-Private"})
            self.m.stick = {"seen": 0}

    # ---------- действия ----------
    def test_actions(self):
        self.turn_on()
        with mock.patch.object(self.m, "refresh") as r:
            self.op("refresh")
        r.assert_called_once_with()
        ping = self.m.ping
        self.op("ping")
        self.assertEqual(self.m.ping, ping + 1)
        n = self.m.msg["id"]
        self.op("message", {"text": "  Чай   готов \n"})
        self.assertEqual(self.m.msg, {"id": n + 1, "text": "Чай готов"})
        for text in ("", "   ", None):
            self.err("message", {"text": text})
        self.err("message", {})
        self.assertEqual(self.m.msg["id"], n + 1)
        self.full("message", {"text": "я" * 81})
        self.assertLessEqual(len(self.m.msg["text"]), 80)
        for ev in ("wait", "done", "limit", "uac", "bg"):
            n = self.m.test["id"]
            self.op("test", {"ev": ev})
            self.assertEqual(self.m.test, {"id": n + 1, "ev": ev})
        for ev in ("x", "", None, 1, ["wait"]):
            self.assertEqual(self.err("test", {"ev": ev}), "bad_value", ev)
        self.assertEqual(self.m.test, {"id": n + 1, "ev": "bg"})

    def test_set(self):
        self.turn_on()
        self.addCleanup(self.s.update, {"bright": 128, "warn1": 20, "warn2": 10, "wait_sound": "double"})
        d = self.op("set", {"changes": {"bright": 77, "warn1": 33, "wait_sound": "squeak"}})
        self.assertEqual((set(d), set(d["values"])), ({"values"}, ALLOWED))
        for v in (d["values"], self.s, config.Settings()):
            self.assertEqual((v["bright"], v["warn1"], v["wait_sound"]), (77, 33, "squeak"))
        before = dict(self.s.values)
        for k, v in (("bright", 9999), ("bright", "77"), ("bright", True), ("sound", 1), ("wait_sound", "x"), ("warn2", 50), ("bright", None), ("wait_sound", [])):
            d = self.full("set", {"changes": {"volume": 10, k: v}})
            self.assertEqual((d["ok"], d.get("error"), d.get("field")), (False, "bad_value", k), (k, v))
        self.assertEqual(self.s.values, before)

    def test_forbidden_keys(self):
        self.turn_on()
        before = dict(self.s.values)
        closed = set(config.SCHEMA) - ALLOWED
        self.assertTrue({"phone", "phone_control", "source", "hooks", "approve", "approve_quick", "check_updates"} <= closed)
        for k in sorted(closed) + ["token", "key", "__class__", ""]:
            v = before.get(k)
            v = (not v) if isinstance(v, bool) else "key" if k == "source" else 1
            d = self.full("set", {"changes": {"bright": 99, k: v}})
            self.assertEqual((d["ok"], d.get("error"), d.get("field")), (False, "bad_value", k), k)
        self.assertEqual(self.s.values, before)

    def test_forbidden_ops(self):
        self.turn_on()
        before = dict(self.s.values)
        for name in ("key", "set_key", "key/delete", "quit", "pair", "unpair", "stick/pair", "approve", "hooks", "autostart", "update", "update/install",
                     "stick/update", "phone", "phone/reset", "reset", "source", "state", "", "Home", "home ", "_send", "__init__", "/api/quit"):
            self.assertEqual(self.err(name), "bad_op", name)
        self.assertEqual((self.s.values, self.quits), (before, []))

    def test_readonly(self):
        self.turn_on(control=False)
        before, state = dict(self.s.values), (self.m.ping, dict(self.m.msg), dict(self.m.test))
        with mock.patch.object(self.m, "refresh") as r:
            for name, a in (("refresh", {}), ("ping", {}), ("message", {"text": "x"}), ("test", {"ev": "wait"}), ("set", {"changes": {"bright": 99}}),
                            ("set", {"changes": {"phone_control": True}})):
                self.assertEqual(self.err(name, a), "readonly", name)
        r.assert_not_called()
        self.assertEqual((self.s.values, (self.m.ping, self.m.msg, self.m.test)), (before, state))
        for name in READ:
            self.op(name, {"range": "5h"} if name == "history" else {})
        self.assertIs(self.op("home")["control"], False)
        self.assertEqual(self.err("quit"), "bad_op")
        self.api("/api/phone", {"control": True, "approve": False})
        self.assertIs(self.op("home")["control"], True)
        self.op("ping")

    # ---------- настройка на компьютере ----------
    def test_setting_only_through_its_own_address(self):
        """phone и phone_control меняет только /api/phone: не общие настройки, не стик и не сам телефон."""
        self.assertEqual(config.SCHEMA["phone_control"], (True, bool))
        for on, control in ((False, True), (True, True), (True, False), (False, False)):
            self.api("/api/phone", {"on": on, "control": control})
            now = lambda: (self.s["phone"], self.s["phone_control"])
            for k, v in (("phone", on), ("phone_control", control)):
                self.assertEqual(self.api("/api/settings", {k: not v})[0], 400, k)
                self.assertEqual(self.api("/api/settings", {k: not v, "bright": 90})[0], 400, k)
                for x in (int(not v), str(not v).lower()):
                    self.assertEqual(self.call(f"/usage?set={k}:{x}")[0], 200)
                    self.assertEqual(self.call(f"/usage?bat=50&set=bright:120,{k}:{x}")[0], 200)
                if on:
                    self.token = phone.Phone(config.Settings()).token
                    self.c = Client(self.token)
                    self.err("set", {"changes": {k: not v}})
                self.assertEqual(now(), (on, control))
        self.assertEqual(self.api("/api/settings", {"bright": 128})[0], 200)       # остальные настройки меняются как раньше

    def test_api_checks(self):
        for bad in ({"on": "yes"}, {"on": 1}, {"on": None}, {}, {"control": "no"}, {"control": 0}, {"control": None}, {"on": True, "control": 1}, {"on": 1, "control": False, "approve": False}):
            self.assertEqual(self.api("/api/phone", bad), (400, {"error": "bad_value"}), bad)
            self.assertEqual((self.s["phone"], self.s["phone_control"]), (False, True), bad)
        for p, b in (("/api/phone", {"on": True}), ("/api/phone", {"control": False, "approve": False}), ("/api/phone/reset", {})):
            self.assertEqual(self.call(p, b, ip="127.0.0.1")[0], 403)               # без X-LimitStick
            self.assertEqual(self.api(p, b, host="evil.example")[0], 403)
        self.assertEqual(self.api("/api/phone", host="evil.example")[0], 403)
        self.assertEqual((self.s["phone"], self.s["phone_control"]), (False, True))
        for v in (False, True):
            code, d = self.api("/api/phone", {"control": v})        # сам переключатель страницу не включает
            self.assertEqual((code, d["on"], d["control"], self.api("/api/phone")[1]["control"]), (200, False, v, v))

    # ---------- файлы ----------
    def test_pages(self):
        t = self.turn_on()
        for p in FILES:
            kind = "text/html" if p == "/m" else "javascript" if p.endswith(".js") else "image/png"
            code, b = self.call(p, headers={"Sec-Fetch-Site": "none" if p == "/m" else "same-origin"})
            self.assertEqual(code, 200, p)
            self.assertIn(kind, self.head["Content-Type"])
            self.assertNotIn(t.encode(), b)
            csp = {x.split()[0]: set(x.split()[1:]) for x in self.head["Content-Security-Policy"].split(";") if x.strip()}
            self.assertEqual(csp, {"default-src": {"'none'"}, "style-src": {"'unsafe-inline'"}, "script-src": {"'unsafe-inline'", "'self'"},
                                   "connect-src": {"'self'"}, "img-src": {"'self'", "data:"}, "base-uri": {"'none'"}, "form-action": {"'none'"}}, p)
            if p == "/m/icon.png":
                from PIL import Image
                img = Image.open(io.BytesIO(b))
                self.assertEqual((img.format, img.size), ("PNG", (180, 180)))
                self.assertEqual(img.convert("RGBA").getextrema()[3], (255, 255))
            elif p.startswith("/m/") and p != "/m/pip.js":
                self.assertEqual(b, (APP / p[1:]).read_bytes(), p)

    def test_no_other_files(self):
        self.turn_on()
        for p in ("/m/", "/m/x", "/m/x.js", "/m/data", "/m/net", "/m/net.JS", "/m/net.js/", "/m//net.js", "/m/net.js.map", "/m/net.js%00", "/m/net.js::$DATA", "/m/net.js.",
                  "/m/.js", "/m/phone.html", "/m/panel.html", "/m/web.py", "/m/config.js", "/m/phone.bin", "/m/m/net.js", "/m/../web.py", "/m/../m/net.js", "/m/..%2fweb.py",
                  "/m/%2e%2e/web.py", "/m/..\\web.py", "/m/..%5cweb.py", "/m/../../README.md", "/m/C:/Windows/win.ini", "/m/%2fnet.js", "/m/n%65t.js", "/mx", "/m.html"):
            code, b = self.call(p)
            self.assertIn(code, (403, 404), p)
            self.assertEqual(set(json.loads(b)), {"error"}, p)

    def test_token_is_not_logged_or_shown(self):
        out = io.StringIO()
        h, root, level = logging.StreamHandler(out), logging.getLogger(), config.log.level
        root.addHandler(h)
        config.log.setLevel(logging.DEBUG)
        try:
            t = self.turn_on()
            for name in (*READ, "ping", "quit"):
                self.full(name)
            self.full("set", {"changes": {"phone": False}})
            self.full("ping", t=0)
            self.send({**self.c.request("home"), "mac": "0" * 64})
            self.send(b"{")
            self.call("/m/data?token=" + t, headers={"X-LimitStick-Phone": t})
            self.call("/m/api", {"token": t})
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
