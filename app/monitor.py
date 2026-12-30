"""Опрос лимитов, предупреждения и данные для стика."""
import base64
import subprocess
import threading
import time

import config
import chatgpt
from approvals import Approvals
from claude import ClaudeState
from codexwork import CodexWork
from config import DATA, DEMO, SOUNDS, log
from history import KEEP, WINDOW, History, forecast, insights, spark
from pc import PcLoad
from uac import UacWatch
from source import CLAUDE_CODE_FILE, ClaudeCodeSource, DemoSource, FetchError, KeySource

POLL = 60          # не чаще раза в минуту
MAX_BACKOFF = 600
SETUP = {"no_source": 10, "no_codex": 10, "codex_login": 30}   # ждём человека, а не сеть: проверяем чаще и без нарастающих пауз
STICK_ONLINE = 90

TEXT = {
    "ru": {
        "reset": ("Лимит обновился", "Снова доступно {left}% на 5 часов."),
        "reset_long": ("Лимит обновился", "Снова доступно {left}%."),
        "low": ("Осталось {left}%", "Сброс в {reset}."),
        "week": ("Недельный лимит: осталось {left}%", "Сброс {reset}."),
        "forecast": ("Лимита не хватит", "При таком темпе закончится в {eta}, а сброс только в {reset}."),
        "cookie": ("Нужен новый session key", "Откройте панель и вставьте новый ключ."),
        "codex_login": ("Нужно войти заново", "Откройте панель и нажмите «Войти в ChatGPT»."),
    },
    "en": {
        "reset": ("Limit is back", "{left}% available for the next 5 hours."),
        "reset_long": ("Limit is back", "{left}% available again."),
        "low": ("{left}% left", "Resets at {reset}."),
        "week": ("Weekly limit: {left}% left", "Resets {reset}."),
        "forecast": ("You will run out", "At this pace it ends at {eta}, but resets only at {reset}."),
        "cookie": ("New session key needed", "Open the dashboard and paste a new key."),
        "codex_login": ("Sign in again", "Open the dashboard and press Sign in to ChatGPT."),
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


class Limits:
    """Лимиты одного сервиса: опрос, история, прогноз и предупреждения."""
    service, title, poll, shift = "claude", "", POLL, 0

    def __init__(self, settings, notify):
        self.settings, self.notify = settings, notify
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.cur = None              # последние удачные данные
        self.error = ("init", "")
        self.fc = {}
        self.prev = None
        self.sent = set()            # о чём уже предупредили в этом окне
        self.active = None
        self.listeners = []

    def needed(self):
        return self.settings["show"] in (self.service, "both")

    def pick_source(self):
        raise NotImplementedError

    def _fill_demo(self):
        now = int(time.time())
        if self.history.rows(now - 3600):
            return
        demo = DemoSource(self.shift)
        self.history.add_many([tuple(demo.at(t)[k] for k in ("ts", "session_used", "session_reset", "week_used", "week_reset"))
                               for t in range(now - 21 * 86400, now, 300)])

    # ---------- опрос ----------
    def poll_once(self):
        try:
            src = self.pick_source()
            r = src.fetch()
            now = int(time.time())
            if not self.prev or r["ts"] != self.prev["ts"]:
                self.history.add(r)
            fc = forecast(self.history.rows(now - WINDOW), r, now)   # скорость считается по последнему часу
            with self.lock:
                self.cur, self.fc, self.error, self.active = r, fc, None, src.name
            self._alerts(r, fc)
            self.prev = r
            self.sent.discard("key")
            log.info("5ч %.0f%%, неделя %.0f%%, источник %s", r["session_used"], r["week_used"], src.name)
            return True
        except FetchError as e:
            code, msg = e.code, str(e)
        except Exception as e:
            log.exception("Сбой опроса")
            code, msg = "other", type(e).__name__
        with self.lock:
            self.error = (code, msg)
        if code not in SETUP:
            log.warning("Лимиты не получены: %s", msg)
        if (code == "cookie" or code == "codex_login" and self.prev) and "key" not in self.sent:
            self.sent.add("key")
            self._say(code)
        return False

    def run(self):
        fails = 0
        while True:
            if not self.needed():        # этот сервис не показываем: не опрашиваем и не предупреждаем о нём
                fails, self.prev = 0, None
                self.wake.wait(2)
                self.wake.clear()
                continue
            ok = self.poll_once()
            code = self.error[0] if self.error else None
            fails = 0 if ok or code in SETUP else fails + 1
            for f in self.listeners:
                try:
                    f()
                except Exception as e:
                    log.warning("Обновление интерфейса: %s", e)
            delay = min(MAX_BACKOFF, self.poll * 2 ** min(fails, 4)) if fails > 1 else self.poll
            self.wake.wait(SETUP.get(code, delay))
            self.wake.clear()

    # ---------- предупреждения ----------
    def _say(self, kind, **kw):
        if self.settings["notify"]:
            title, body = TEXT[self.settings["lang"]][kind]
            self.notify(self.title + title.format(**kw), body.format(**kw))

    def _alerts(self, r, fc):
        left, p = round(100 - r["session_used"]), self.prev
        long = r.get("win", WINDOW) > 86400      # окно одно и длинное: про неделю отдельно не предупреждаем, а время пишем с датой
        when = day if long else hhmm
        if p and r["session_used"] < p["session_used"] and abs(r["session_reset"] - p["session_reset"]) > 120:
            self.sent -= {"warn1", "warn2", "forecast"}
            if p["session_used"] - r["session_used"] >= 30:
                self._say("reset_long" if long else "reset", left=left)
        wleft = round(100 - r["week_used"])
        if p and abs(r["week_reset"] - p["week_reset"]) > 120:
            self.sent -= {"week1", "week2"}
        for k, lower in (("week2", {"week1", "week2"}), ("week1", {"week1"})):
            if not long and r["week_reset"] and wleft <= self.settings[k] and k not in self.sent:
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
            self._say("low", left=left, reset=when(r["session_reset"]))
        elif left <= self.settings["warn1"] and "warn1" not in self.sent:
            self.sent.add("warn1")
            self._say("low", left=left, reset=when(r["session_reset"]))
        elif (self.settings["warn_forecast"] and fc["eta"] and r["session_used"] >= 40 and "forecast" not in self.sent
              and r["session_reset"] - fc["eta"] >= 900):
            self.sent.add("forecast")
            self._say("forecast", eta=when(fc["eta"]), reset=when(r["session_reset"]))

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

    def brief(self, graph=False):
        """Коротко о лимитах: для второго сервиса на стике, в панели и на телефоне."""
        cur, fc, err, _, now = self.snapshot()
        out = {"ok": not err, "error": err[0] if err else None}
        if not cur:
            return out
        left = lambda k: max(0, min(100, 100 - round(cur[k + "_used"])))
        eta = fc.get("eta") or 0
        if graph:                    # линия и прогноз для графика на стике
            win = cur.get("win", WINDOW)
            out.update(rate=-1 if fc.get("rate") is None else fc["rate"], proj=-1 if fc.get("proj") is None else fc["proj"],
                       spark=spark(self.history.rows(now - win), cur["session_reset"], now, win))
        return {**out, "left": left("session"), "reset": int(cur["session_reset"]), "win": cur.get("win", WINDOW), "ts": int(cur["ts"]),
                "week_left": left("week"), "week_reset": int(cur["week_reset"]), "eta": int(eta) if eta > now else 0}


class ChatGpt(Limits):
    service, title, poll, shift = "chatgpt", "ChatGPT: ", 120, 7200

    def __init__(self, settings, notify):
        super().__init__(settings, notify)
        self._history = None

    @property
    def history(self):
        """Своя база. Открываем, только когда лимиты ChatGPT понадобились."""
        with self.lock:
            if self._history is None:
                self._history = History(DATA / "history-chatgpt.db")
            return self._history

    def pick_source(self):
        if DEMO:
            self._fill_demo()
            return DemoSource(self.shift)
        return chatgpt.CodexSource()


class Monitor(Limits):
    def __init__(self, settings, notify=toast):
        super().__init__(settings, notify)
        self.history = History(DATA / "history.db")
        self.gpt = ChatGpt(settings, notify)
        self.gpt.listeners = self.listeners
        self.claude = ClaudeState(settings)
        self.codex_work = CodexWork(self.claude)
        self.pc = PcLoad()
        self.uac = UacWatch()
        self.approvals = Approvals(settings, self.claude, lambda: time.time() - self.stick["seen"] < 20)
        self.key_source = None
        self.stick = {"seen": 0}
        self.projects = None
        self.ping = 0
        self.msg = {"id": 0, "text": ""}
        self.test = {"id": 0, "ev": ""}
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

    @property
    def main(self):
        """Чьи лимиты на главных экранах. Когда показываем оба, главный Claude, а ChatGPT идёт рядом."""
        return self.gpt if self.settings["show"] == "chatgpt" else self

    @property
    def charted(self):
        """Чья история на графиках. При выборе «оба» основная линия Claude, вторую панель и телефон просят отдельно."""
        return self.gpt if self.settings["show"] == "both" and self.settings["graph_svc"] == "chatgpt" else self.main

    def history_of(self, svc=None):
        return (self.gpt if svc == "chatgpt" and self.settings["show"] == "both" else self.charted).history

    def second(self, graph=False):
        return self.gpt.brief(graph) if self.settings["show"] == "both" else None

    def refresh(self):
        self.wake.set()
        self.gpt.wake.set()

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

    # ---------- ответы ----------
    def quiet(self):
        a, b, h = self.settings["quiet_from"], self.settings["quiet_to"], time.localtime().tm_hour
        return a <= h < b if a < b else (h >= a or h < b) if a != b else False

    def signal(self, ev):
        s = self.settings
        return [SOUNDS.index(s[ev + "_sound"]), s[ev + "_vol"], int(s[ev + "_screen"]), s[ev + "_repeat"], int(s[ev + "_night"])]

    def live(self):
        """То, что меняется каждую секунду: нагрузка и занятие Claude."""
        return {"pc": self.pc.get(), "claude": self.claude.summary()}

    def usage(self, want_pc=False):
        """Короткий ответ для стика."""
        cur, fc, err, _, now = self.main.snapshot()
        s = self.settings
        out = {"now": now, "tz": time.localtime(now).tm_gmtoff, "svc": self.main.service, "demo": DEMO, "ping": self.ping,
               "msg_id": self.msg["id"], "msg": self.msg["text"],
               "test_id": self.test["id"], "test": self.test["ev"], "claude": self.claude.summary(), "uac": self.uac.summary(),
               "cfg": {"bri": s["bright"], "dim": s["dim_after"], "vol": s["volume"] if s["sound"] else 0,
                       "quiet": self.quiet(), "clock": s["offline"] == "clock", "motion": s["motion_wake"],
                       "w1": s["warn1"], "w2": s["warn2"], "wf": s["warn_forecast"], "k1": s["week1"], "k2": s["week2"], "ru": s["lang"] == "ru",
                       "scr": s["screens"], "show": config.SCHEMA["show"][1].index(s["show"]), "pips": config.SCHEMA["pip_svc"][1].index(s["pip_svc"]), "graphs": config.SCHEMA["graph_svc"][1].index(s["graph_svc"]), "works": config.SCHEMA["work_svc"][1].index(s["work_svc"]), "pip": config.SCHEMA["pip_set"][1].index(s["pip_set"]), "party": s["party_sec"], "pcm": s["pc_items"], "here": s["stop_when_here"], "awake": s["pc_awake"], "quick": s["approve_quick"],
                       "wait": self.signal("wait"), "done": self.signal("done"), "limit": self.signal("limit"),
                       "uac": self.signal("uac"), "bg": self.signal("bg")}}
        if ask := self.approvals.current():
            out["ask"] = ask
        if gpt := self.second(graph=True):
            out["gpt"] = gpt
        if self.projects and (tok := self.projects.totals()):
            out["tok"] = tok
        if want_pc:
            p = self.pc.get()
            out["pc"] = [p["gpu"], p["gpu_temp"], p["vram_used"], p["vram_total"], p["cpu"], p["ram"], p["ram_used"], p["ram_total"]]
        if err:
            return {**out, "ok": False, "error_code": err[0]}
        win = cur.get("win", WINDOW)
        return {**out, "ok": True, "win": win, "session_used": round(cur["session_used"]), "session_reset": cur["session_reset"],
                "week_used": round(cur["week_used"]), "week_reset": cur["week_reset"],
                "rate": -1 if fc["rate"] is None else fc["rate"], "eta": fc["eta"],
                "proj": -1 if fc["proj"] is None else fc["proj"],
                "wproj": -1 if fc["week_proj"] is None else fc["week_proj"],
                "spark": spark(self.main.history.rows(now - win), cur["session_reset"], now, win)}

    def phone(self, full=False):
        """Главная страница телефона: лимиты и занятие Claude. full добавляет проект, прогноз и источник, адресов и ключей нет нигде."""
        cur, fc, err, active, now = self.main.snapshot()
        s, c = self.settings, self.claude.summary()
        left = lambda k: max(0, min(100, 100 - round(cur[k + "_used"]))) if cur else None
        eta = fc.get("eta") or 0
        out = {"now": now, "service": self.main.service, "win": cur.get("win", WINDOW) if cur else WINDOW, "gpt": self.second(), "ts": int(cur["ts"]) if cur else 0, "lang": s["lang"], "demo": DEMO, "ok": not err, "error": err[0] if err else None, "stale": bool(err and cur),
                "session_left": left("session"), "session_reset": int(cur["session_reset"] or 0) if cur else 0,
                "week_left": left("week"), "week_reset": int(cur["week_reset"] or 0) if cur else 0, "eta": int(eta) if eta > now else 0,
                **{k: s[k] for k in ("warn1", "warn2", "week1", "week2", "pip_set", "party_sec", "pip_svc", "graph_svc")},
                "claude": self._claude(c, full)}
        if full:
            out.update(forecast={k: fc.get(k) if cur else None for k in ("rate", "proj", "safe_rate", "week_proj", "week_pace")}, source=active)
        return out

    @staticmethod
    def _claude(c, project):
        out = {"st": c["st"], "svc": c["svc"], "sec": c["sec"], "count": c["count"], "done_ago": c["done"]["ago"] if c["done"] else None}
        return {**out, "project": c["project"]} if project else out

    def phone_live(self):
        return {"pc": self.pc.get(), "claude": self._claude(self.claude.summary(), True)}

    def phone_stick(self):
        """Состояние стика для телефона, без его адреса."""
        st = self.stick
        return {"online": time.time() - st["seen"] < STICK_ONLINE, "seen": st["seen"], "bat": st.get("bat"), "chg": st.get("chg", False),
                "rssi": st.get("rssi"), "fw": st.get("fw", ""), "screen": st.get("screen", "")}

    def dashboard(self):
        cur, fc, err, active, now = self.main.snapshot()
        st = dict(self.stick)
        st["online"] = now - st["seen"] < STICK_ONLINE
        return {"version": config.VERSION, "demo": DEMO, "now": now, "data": cur, "forecast": fc, "service": self.main.service, "gpt": self.second(),
                "error": {"code": err[0], "text": err[1]} if err else None, "source": active,
                "has_key": self.key_source is not None, "stick": st}

    def insights(self):
        return insights(self.charted.history.rows(int(time.time()) - min(KEEP, 30 * 86400)))
