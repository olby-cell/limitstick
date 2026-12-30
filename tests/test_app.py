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
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(LIMITSTICK_DATA=TMP.name, LIMITSTICK_PORT="8791", LIMITSTICK_DISCOVERY_PORT="8792")
os.environ.pop("LIMITSTICK_DEMO", None)
sys.path.insert(0, str(Path(__file__).parents[1] / "app"))

import approvals  # noqa: E402
import chatgpt  # noqa: E402
import claude  # noqa: E402
import codexwork  # noqa: E402
import config  # noqa: E402
import history  # noqa: E402
import pc  # noqa: E402
import projects  # noqa: E402
import source  # noqa: E402
import uac  # noqa: E402
import updates  # noqa: E402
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
        s.update({"bright": 128})


class TestAlerts(unittest.TestCase):
    def run_steps(self, steps):
        said, s = [], config.Settings()
        m = Monitor(s, notify=lambda t, b: said.append(t))
        self.addCleanup(m.history.db.close)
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

    def test_week_warnings(self):
        r, w = NOW + 3600, NOW + 86400
        said, _ = self.run_steps([cur(1, r, 70, w, NOW - 40), cur(1, r, 81, w, NOW - 30), cur(1, r, 85, w, NOW - 20), cur(1, r, 92, w, NOW - 10),
                                  cur(1, r, 2, w + 604800, NOW - 5), cur(1, r, 80, w + 604800, NOW)])
        self.assertEqual(said, ["Недельный лимит: осталось 19%", "Недельный лимит: осталось 8%", "Недельный лимит: осталось 20%"])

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
        self.assertNotIn("секрет", "".join(p.db.iterdump()))
        self.assertEqual(p.totals()[:3], [135, 135, 135])

    def test_all_time_survives_deleted_logs(self):
        root, db = Path(TMP.name) / "logs2", Path(TMP.name) / "tokens.db"
        root.mkdir()
        old = {"type": "assistant", "timestamp": "2026-01-05T10:00:00Z", "cwd": "C:/w/old", "message": {"id": "o", "model": "m", "usage": {"input_tokens": 7}}}
        (root / "a.jsonl").write_text(json.dumps(old) + "\n", "utf-8")
        p = projects.Projects(root, db)
        self.assertIsNone(p.totals())                      # журналы ещё не прочитаны
        p.scan()
        p.db.close()
        (root / "a.jsonl").unlink()
        p = projects.Projects(root, db)
        self.addCleanup(p.db.close)
        p.scan()
        self.assertEqual(p.totals()[:3], [0, 0, 7])
        self.assertEqual((p.summary()["all"]["projects"], p.summary()["week"]["projects"]), ([["old", 7, 0]], []))

    def test_new_screen_is_turned_on_once(self):
        f = Path(TMP.name) / "scr.json"
        f.write_text('{"screens": 5}', "utf-8")
        s = config.Settings(f)
        self.assertEqual(s["screens"], 5 | 1024 | 2048)
        s.update({"screens": 5})
        self.assertEqual(config.Settings(f)["screens"], 5)
        f.write_text('{"screens": 5, "screens_known": 11}', "utf-8")       # обновились с 4.0: «Токены» человек уже выключил
        self.assertEqual(config.Settings(f)["screens"], 5 | 2048)


