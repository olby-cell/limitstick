"""Запуск: py tests\\test_app.py — без интернета, стика и настоящего ключа."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(LIMITSTICK_DATA=TMP.name, LIMITSTICK_PORT="8791", LIMITSTICK_DISCOVERY_PORT="8792")
os.environ.pop("LIMITSTICK_DEMO", None)
sys.path.insert(0, str(Path(__file__).parents[1] / "app"))

import config  # noqa: E402
import history  # noqa: E402
import projects  # noqa: E402
import source  # noqa: E402
import web  # noqa: E402
from monitor import Monitor  # noqa: E402

NOW = int(time.time())


def cur(used, reset, week=30.0, wreset=NOW + 3 * 86400, ts=NOW):
    return {"session_used": used, "session_reset": reset, "week_used": week, "week_reset": wreset, "ts": ts}


class Fake:
    name = "key"

    def __init__(self):
        self.next = None

    def fetch(self):
        if isinstance(self.next, Exception):
            raise self.next
        return self.next


class TestForecast(unittest.TestCase):
    def test_runs_out(self):
        reset = NOW + 2 * 3600
        rows = [(NOW - 1800, 40, reset, 10, 0), (NOW, 60, reset, 10, 0)]
        f = history.forecast(rows, cur(60, reset), NOW)
        self.assertEqual(f["rate"], 40.0)
        self.assertEqual(f["eta"], NOW + 3600)
        self.assertEqual(f["proj"], 100)
        self.assertEqual(f["safe_rate"], 20.0)

    def test_enough_and_too_little_data(self):
        reset = NOW + 3600
        f = history.forecast([(NOW - 1800, 10, reset, 0, 0)], cur(15, reset), NOW)
        self.assertEqual((f["eta"], f["proj"]), (0, 25))
        f = history.forecast([(NOW - 60, 10, reset, 0, 0)], cur(15, reset), NOW)
        self.assertIsNone(f["rate"])

    def test_previous_window_ignored(self):
        reset = NOW + 4 * 3600
        rows = [(NOW - 3000, 95, NOW - 2900, 0, 0), (NOW - 1200, 0, reset, 0, 0)]
        self.assertEqual(history.forecast(rows, cur(5, reset), NOW)["rate"], 15.0)

    def test_week_pace(self):
        f = history.forecast([], cur(0, 0, 60, NOW + int(3.5 * 86400)), NOW)
        self.assertEqual((f["week_pace"], f["week_proj"]), (10, 120))

    def test_insights_across_reset(self):
        rows = [(NOW - 900, 90, NOW - 800, 50, NOW + 9000), (NOW - 600, 5, NOW + 9000, 51, NOW + 9000),
                (NOW - 300, 100, NOW + 9000, 55, NOW + 9000), (NOW, 100, NOW + 9000, 55, NOW + 9000)]
        r = history.insights(rows)
        self.assertAlmostEqual(sum(d[1] for d in r["days"]), 5)
        self.assertAlmostEqual(sum(map(sum, r["heat"])), 100)
        self.assertEqual(r["hits"], 1)

    def test_spark(self):
        reset = NOW + 2 * 3600
        s = history.spark([(NOW - 3 * 3600 + 10, 1, reset, 0, 0), (NOW, 44, reset, 0, 0)], reset, NOW)
        self.assertEqual((s[0], s[-1], len(s)), (1, 44, 37))


class TestSource(unittest.TestCase):
    def test_reading(self):
        r = source.reading({"utilization": 28.4, "resets_at": "2099-01-01T10:00:00.6+00:00"}, None, "utilization", NOW)
        self.assertEqual(r["session_used"], 28.4)
        self.assertEqual(r["session_reset"] % 60, 0)
        self.assertEqual((r["week_used"], r["week_reset"]), (0, 0))
        r = source.reading({"used_percentage": 99, "resets_at": NOW - 100}, {}, "used_percentage", NOW)
        self.assertEqual((r["session_used"], r["session_reset"]), (0, 0))

    def test_statusline_roundtrip(self):
        import subprocess
        inp = {"model": {"display_name": "Opus"}, "rate_limits": {
            "five_hour": {"used_percentage": 23.5, "resets_at": NOW + 3600},
            "seven_day": {"used_percentage": 41.2, "resets_at": NOW + 86400}}}
        script = Path(config.__file__).with_name("statusline.py")
        out = subprocess.run([sys.executable, str(script)], input=json.dumps(inp).encode(), capture_output=True, timeout=30)
        self.assertEqual(out.stdout.decode().strip(), "Opus · 5h 76% · 7d 59%")
        self.assertEqual(source.ClaudeCodeSource().fetch()["session_used"], 23.5)
        source.CLAUDE_CODE_FILE.unlink()


class TestConfig(unittest.TestCase):
    def test_key(self):
        self.assertIsNone(config.clean_key("hello"))
        self.assertIsNone(config.clean_key("sk-ant-sid01-a; b"))
        key = config.clean_key(' "sessionKey=sk-ant-sid01-TEST" ')
        self.assertEqual(key, "sk-ant-sid01-TEST")
        config.save_key(key)
        self.assertNotIn(b"TEST", config.SECRET.read_bytes())
        self.assertEqual(config.load_key(), key)
        config.delete_key()
        self.assertIsNone(config.load_key())

    def test_settings(self):
        s = config.Settings()
        for bad in ({"warn1": "20"}, {"warn1": True}, {"bright": 999}, {"lang": "xx"}, {"zzz": 1}, {"warn2": 40}, []):
            with self.assertRaises(ValueError):
                s.update(bad)
        s.update({"bright": 120})
        self.assertEqual(config.Settings()["bright"], 120)
        s.update({"bright": 90})


class TestAlerts(unittest.TestCase):
    def run_steps(self, steps):
        said, s = [], config.Settings()
        m = Monitor(s, notify=lambda t, b: said.append(t))
        m.key_source = Fake()
        for x in steps:
            m.key_source.next = x
            m.poll_once()
        return said, m

    def test_low_once_and_reset(self):
        r1, r2 = NOW + 3600, NOW + 6 * 3600
        said, _ = self.run_steps([cur(50, r1, ts=NOW - 500), cur(82, r1, ts=NOW - 400), cur(83, r1, ts=NOW - 300),
                                  cur(91, r1, ts=NOW - 200), cur(2, r2, ts=NOW - 100), cur(81, r2, ts=NOW)])
        self.assertEqual(said, ["Осталось 18%", "Осталось 9%", "Лимит обновился", "Осталось 19%"])

    def test_start_low_is_silent(self):
        self.assertEqual(self.run_steps([cur(95, NOW + 3600), cur(96, NOW + 3600, ts=NOW + 1)])[0], [])

    def test_cookie_once_and_old_data_kept(self):
        e = source.FetchError("cookie", "x")
        said, m = self.run_steps([cur(10, NOW + 3600), e, e])
        self.assertEqual(said, ["Нужен новый session key"])
        self.assertEqual(m.usage()["error_code"], "cookie")
        self.assertEqual(m.dashboard()["data"]["session_used"], 10)


class TestProjects(unittest.TestCase):
    def test_counts_last_version_of_message(self):
        root = Path(TMP.name) / "logs"
        root.mkdir()
        def line(i, out, cwd):
            return json.dumps({"type": "assistant", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "cwd": cwd,
                               "message": {"id": i, "model": "claude-x", "content": "секрет", "usage": {
                                   "input_tokens": 10, "output_tokens": out, "cache_read_input_tokens": 1000}}}) + "\n"
        f = root / "a.jsonl"
        f.write_text(line("1", 1, "C:\\w\\shop") + line("1", 90, "C:\\w\\shop") + "сломано\n" + line("2", 5, "/x/scratch-workspaces/y"), "utf-8")
        p = projects.Projects(root)
        p.scan()
        self.assertEqual(p.summary()["week"]["projects"], [["shop", 100, 1000], ["", 15, 1000]])
        with open(f, "a", encoding="utf-8") as h:
            h.write(line("3", 10, "C:\\w\\shop"))
        p.scan()
        self.assertEqual(p.summary()["week"]["projects"][0], ["shop", 120, 2000])
        self.assertNotIn("секрет", repr(p.items))


class TestWeb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = config.Settings()
        cls.m = Monitor(cls.s, notify=lambda *a: None)
        cls.m.key_source = Fake()
        cls.m.key_source.next = cur(25, NOW + 3600)
        cls.m.poll_once()
        cls.srv = web.make_server(cls.m, cls.s, projects.Projects(Path(TMP.name) / "none"))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def call(self, path, body=None, **headers):
        r = urllib.request.Request("http://127.0.0.1:8791" + path, None if body is None else json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(r, timeout=5) as x:
                return x.status, x.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_usage_for_stick(self):
        code, b = self.call("/usage?bat=77&chg=1&rssi=-61&fw=3.0&scr=ORBIT")
        d = json.loads(b)
        self.assertEqual((code, d["ok"], d["session_used"]), (200, True, 25))
        self.assertEqual(self.m.dashboard()["stick"]["bat"], 77)
        self.assertLess(len(b), 1500)

    def test_foreign_requests_refused(self):
        self.assertEqual(self.call("/api/state", Host="evil.example")[0], 403)
        self.assertEqual(self.call("/api/settings", {"bright": 50})[0], 403)
        self.assertEqual(self.call("/api/settings", {"bright": 50}, **{"X-LimitStick": "1", "Host": "evil.example"})[0], 403)
        self.assertFalse(web.is_lan("8.8.8.8"))
        self.assertTrue(web.is_lan("192.168.1.5"))

    def test_settings_and_message(self):
        h = {"X-LimitStick": "1"}
        self.assertEqual(self.call("/api/settings", {"bright": 50}, **h)[0], 200)
        self.assertEqual(self.m.usage()["cfg"]["bri"], 50)
        self.assertEqual(self.call("/api/settings", {"bright": 5000}, **h)[0], 400)
        self.assertEqual(self.call("/api/key", {"key": "wrong"}, **h)[0], 400)
        self.call("/api/stick/message", {"text": " Привет \n мир "}, **h)
        self.assertEqual(self.m.usage()["msg"], "Привет мир")
        self.assertEqual(self.call("/api/nope")[0], 404)

    def test_pages(self):
        for p in ("/", "/api/state", "/api/history?range=7d", "/api/insights", "/api/projects"):
            self.assertEqual(self.call(p)[0], 200, p)


if __name__ == "__main__":
    unittest.main(verbosity=1)
