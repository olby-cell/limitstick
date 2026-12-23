"""Опрос лимитов, предупреждения и данные для стика."""
import base64
import subprocess
import threading
import time

import config
from approvals import Approvals
from claude import ClaudeState
from config import DATA, DEMO, SOUNDS, log
from history import KEEP, WINDOW, History, forecast, insights, spark
from pc import PcLoad
from uac import UacWatch
from source import (CLAUDE_CODE_FILE, ClaudeCodeSource, DemoSource, FetchError, KeySource, demo_used, demo_week)

POLL = 60          # не чаще раза в минуту
MAX_BACKOFF = 600
STICK_ONLINE = 90

TEXT = {
    "ru": {
        "reset": ("Лимит обновился", "Снова доступно {left}% на 5 часов."),
        "low": ("Осталось {left}%", "Сброс в {reset}."),
        "week": ("Недельный лимит: осталось {left}%", "Сброс {reset}."),
        "forecast": ("Лимита не хватит", "При таком темпе закончится в {eta}, а сброс только в {reset}."),
        "cookie": ("Нужен новый session key", "Откройте панель и вставьте новый ключ."),
    },
    "en": {
        "reset": ("Limit is back", "{left}% available for the next 5 hours."),
        "low": ("{left}% left", "Resets at {reset}."),
        "week": ("Weekly limit: {left}% left", "Resets {reset}."),
        "forecast": ("You will run out", "At this pace it ends at {eta}, but resets only at {reset}."),
        "cookie": ("New session key needed", "Open the dashboard and paste a new key."),
    },
}


def toast(title, body):
    t, b = (s.replace("'", "''").replace("\n", " ") for s in (title, body))
    ps = f"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