class TestChatGpt(unittest.TestCase):
    """Ответы Codex взяты из его описания, данные выдуманы."""

    def snap(self, *wins):
        w = [{"usedPercent": u, "windowDurationMins": m, "resetsAt": r} for u, m, r in wins] + [None, None]
        return {"limitId": "codex", "primary": w[0], "secondary": w[1], "planType": "plus"}

    def answer(self, *wins):
        s = self.snap(*wins)
        return {"id": 1, "result": {"rateLimits": s, "rateLimitsByLimitId": {"codex": s}}}

    def make(self, show):
        s = config.Settings()
        s.update({"show": show})
        self.addCleanup(s.update, {"show": "claude"})
        said = []
        m = Monitor(s, notify=lambda t, b: said.append(t))
        self.addCleanup(m.history.db.close)
        self.addCleanup(m.gpt.history.db.close)
        m.key_source = Fake()
        return m, said

    def feed(self, m, *readings):
        src = Fake()
        with patch.object(m.gpt, "pick_source", lambda: src):
            for r in readings:
                src.next = r
                m.gpt.poll_once()

    def test_two_windows(self):
        m = NOW // 60 * 60
        r = chatgpt.parse(self.answer((3, 300, m + 900), (12, 10080, m + 90000)), NOW)
        self.assertEqual((r["session_used"], r["session_reset"], r["week_used"], r["week_reset"], r["win"]), (3, m + 900, 12, m + 90000, 18000))

    def test_only_week(self):
        r = chatgpt.parse(self.answer((40, 10080, NOW + 90000)), NOW)
        self.assertEqual((r["session_used"], r["week_used"], r["win"]), (40, 40, 604800))

    def test_order_old_answer_and_expired_window(self):
        r = chatgpt.parse({"result": {"rateLimits": self.snap((12, 10080, NOW + 90000), (70, 300, NOW - 90))}}, NOW)
        self.assertEqual((r["session_used"], r["session_reset"], r["week_used"], r["win"]), (0, 0, 12, 18000))

    def test_errors(self):
        for a, code in (({"error": {"code": -32600, "message": "codex account authentication required to read rate limits"}}, "codex_login"),
                        ({"error": {"message": "boom a@b.c"}}, "codex_fail"), (self.answer(), "no_limits"), ({"result": None}, "no_limits")):
            with self.assertRaises(source.FetchError) as e:
                chatgpt.parse(a, NOW)
            self.assertEqual(e.exception.code, code)
            self.assertNotIn("a@b.c", str(e.exception))
        with patch.object(chatgpt, "find_codex", lambda: None), self.assertRaises(source.FetchError) as e:
            chatgpt.CodexSource().fetch()
        self.assertEqual(e.exception.code, "no_codex")

    def test_talks_to_codex(self):
        """Поддельный app-server: проверяем порядок сообщений, посторонние строки и закрытие."""
        d = Path(TMP.name)
        (d / "srv.py").write_text(
            "import json,sys\nseen=[]\nfor l in sys.stdin:\n m=json.loads(l);seen.append(m['method'])\n"
            " if m['method']=='initialize':print('шум'.encode('ascii','replace').decode());print(json.dumps({'method':'x','id':0}));print(json.dumps({'id':0,'result':{}}),flush=True)\n"
            " if m.get('id')==1:print(json.dumps({'id':1,'result':{'seen':seen}}),flush=True)\n", "utf-8")
        cmd = d / "codex.cmd"
        cmd.write_text(f'@"{sys.executable}" "{d / "srv.py"}"\n', "utf-8")
        self.assertEqual(chatgpt.ask(str(cmd))["result"]["seen"], ["initialize", "initialized", "account/rateLimits/read"])
        cmd.write_text("@exit /b 1\n", "utf-8")
        with self.assertRaises(source.FetchError) as e:
            chatgpt.ask(str(cmd))
        self.assertEqual(e.exception.code, "codex_fail")

    def test_show_picks_service(self):
        week = {"win": 18000}
        for show, svc, used, second in (("claude", "claude", 10, False), ("chatgpt", "chatgpt", 60, False), ("both", "claude", 10, True)):
            m, _ = self.make(show)
            m.key_source.next = cur(10, NOW + 3600)
            m.poll_once()
            self.feed(m, {**cur(60, NOW + 1800, 5), **week})
            u, d, p = m.usage(), m.dashboard(), m.phone()
            self.assertEqual((u["svc"], u["session_used"], u["win"], "gpt" in u), (svc, used, 18000, second), show)
            self.assertEqual((d["service"], d["data"]["session_used"], bool(d["gpt"])), (svc, used, second))
            self.assertEqual((p["service"], p["session_left"], bool(p["gpt"])), (svc, 100 - used, second))
            self.assertEqual((m.needed(), m.gpt.needed()), (show != "chatgpt", show != "claude"))
            if second:
                self.assertEqual((u["gpt"]["left"], u["gpt"]["week_left"], u["gpt"]["reset"], u["gpt"]["ok"]), (40, 95, NOW + 1800, True))

    def test_choice_for_pip_and_charts(self):
        m, _ = self.make("both")
        self.addCleanup(m.settings.update, {"pip_svc": "both", "graph_svc": "both"})
        t = NOW - 300
        m.key_source.next = cur(10, NOW + 3600, ts=t)
        m.poll_once()
        self.feed(m, cur(60, NOW + 1800, ts=t))
        g = m.usage()["gpt"]
        self.assertEqual((g["spark"][-1] if g["spark"][-1] >= 0 else g["spark"][-2], g["rate"], g["proj"]), (60, -1, -1))
        self.assertNotIn("spark", m.phone()["gpt"])
        own, gpt = m.history, m.gpt.history
        at = lambda svc=None: m.history_of(svc)
        for v, n, main in (("claude", 0, own), ("chatgpt", 1, gpt), ("both", 2, own)):
            m.settings.update({"pip_svc": v, "graph_svc": v})
            c = m.usage()["cfg"]
            self.assertEqual((c["pips"], c["graphs"], at(), at("chatgpt")), (n, n, main, gpt), v)
        m.settings.update({"show": "claude", "graph_svc": "chatgpt"})        # один сервис: выбор не действует
        self.assertEqual((at(), at("chatgpt")), (own, own))

    def test_own_history_and_alerts(self):
        m, said = self.make("both")
        a = NOW - 5000
        self.feed(m, cur(50, NOW + 3600, ts=a), cur(85, NOW + 3600, ts=a + 60), source.FetchError("codex_login", "x"), source.FetchError("codex_login", "x"))
        self.assertEqual(said, ["ChatGPT: Осталось 15%", "ChatGPT: Нужно войти заново"])
        self.assertEqual([r[1] for r in m.gpt.history.rows(a) if r[0] <= a + 60], [50, 85])
        self.assertNotIn(a, [r[0] for r in m.history.rows(a)])
        self.assertEqual((m.usage()["gpt"]["ok"], m.usage()["gpt"]["error"], m.usage()["gpt"]["left"]), (False, "codex_login", 15))

    def test_only_week_warns_once(self):
        m, said = self.make("chatgpt")
        r = {"win": 604800}
        self.feed(m, *({**cur(u, NOW + 86400, u, NOW + 86400, NOW - 400 + i), **r} for i, u in enumerate((50, 85))))
        self.assertEqual(said, ["ChatGPT: Осталось 15%"])
        self.assertEqual(m.usage()["win"], 604800)

    def test_week_window_forecast(self):
        c = {**cur(60, NOW + 302400, 60, NOW + 302400), "win": 604800}
        f = history.forecast([], c, NOW)
        self.assertEqual(f["proj"], 100)
        self.assertTrue(NOW < f["eta"] < NOW + 302400)
        self.assertEqual(history.forecast([], {**c, "session_used": 20}, NOW)["eta"], 0)


