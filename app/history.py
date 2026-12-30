"""История лимитов (SQLite) и выводы из неё: скорость, прогноз, привычки."""
import sqlite3
import threading
import time

WINDOW = 5 * 3600
WEEK = 7 * 86400
KEEP = 120 * 86400
SPARK = 60  # точек на 5-часовое окно для стика


class History:
    def __init__(self, path):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("""CREATE TABLE IF NOT EXISTS samples(
            ts INTEGER PRIMARY KEY, s REAL, sr INTEGER, w REAL, wr INTEGER)""")
        self.db.commit()

    def add(self, r):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO samples VALUES(?,?,?,?,?)",
                            (r["ts"], r["session_used"], r["session_reset"], r["week_used"], r["week_reset"]))
            self.db.execute("DELETE FROM samples WHERE ts<?", (r["ts"] - KEEP,))

    def add_many(self, rows):
        with self.lock, self.db:
            self.db.executemany("INSERT OR REPLACE INTO samples VALUES(?,?,?,?,?)", rows)

    def rows(self, since):
        with self.lock:
            return self.db.execute("SELECT ts,s,sr,w,wr FROM samples WHERE ts>=? ORDER BY ts", (since,)).fetchall()

    def series(self, seconds, points=360):
        """Точки для графика: в каждом отрезке времени берём наибольшее значение."""
        now = int(time.time())
        step = max(60, seconds // points)
        out = {}
        for ts, s, _, w, _ in self.rows(now - seconds):
            b = ts // step
            old = out.get(b)
            out[b] = (ts, max(s, old[1]) if old else s, max(w, old[2]) if old else w)
        return [list(v) for _, v in sorted(out.items())]


def _same(a, b):
    return abs(a - b) <= 120


def forecast(rows, cur, now):
    """Скорость за последний час текущего окна и прогноз до сброса."""
    res = {"rate": None, "eta": 0, "proj": None, "safe_rate": None, "week_proj": None, "week_pace": None}
    left, reset = 100 - cur["session_used"], cur["session_reset"]
    if reset > now:
        hours = (reset - now) / 3600
        res["safe_rate"] = round(left / max(hours, 1 / 60), 1)
        win = [r for r in rows if _same(r[2], reset) and r[0] >= now - 3600]
        if win and now - win[0][0] >= 600:
            rate = max(0.0, (cur["session_used"] - win[0][1]) / (now - win[0][0]) * 3600)
            res["rate"] = round(rate, 1)
            res["proj"] = round(min(100.0, cur["session_used"] + rate * hours))
            if rate > 0 and left > 0 and left / rate < hours:
                res["eta"] = int(now + left / rate * 3600)
    long = cur.get("win", WINDOW)
    if long > 86400 and reset > now:           # окно в неделю: один бурный час ничего не говорит о нём, считаем по среднему темпу окна
        gone = 1 - (reset - now) / long
        res.update(rate=None, eta=0, proj=None)
        if gone >= 0.1:
            total, rate = cur["session_used"] / gone, cur["session_used"] / (gone * long) * 3600
            res.update(rate=round(rate, 1), proj=round(min(100.0, total)), eta=int(now + left / rate * 3600) if total > 100 and left > 0 else 0)
    if cur["week_reset"] > now:
        gone = 1 - (cur["week_reset"] - now) / WEEK
        if 0 < gone <= 1:
            res["week_pace"] = round(cur["week_used"] - gone * 100)
            if gone >= 0.1:
                res["week_proj"] = round(min(999.0, cur["week_used"] / gone))
    return res


def spark(rows, reset, now, window=WINDOW):
    """Текущее окно, разбитое на SPARK отрезков; -1 — данных нет."""
    out = [-1] * SPARK
    if reset <= now:
        return []
    start = reset - window
    for ts, s, sr, _, _ in rows:
        if _same(sr, reset) and ts >= start:
            i = min(SPARK - 1, int((ts - start) / window * SPARK))
            out[i] = max(out[i], round(s))
    return out[: min(SPARK, int((now - start) / window * SPARK) + 1)]


def insights(rows):
    """Расход по дням (в % недельного лимита), карта часов и сколько раз лимит кончался."""
    days, heat, hits = {}, [[0.0] * 24 for _ in range(7)], 0
    prev = None
    for r in rows:
        if prev:
            t = time.localtime(r[0])
            # после сброса счётчик идёт с нуля, поэтому весь новый расход — прирост
            dw = r[3] - prev[3] if _same(r[4], prev[4]) else r[3]
            ds = r[1] - prev[1] if _same(r[2], prev[2]) else r[1]
            key = time.strftime("%Y-%m-%d", t)
            days[key] = days.get(key, 0) + max(0, dw)
            heat[t.tm_wday][t.tm_hour] += max(0, ds)
            if r[1] >= 99.5 and (prev[1] < 99.5 or not _same(r[2], prev[2])):
                hits += 1
        prev = r
    return {"days": [[k, round(v, 1)] for k, v in sorted(days.items())][-14:],
            "heat": [[round(v, 1) for v in row] for row in heat], "hits": hits,
            "since": rows[0][0] if rows else 0}