$tpl = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$x = $tpl.GetElementsByTagName('text')
$x.Item(0).AppendChild($tpl.CreateTextNode('{t}')) > $null
$x.Item(1).AppendChild($tpl.CreateTextNode('{b}')) > $null
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}}\\WindowsPowerShell\\v1.0\\powershell.exe').Show([Windows.UI.Notifications.ToastNotification]::new($tpl))
"""
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand",
                          base64.b64encode(ps.encode("utf-16-le")).decode()], creationflags=0x08000000)
    except OSError as e:
        log.warning("Уведомление не показано: %s", e)


def day(ts):
    return time.strftime("%d.%m %H:%M", time.localtime(ts))


def hhmm(ts):
    return time.strftime("%H:%M", time.localtime(ts))


class Monitor:
    def __init__(self, settings, notify=toast):
        self.settings = settings
        self.history = History(DATA / "history.db")
        self.notify = notify
        self.claude = ClaudeState(settings)
        self.pc = PcLoad()
        self.uac = UacWatch()
        self.approvals = Approvals(settings, self.claude, lambda: time.time() - self.stick["seen"] < 20)
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.cur = None              # последние удачные данные
        self.error = ("init", "")
        self.fc = {}
        self.key_source = None
        self.prev = None
        self.sent = set()            # о чём уже предупредили в этом окне
        self.stick = {"seen": 0}
        self.projects = None
        self.ping = 0
        self.msg = {"id": 0, "text": ""}
        self.test = {"id": 0, "ev": ""}
        self.listeners = []
        self.active = None
        if DEMO:
            self._fill_demo()
        else:
            self.set_key(config.load_key())

    # ---------- источник ----------
    def set_key(self, key):
        self.key_source = KeySource(key) if key else None

    def pick_source(self):
        if DEMO:
            return DemoSource()
        mode = self.settings["source"]
        if mode == "claude_code" or (mode == "auto" and not self.key_source and CLAUDE_CODE_FILE.exists()):
            return ClaudeCodeSource()
        if self.key_source:
            return self.key_source
        raise FetchError("no_source", "источник не настроен")

    def _fill_demo(self):
        now = int(time.time())
        if self.history.rows(now - 3600):
            return
        rows = []
        for t in range(now - 21 * 86400, now, 300):
            rows.append((t, demo_used(t), (t // 18000 + 1) * 18000, demo_week(t), (t // 604800 + 1) * 604800))
        self.history.add_many(rows)

    # ---------- опрос ----------
    def poll_once(self):
        try:
            src = self.pick_source()
            r = src.fetch()
            now = int(time.time())
            if not self.prev or r["ts"] != self.prev["ts"]:
                self.history.add(r)
            fc = forecast(self.history.rows(now - WINDOW), r, now)
            with self.lock:
                self.cur, self.fc, self.error, self.active = r, fc, None, src.name
            self._alerts(r, fc)
            self.prev = r
            self.sent.discard("cookie")
            log.info("5ч %.0f%%, неделя %.0f%%, источник %s", r["session_used"], r["week_used"], src.name)
            return True
        except FetchError as e:
            code, msg = e.code, str(e)
        except Exception as e:
            log.exception("Сбой опроса")
            code, msg = "other", type(e).__name__
        with self.lock:
            self.error = (code, msg)
        if code != "no_source":
            log.warning("Лимиты не получены: %s", msg)
        if code == "cookie" and "cookie" not in self.sent:
            self.sent.add("cookie")
            self._say("cookie")
        return False

    def run(self):
        fails = 0
        while True:
            ok = self.poll_once()
            fails = 0 if ok or self.error[0] == "no_source" else fails + 1
            for f in self.listeners:
                try:
                    f()
                except Exception as e:
                    log.warning("Обновление интерфейса: %s", e)
            delay = min(MAX_BACKOFF, POLL * 2 ** min(fails, 4)) if fails > 1 else POLL
            self.wake.wait(10 if self.error and self.error[0] == "no_source" else delay)
            self.wake.clear()

    def refresh(self):
        self.wake.set()

    # ---------- команды стику: их одновременно шлют панель и телефон ----------
    def send_ping(self):
        with self.lock:
            self.ping += 1

    def send_message(self, text):
        with self.lock:
            self.msg = {"id": self.msg["id"] + 1, "text": text}

    def send_test(self, ev):
        with self.lock:
            self.test = {"id": self.test["id"] + 1, "ev": ev}

    # ---------- предупреждения ----------
    def _say(self, kind, **kw):
        if self.settings["notify"]:
            title, body = TEXT[self.settings["lang"]][kind]
            self.notify(title.format(**kw), body.format(**kw))

    def _alerts(self, r, fc):
        left, p = round(100 - r["session_used"]), self.prev
        if p and r["session_used"] < p["session_used"] and abs(r["session_reset"] - p["session_reset"]) > 120:
            self.sent -= {"warn1", "warn2", "forecast"}
            if p["session_used"] - r["session_used"] >= 30:
                self._say("reset", left=left)
        wleft = round(100 - r["week_used"])
        if p and abs(r["week_reset"] - p["week_reset"]) > 120:
            self.sent -= {"week1", "week2"}
        for k, lower in (("week2", {"week1", "week2"}), ("week1", {"week1"})):
            if r["week_reset"] and wleft <= self.settings[k] and k not in self.sent:
                self.sent |= lower
                if p:
                    self._say("week", left=wleft, reset=day(r["week_reset"]))
                break
        if p is None:  # запустились с низким остатком — не дёргаем сразу
            if left <= self.settings["warn1"]:
                self.sent.add("warn1")
            if left <= self.settings["warn2"]:
                self.sent.add("warn2")
            return
        if left <= self.settings["warn2"] and "warn2" not in self.sent:
            self.sent |= {"warn1", "warn2"}
            self._say("low", left=left, reset=hhmm(r["session_reset"]))
        elif left <= self.settings["warn1"] and "warn1" not in self.sent:
            self.sent.add("warn1")
            self._say("low", left=left, reset=hhmm(r["session_reset"]))
        elif (self.settings["warn_forecast"] and fc["eta"] and r["session_used"] >= 40 and "forecast" not in self.sent
              and r["session_reset"] - fc["eta"] >= 900):
            self.sent.add("forecast")
            self._say("forecast", eta=hhmm(fc["eta"]), reset=hhmm(r["session_reset"]))

    # ---------- ответы ----------
    def quiet(self):
        a, b, h = self.settings["quiet_from"], self.settings["quiet_to"], time.localtime().tm_hour
        return a <= h < b if a < b else (h >= a or h < b) if a != b else False

    def snapshot(self):
        with self.lock:
            cur, fc, err, active = self.cur, dict(self.fc), self.error, self.active
        now = int(time.time())
        if cur:
            cur = dict(cur)
            for k in ("session", "week"):   # окно закончилось между опросами
                if cur[k + "_reset"] and cur[k + "_reset"] <= now:
                    cur[k + "_used"], cur[k + "_reset"] = 0.0, 0
                    if k == "session":
                        fc.update(rate=None, eta=0, proj=None, safe_rate=None)
        return cur, fc, err, active, now

    def signal(self, ev):
        s = self.settings
        return [SOUNDS.index(s[ev + "_sound"]), s[ev + "_vol"], int(s[ev + "_screen"]), s[ev + "_repeat"], int(s[ev + "_night"])]

    def live(self):
        """То, что меняется каждую секунду: нагрузка и занятие Claude."""
        return {"pc": self.pc.get(), "claude": self.claude.summary()}

    def usage(self, want_pc=False):
        """Короткий ответ для стика."""
        cur, fc, err, _, now = self.snapshot()
        s = self.settings
        out = {"now": now, "tz": time.localtime(now).tm_gmtoff, "demo": DEMO, "ping": self.ping,
               "msg_id": self.msg["id"], "msg": self.msg["text"],
               "test_id": self.test["id"], "test": self.test["ev"], "claude": self.claude.summary(), "uac": self.uac.summary(),
               "cfg": {"bri": s["bright"], "dim": s["dim_after"], "vol": s["volume"] if s["sound"] else 0,
                       "quiet": self.quiet(), "clock": s["offline"] == "clock", "motion": s["motion_wake"],
                       "w1": s["warn1"], "w2": s["warn2"], "wf": s["warn_forecast"], "k1": s["week1"], "k2": s["week2"], "ru": s["lang"] == "ru",
                       "scr": s["screens"], "pip": config.SCHEMA["pip_set"][1].index(s["pip_set"]), "party": s["party_sec"], "pcm": s["pc_items"], "here": s["stop_when_here"], "awake": s["pc_awake"], "quick": s["approve_quick"],
                       "wait": self.signal("wait"), "done": self.signal("done"), "limit": self.signal("limit"),
                       "uac": self.signal("uac"), "bg": self.signal("bg")}}
        if ask := self.approvals.current():
            out["ask"] = ask
        if self.projects and (tok := self.projects.totals()):
            out["tok"] = tok
        if want_pc:
            p = self.pc.get()
            out["pc"] = [p["gpu"], p["gpu_temp"], p["vram_used"], p["vram_total"], p["cpu"], p["ram"], p["ram_used"], p["ram_total"]]
        if err:
            return {**out, "ok": False, "error_code": err[0]}
        return {**out, "ok": True, "session_used": round(cur["session_used"]), "session_reset": cur["session_reset"],
                "week_used": round(cur["week_used"]), "week_reset": cur["week_reset"],
                "rate": -1 if fc["rate"] is None else fc["rate"], "eta": fc["eta"],
                "proj": -1 if fc["proj"] is None else fc["proj"],
                "wproj": -1 if fc["week_proj"] is None else fc["week_proj"],
                "spark": spark(self.history.rows(now - WINDOW), cur["session_reset"], now)}

    def phone(self, full=False):
        """Главная страница телефона: лимиты и занятие Claude. full добавляет проект, прогноз и источник, адресов и ключей нет нигде."""
        cur, fc, err, active, now = self.snapshot()
        s, c = self.settings, self.claude.summary()
        left = lambda k: max(0, min(100, 100 - round(cur[k + "_used"]))) if cur else None
        eta = fc.get("eta") or 0
        out = {"now": now, "ts": int(cur["ts"]) if cur else 0, "lang": s["lang"], "demo": DEMO, "ok": not err, "error": err[0] if err else None, "stale": bool(err and cur),
                "session_left": left("session"), "session_reset": int(cur["session_reset"] or 0) if cur else 0,
                "week_left": left("week"), "week_reset": int(cur["week_reset"] or 0) if cur else 0, "eta": int(eta) if eta > now else 0,
                **{k: s[k] for k in ("warn1", "warn2", "week1", "week2", "pip_set", "party_sec")},
                "claude": self._claude(c, full)}
        if full:
            out.update(forecast={k: fc.get(k) if cur else None for k in ("rate", "proj", "safe_rate", "week_proj", "week_pace")}, source=active)
        return out

    @staticmethod
    def _claude(c, project):
        out = {"st": c["st"], "sec": c["sec"], "count": c["count"], "done_ago": c["done"]["ago"] if c["done"] else None}
        return {**out, "project": c["project"]} if project else out

    def phone_live(self):
        return {"pc": self.pc.get(), "claude": self._claude(self.claude.summary(), True)}

    def phone_stick(self):
        """Состояние стика для телефона, без его адреса."""
        st = self.stick
        return {"online": time.time() - st["seen"] < STICK_ONLINE, "seen": st["seen"], "bat": st.get("bat"), "chg": st.get("chg", False),
                "rssi": st.get("rssi"), "fw": st.get("fw", ""), "screen": st.get("screen", "")}

    def dashboard(self):
        cur, fc, err, active, now = self.snapshot()
        st = dict(self.stick)
        st["online"] = now - st["seen"] < STICK_ONLINE
        return {"version": config.VERSION, "demo": DEMO, "now": now, "data": cur, "forecast": fc,
                "error": {"code": err[0], "text": err[1]} if err else None, "source": active,
                "has_key": self.key_source is not None, "stick": st}

    def insights(self):
        return insights(self.history.rows(int(time.time()) - min(KEEP, 30 * 86400)))