class TestUpdates(unittest.TestCase):
    """Поддельная страница выпусков вместо GitHub."""
    BODY = "Text\n\n- New scenes\n- Fixes\n\n---\n\nТекст\n\n- Новые сценки\n- Исправления\n"

    def setUp(self):
        self.exe = os.urandom(300_000)
        self.publish("9.1")

    def publish(self, version, **change):
        import hashlib
        self.asset = {"name": "LimitStick-Setup.exe", "size": len(self.exe), "digest": "sha256:" + hashlib.sha256(self.exe).hexdigest(),
                      "browser_download_url": updates.FILES_AT + f"v{version}/LimitStick-Setup.exe", **change}
        self.rel = {"tag_name": "v" + version, "body": self.BODY, "assets": [{"name": "other.txt"}, self.asset]}

    def make(self, current="3.9"):
        u = updates.Updates(config.Settings(), current, "https://api")

        def get(url, limit, progress=None, out=None):
            b = json.dumps(self.rel).encode() if url == "https://api" else self.exe
            if progress:
                progress(len(b))
            return out.write(b) if out else b
        u._get = get
        return u

    def test_good_update_is_downloaded(self):
        u = self.make()
        self.assertEqual(u.check()["version"], "9.1")
        self.assertEqual(u.summary()["notes"], {"en": "New scenes\nFixes", "ru": "Новые сценки\nИсправления"})
        self.assertEqual(u.download().read_bytes(), self.exe)
        self.assertFalse(u.start())       # из исходников ничего не ставим

    def test_older_same_and_ten(self):
        for v, new in (("3.8", False), ("3.9", False), ("3.9.1", True), ("3.10", True)):
            self.publish(v)
            self.assertEqual(bool(self.make().check()), new, v)

    def test_wrong_releases(self):
        self.rel["assets"].pop()
        self.assertIsNone(self.make().check())
        for change in ({"browser_download_url": "https://evil.example/LimitStick-Setup.exe"}, {"digest": None}, {"size": 0}):
            self.publish("9.1", **change)
            with self.assertRaises(ValueError):
                self.make().check()
        self.publish("9.1")
        u = self.make()
        u.check()
        self.exe = self.exe[:-1] + b"!"   # файл испортился по дороге
        with self.assertRaises(ValueError):
            u.download()
        self.assertEqual([f for f in (config.DATA / "update").iterdir() if f.stat().st_size], [])
        with self.assertRaises(ValueError):
            updates.Updates(config.Settings())._get("http://x", 10)


class TestPc(unittest.TestCase):
    def test_gpu_line(self):
        self.assertEqual(pc.parse_gpu("7, 43.69, 846, 12288"), [7, 44, 846, 12288])
        self.assertEqual(pc.parse_gpu("[N/A], 40, 1, 2"), [-1, 40, 1, 2])
        self.assertIsNone(pc.parse_gpu("error"))

    def test_real_sensors(self):
        p = pc.PcLoad()
        time.sleep(0.3)
        d = p.sample()
        self.assertTrue(0 <= d["cpu"] <= 100 and 0 < d["ram"] <= 100 and d["ram_used"] < d["ram_total"], d)


class TestUac(unittest.TestCase):
    def test_process_list(self):
        self.assertTrue(uac.process_running(Path(sys.executable).name.lower()))
        self.assertFalse(uac.process_running("no-such-program.exe"))

    def test_signal_only_when_window_stays(self):
        on = [True]
        w = uac.UacWatch(lambda: on[0])
        w.step(100)
        w.step(101)
        self.assertEqual(w.summary(), {"on": False, "id": 0})
        w.step(103)
        w.step(110)
        self.assertEqual(w.summary(), {"on": True, "id": 1})
        on[0] = False
        w.step(111)
        self.assertEqual(w.summary(), {"on": False, "id": 1})


class TestCodexWork(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=TMP.name))
        self.s = config.Settings()
        self.s.update({"show": "both", "work_svc": "both", "done_min": 15})
        self.addCleanup(self.s.update, {"show": "claude", "work_svc": "both", "done_min": 15})
        self.c = claude.ClaudeState(self.s, idle=lambda: 0)
        self.w = codexwork.CodexWork(self.c, self.dir, NOW)

    def add(self, t, *kinds, name="a", source="vscode", tail="\n"):
        p = self.dir / "2026" / "12" / "30" / f"{name}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.fromtimestamp(NOW + t, timezone.utc).isoformat().replace("+00:00", "Z")
        row = lambda kind, **k: json.dumps({"timestamp": stamp, "type": kind, "payload": k}, separators=(",", ":"))
        with open(p, "a", encoding="utf-8", newline="") as f:
            if not p.stat().st_size:
                f.write(row("session_meta", id=name, source=source, cwd="C:\\w\\shop") + "\n")
            f.write("".join(row("event_msg", type=k, last_agent_message="секрет") + tail for k in kinds))
        os.utime(p, (NOW + t, NOW + t))
        self.w.poll_once(NOW + t)

    def st(self, t):
        d = self.c.summary(NOW + t)
        return d["st"], d["svc"], d["sec"], d["done_id"]

    def test_work_done_abort(self):
        self.add(5, "task_started")
        self.assertEqual((self.st(10), self.c.summary(NOW + 10)["project"]), (("work", "chatgpt", 5, 0), "shop"))
        self.add(45, "task_complete")
        self.assertEqual(self.st(46), ("done", "chatgpt", 40, 1))
        self.assertNotIn("секрет", str(self.c.sessions) + str(self.w.files))
        self.add(60, "task_started")
        self.add(90, "turn_aborted")
        self.assertEqual(self.st(91)[0::3], ("idle", 1))

    def test_half_line_and_silence(self):
        self.add(1, "task_started", tail="")
        self.assertEqual(self.st(2)[0], "idle")                 # строка ещё не дописана
        self.add(3, "token_count", tail="\n")
        self.add(4, "task_started")
        self.assertEqual(self.st(5)[0], "work")
        self.add(1700, "token_count")
        self.assertEqual(self.st(3000)[0], "work")
        self.assertEqual(self.st(1700 + claude.CODEX_TTL + 1)[0], "idle")

    def test_before_start_is_silent_and_helpers_are_skipped(self):
        self.add(-100, "task_started")
        self.add(-20, "task_complete")
        self.assertEqual(self.st(0)[0::3], ("done", 0))
        self.add(5, "task_started", "task_complete", name="b", source={"subagent": "guardian"})
        self.assertEqual(self.st(6)[3], 0)

    def test_choice(self):
        self.c.event({"hook_event_name": "UserPromptSubmit", "session_id": "s", "cwd": "C:\\w\\mine"}, NOW)
        self.add(5, "task_started")
        for show, who, svc, n in (("both", "both", "chatgpt", 2), ("both", "claude", "claude", 1), ("both", "chatgpt", "chatgpt", 1),
                                  ("claude", "chatgpt", "claude", 1), ("chatgpt", "claude", "chatgpt", 1)):
            self.s.update({"show": show, "work_svc": who})
            d = self.c.summary(NOW + 6)
            self.assertEqual((d["svc"], d["count"]), (svc, n), (show, who))
        self.s.update({"show": "claude"})
        self.add(60, "task_complete")
        self.assertEqual(self.c.done_id, 0)


class TestClaude(unittest.TestCase):
    def setUp(self):
        self.idle = 1000
        self.c = claude.ClaudeState(config.Settings(), idle=lambda: self.idle)

    def ev(self, name, t, sid="s", **k):
        self.c.event({"hook_event_name": name, "session_id": sid, "cwd": "C:\\w\\shop", **k}, NOW + t)

    def st(self, t):
        return self.c.summary(NOW + t)

    def test_ask_answer_done(self):
        self.ev("UserPromptSubmit", 0)
        self.assertEqual((self.st(5)["st"], self.st(5)["sec"], self.st(5)["project"]), ("work", 5, "shop"))
        self.ev("PreToolUse", 6, tool_name="Bash")
        self.ev("PermissionRequest", 6, tool_name="Bash")
        self.ev("Notification", 12)
        s = self.st(13)
        self.assertEqual((s["st"], s["wait_id"], s["repeat"], s["sec"]), ("wait", 1, True, 7))
        self.ev("PostToolUse", 20, tool_name="Bash")
        self.assertEqual(self.st(21)["st"], "work")
        self.ev("Stop", 40)
        s = self.st(41)
        self.assertEqual((s["st"], s["done_id"], s["sec"]), ("done", 1, 40))
        self.assertEqual(self.st(41 + claude.DONE_TTL)["st"], "idle")

    def test_no_repeat_when_person_is_back(self):
        self.ev("PermissionRequest", 0, tool_name="Bash")
        self.idle = 2
        self.assertFalse(self.st(10)["repeat"])
        self.idle = 11   # последнее касание было до вопроса
        self.assertTrue(self.st(10)["repeat"])

    def test_parallel_tools_and_denial(self):
        self.ev("PermissionRequest", 0, tool_name="Bash")
        self.ev("PreToolUse", 1, tool_name="Read")
        self.ev("PostToolUse", 5, tool_name="Read")
        self.assertEqual(self.st(6)["st"], "wait")
        self.ev("PreToolUse", 9, tool_name="Read")   # отказали, Claude пошёл дальше
        self.assertEqual(self.st(10)["st"], "work")

    def test_question_interrupt_short_and_two_sessions(self):
        self.ev("PreToolUse", 0, tool_name="AskUserQuestion")
        self.assertEqual(self.st(1)["st"], "wait")
        self.ev("Interrupt", 2)
        self.assertEqual(self.st(3)["st"], "idle")
        self.ev("UserPromptSubmit", 10)
        self.ev("Stop", 14)
        self.assertEqual(self.st(15)["done_id"], 0)   # короткий ответ
        self.ev("UserPromptSubmit", 20, sid="b")
        self.ev("PermissionRequest", 21, sid="c", tool_name="Edit")
        self.assertEqual((self.st(22)["st"], self.st(22)["count"]), ("wait", 2))
        self.ev("SessionEnd", 23, sid="c")
        self.assertEqual(self.st(24)["st"], "work")

    def test_background_work(self):
        run = [{"id": "1", "type": "shell", "status": "running", "description": "секрет"}]
        self.ev("UserPromptSubmit", 0)
        self.ev("Stop", 60, background_tasks=run)
        s = self.st(70)
        self.assertEqual((s["st"], s["bg"], s["bg_id"], s["done_id"], s["sec"]), ("bg", 1, 1, 0, 70))
        self.assertNotIn("секрет", repr(self.c.sessions))
        self.ev("UserPromptSubmit", 100)                      # короткий вопрос, пока фон идёт: второй раз не шумим
        self.ev("Stop", 105, background_tasks=run + [{"status": "completed"}])
        self.assertEqual((self.st(106)["st"], self.st(106)["bg"], self.st(106)["bg_id"]), ("bg", 1, 1))
        self.ev("PreToolUse", 300, tool_name="Read")          # фон закончился, Claude проснулся
        self.assertEqual(self.st(301)["st"], "work")
        self.ev("Stop", 304, background_tasks=[])
        s = self.st(305)
        self.assertEqual((s["st"], s["done_id"], s["sec"]), ("done", 1, 304))

    def test_background_helper_does_not_look_like_main_work(self):
        run = [{"type": "subagent", "status": "running"}]
        self.ev("UserPromptSubmit", 0)
        self.ev("Stop", 30, background_tasks=run)
        self.ev("PreToolUse", 31, tool_name="Read", agent_id="h")
        self.ev("PostToolUse", 32, tool_name="Read", agent_id="h")
        self.assertEqual((self.st(33)["st"], self.st(33)["bg"]), ("bg", 1))
        self.ev("PermissionRequest", 40, tool_name="Bash", agent_id="h")
        self.assertEqual(self.st(41)["st"], "wait")
        self.ev("PostToolUse", 45, tool_name="Bash", agent_id="h")
        self.assertEqual(self.st(46)["st"], "bg")
        self.ev("PermissionRequest", 50, tool_name="Bash", agent_id="h")
        self.c.answered("s", "h")
        self.assertEqual(self.st(51)["st"], "bg")

    def test_interrupt_forgets_background_and_clock_jump(self):
        self.ev("UserPromptSubmit", 0)
        self.ev("Stop", 30, background_tasks=[{"status": "running"}])
        self.ev("UserPromptSubmit", 40)
        self.ev("Interrupt", 41)
        self.assertEqual(self.st(40)["st"], "idle")           # часы шагнули назад
        self.ev("UserPromptSubmit", 7200)
        self.ev("Stop", 7203)
        self.assertEqual((self.st(7204)["done_id"], self.st(7204)["sec"]), (0, 3))

    def test_done_is_reported_while_another_session_works(self):
        self.ev("UserPromptSubmit", 0, sid="a")
        self.ev("UserPromptSubmit", 5, sid="b", cwd="C:/w/site")
        self.ev("Stop", 60, sid="b", cwd="C:/w/site")
        s = self.st(61)
        self.assertEqual((s["st"], s["done_id"], s["done"]), ("work", 1, {"svc": "claude", "project": "site", "sec": 55, "ago": 1}))
        self.ev("UserPromptSubmit", 70, sid="b")
        self.assertIsNone(self.st(71)["done"])

    def test_connect_keeps_foreign_settings(self):
        old = claude.SETTINGS
        claude.SETTINGS = Path(TMP.name) / "cc" / "settings.json"
        try:
            foreign = {"model": "x", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "ding"}]}]}}
            claude.SETTINGS.parent.mkdir()
            claude.SETTINGS.write_text(json.dumps(foreign), "utf-8-sig")
            claude.connect()
            claude.connect()
            d = json.loads(claude.SETTINGS.read_text("utf-8"))
            self.assertEqual((d["model"], len(d["hooks"]["Stop"])), ("x", 2))
            self.assertTrue(claude.connected())
            claude.disconnect()
            self.assertEqual(json.loads(claude.SETTINGS.read_text("utf-8")), foreign)
            self.assertFalse(claude.connected())
            claude.connect_statusline()
            self.assertIn("statusline", json.loads(claude.SETTINGS.read_text("utf-8"))["statusLine"]["command"])
            claude.SETTINGS.write_text(json.dumps({"statusLine": {"type": "command", "command": "mine.sh"}}), "utf-8")
            claude.disconnect_statusline()
            with self.assertRaises(FileExistsError):
                claude.connect_statusline()
            self.assertEqual(json.loads(claude.SETTINGS.read_text("utf-8"))["statusLine"]["command"], "mine.sh")
            for odd in ({"hooks": {"Stop": None}}, {"hooks": []}):
                claude.SETTINGS.write_text(json.dumps(odd), "utf-8")
                with self.assertRaises(ValueError):
                    claude.connect()
                self.assertEqual(json.loads(claude.SETTINGS.read_text("utf-8")), odd)
            claude.SETTINGS.write_text("{broken", "utf-8")
            with self.assertRaises(ValueError):
                claude.connect()
            self.assertEqual(claude.SETTINGS.read_text("utf-8"), "{broken")
        finally:
            claude.SETTINGS = old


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
        with cls.m.history.lock:
            cls.m.history.db.close()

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
        self.assertLess(len(b), 2600)

    def test_foreign_requests_refused(self):
        self.assertEqual(self.call("/api/state", Host="evil.example")[0], 403)
        for h in ({"Host": "evil.example:8791"}, {"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-origin"}):
            self.assertEqual(self.call("/usage?bat=1&set=sound:0", **h)[0], 403, h)
        self.assertTrue(self.s["sound"])
        self.assertEqual(self.call("/usage", **{"Sec-Fetch-Site": "none"})[0], 200)
        self.assertEqual(self.call("/usage", Host="192.168.1.5:8791")[0], 200)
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

    def test_hook_and_stick_settings(self):
        e = {"hook_event_name": "PermissionRequest", "session_id": "q", "tool_name": "Bash", "tool_input": {"command": "секрет"}}
        self.assertEqual(self.call("/hook", e)[0], 403)
        self.assertEqual(self.call("/hook", e, **{"X-LimitStick": "1"}), (200, b""))
        d = json.loads(self.call("/usage?pc=1&set=bright:120,wait_sound:3,done_screen:0,source:key,volume:9999")[1])
        self.assertEqual((d["claude"]["st"], len(d["pc"])), ("wait", 8))
        self.assertEqual((self.s["bright"], self.s["wait_sound"], self.s["done_screen"]), (120, "squeak", False))
        self.assertEqual((self.s["source"], self.s["volume"]), ("auto", 255))
        self.assertNotIn("секрет", repr(self.m.claude.sessions))
        self.call("/api/stick/test", {"ev": "done"}, **{"X-LimitStick": "1"})
        self.assertEqual(self.m.usage()["test"], "done")

    def ask(self, sid, tool="Bash", inp=None, **k):
        """Отправляет запрос разрешения и возвращает поток с ответом и то, что увидел стик."""
        out = {}
        e = {"hook_event_name": "PermissionRequest", "session_id": sid, "tool_name": tool,
             "tool_input": inp or {"command": "npm test", "description": "Тесты"}, "transcript_path": self.hosted, **k}
        t = threading.Thread(target=lambda: out.update(r=self.call("/hook", e, **{"X-LimitStick": "1"})))
        t.start()
        for _ in range(50):
            net = self.m.approvals.current()
            if net:
                break
            time.sleep(0.02)
        return t, out, net

    def test_answers_from_stick(self):
        a = self.m.approvals
        a.key, a.stick_online = b"k" * 32, lambda: True
        tr = Path(TMP.name) / "t.jsonl"
        tr.write_text('{"entrypoint":"claude-desktop"}\n', "utf-8")
        self.hosted = str(tr)
        sign = lambda i, d, key=a.key: approvals.mac(key, b"ans", i, d.encode()).hex()
        try:
            for d in ("allow", "deny"):
                t, out, net = self.ask("ap-" + d)
                self.assertNotIn("npm", json.dumps(self.m.usage()))          # по сети только шифр
                box = bytes.fromhex(net["box"])
                self.assertEqual(approvals.mac(a.key, b"ask", net["id"], box).hex(), net["mac"])
                q = json.loads(approvals.crypt(a.key, net["id"], box))
                self.assertEqual((q["t"], q["x"], q["ok"]), ("Запустить команду", "Тесты\n\nnpm test", True))
                i = net["id"]
                other = "deny" if d == "allow" else "allow"
                for bad in (sign(i, d, b"x" * 32), sign(i, other), sign("0" * 32, d), ""):
                    self.assertEqual(self.call(f"/answer?id={i}&d={d}&mac={bad}")[0], 403)
                self.assertTrue(t.is_alive())
                self.assertEqual(self.call(f"/answer?id={i}&d={d}&mac={sign(i, d)}")[0], 200)
                t.join(5)
                self.assertEqual(json.loads(out["r"][1])["hookSpecificOutput"]["decision"]["behavior"], d)
                self.assertEqual(self.call(f"/answer?id={i}&d={d}&mac={sign(i, d)}")[0], 403)   # второй раз нельзя
                self.assertEqual(self.m.claude.sessions["ap-" + d]["st"], "work")
            # ответили на компьютере: Claude прислал следующее событие
            t, out, net = self.ask("ap-pc")
            self.call("/hook", {"hook_event_name": "PostToolUse", "session_id": "ap-pc", "tool_name": "Bash"}, **{"X-LimitStick": "1"})
            t.join(5)
            self.assertEqual((out["r"], a.current()), ((200, b""), None))
            # длинный текст разрешить нельзя, запретить можно
            t, out, net = self.ask("ap-long", inp={"command": "x" * 900})
            i = net["id"]
            self.assertEqual(self.call(f"/answer?id={i}&d=allow&mac={sign(i, 'allow')}")[0], 403)
            self.assertEqual(self.call(f"/answer?id={i}&d=deny&mac={sign(i, 'deny')}")[0], 200)
            t.join(5)
            # вопрос с вариантами стик только показывает
            e = {"hook_event_name": "PreToolUse", "session_id": "ap-q", "tool_name": "AskUserQuestion",
                 "tool_input": {"questions": [{"question": "Цвет?", "options": [{"label": "Синий"}]}]}}
            self.assertEqual(self.call("/hook", e, **{"X-LimitStick": "1"}), (200, b""))
            i = a.current()["id"]
            self.assertEqual(self.call(f"/answer?id={i}&d=allow&mac={sign(i, 'allow')}")[0], 403)
            self.call("/hook", {**e, "hook_event_name": "PostToolUse"}, **{"X-LimitStick": "1"})
            self.assertIsNone(a.current())
            # выключено или стик не связан: Claude не ждёт
            self.s.update({"approve": False})
            self.assertEqual(self.ask("ap-off")[1:], ({"r": (200, b"")}, None))
        finally:
            self.s.update({"approve": True})
            a.key = None
            for x in list(self.m.claude.sessions):
                self.call("/hook", {"hook_event_name": "SessionEnd", "session_id": x}, **{"X-LimitStick": "1"})

    def test_terminal_is_not_held_when_person_is_back(self):
        a = self.m.approvals
        a.key, a.stick_online, self.hosted, old = b"k" * 32, lambda: True, "", self.m.claude.idle
        try:
            self.m.claude.idle = lambda: 0
            t, out, _ = self.ask("term")
            t.join(5)
            self.assertEqual(out["r"], (200, b""))
        finally:
            a.key, self.m.claude.idle = None, old

    def test_describe(self):
        d = approvals.describe
        self.assertEqual(d("Read", {"file_path": "C:\\w\\a.py"}, "C:\\w"), ("Прочитать файл", "a.py", True))
        self.assertEqual(d("Bash", {"command": "echo \u202e\U0001F600"})[1], "echo ??")
        self.assertIn("github: create", d("mcp__github__create", {"a": 1})[1])

    def test_autostart(self):
        import autostart
        old = autostart.NAME
        autostart.NAME = "LimitStick-test"
        try:
            h = {"X-LimitStick": "1"}
            for on in (True, False, False):
                self.assertEqual(json.loads(self.call("/api/autostart", {"on": on}, **h)[1]), {"on": on})
                self.assertEqual(json.loads(self.call("/api/state")[1])["autostart"], on)
            self.assertEqual(self.call("/api/autostart", {"on": "yes"}, **h)[0], 400)
            self.assertEqual(self.call("/api/autostart", {"on": True})[0], 403)
        finally:
            autostart.set_enabled(False)
            autostart.NAME = old

    def test_flashing_blocks_quit_and_update(self):
        class Busy:
            job = {"busy": True}
        web.Handler.stick_update = Busy()
        try:
            self.assertEqual(self.call("/api/quit", {}, **{"X-LimitStick": "1"})[0], 409)
        finally:
            web.Handler.stick_update = None

    def test_same_version_everywhere(self):
        import re
        root = Path(__file__).parents[1]
        fw = re.search(r'FW = "([\d.]+)"', (root / "firmware/limitstick/limitstick.ino").read_text("utf-8")).group(1)
        inst = re.search(r'VERSION = "([\d.]+)"', (root / "installer/setup.py").read_text("utf-8")).group(1)
        self.assertEqual(inst, config.VERSION)
        self.assertLessEqual(updates.number(fw), updates.number(config.VERSION))   # прошивка может не меняться

    def test_pages(self):
        for p in ("/", "/api/state", "/api/history?range=7d", "/api/insights", "/api/projects", "/api/live"):
            self.assertEqual(self.call(p)[0], 200, p)


if __name__ == "__main__":
    unittest.main(verbosity=1)
