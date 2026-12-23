"""Какие проекты расходуют токены: счётчики из локальных журналов Claude Code.

Берём только числа, модель и имя папки. Текст переписки не сохраняется и никуда не отправляется.
Claude Code со временем удаляет старые журналы, поэтому счётчики хранятся в своей базе: иначе «за всё время» уменьшалось бы.
"""
import json
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

from config import DEMO

# в демо-режиме настоящие проекты не показываем
SAMPLE = {"week": {"projects": [["online-shop", 1840000, 21500000], ["mobile-app", 1210000, 15200000],
                                ["landing", 460000, 5100000], ["scripts", 190000, 1700000]],
                   "models": [["claude-opus", 2300000, 30100000], ["claude-sonnet", 1400000, 13400000]]},
          "today": {"projects": [["online-shop", 320000, 4100000], ["landing", 95000, 900000]],
                    "models": [["claude-opus", 415000, 5000000]]},
          "all": {"projects": [["online-shop", 9640000, 118200000], ["mobile-app", 5310000, 64900000],
                               ["landing", 2150000, 24800000], ["scripts", 980000, 9100000]],
                  "models": [["claude-opus", 12460000, 151300000], ["claude-sonnet", 5620000, 65700000]]}}
ROOT = Path.home() / ".claude" / "projects"
DAYS = 7


class Projects:
    def __init__(self, root=ROOT, db=":memory:"):
        self.root = root
        self.lock = threading.Lock()
        self.ready = DEMO              # первый проход по журналам закончен
        self._totals = (0.0, None)
        self.db = sqlite3.connect(db, check_same_thread=False)
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, ts REAL, project TEXT, model TEXT, used INTEGER, cache INTEGER)")
            self.db.execute("CREATE INDEX IF NOT EXISTS by_ts ON messages(ts)")
            self.db.execute("CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, pos INTEGER)")
            self.offsets = dict(self.db.execute("SELECT path, pos FROM files"))

    def scan(self):
        if self.root.is_dir():
            for path in self.root.rglob("*.jsonl"):
                try:
                    size, pos = path.stat().st_size, self.offsets.get(str(path), 0)
                    if size != pos:
                        self._read(path, 0 if size < pos else pos)
                except OSError:
                    continue
        self.ready = True

    def _read(self, path, pos):
        found = {}
        with open(path, "rb") as f:
            f.seek(pos)
            for line in f:
                if not line.endswith(b"\n"):
                    break  # строка ещё дописывается
                pos += len(line)
                if b'"usage"' not in line:
                    continue
                try:
                    d = json.loads(line)
                    m = d["message"]
                    u = m["usage"]
                    ts = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
                    if d.get("type") != "assistant" or str(m.get("model", "")).startswith("<"):
                        continue
                    cwd = str(d.get("cwd") or "")
                    name = "" if "scratch-workspaces" in cwd else cwd.replace("\\", "/").rstrip("/").split("/")[-1]
                    n = [int(u.get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")]
                    found[str(m["id"])] = (str(m["id"]), ts, name, str(m.get("model") or ""), sum(n[:3]), n[3])
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
        with self.lock, self.db:       # счётчики и место в журнале сохраняются вместе: после сбоя ничего не потеряется
            self.db.executemany("INSERT OR REPLACE INTO messages VALUES(?,?,?,?,?,?)", found.values())
            self.db.execute("INSERT OR REPLACE INTO files VALUES(?,?)", (str(path), pos))
        self.offsets[str(path)] = pos

    @staticmethod
    def _spans():
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        return {"today": midnight, "week": time.time() - DAYS * 86400, "all": 0}

    def summary(self):
        """По срокам: проекты и модели [имя, токены без чтения кэша, чтение кэша], итоги и с какого дня идёт счёт."""
        if DEMO:
            tot = {s: [sum(r[i] for r in SAMPLE[s]["projects"]) for i in (1, 2)] for s in SAMPLE}
            return {**{s: {**v, "total": tot[s]} for s, v in SAMPLE.items()}, "since": int(time.time()) - 60 * 86400}
        out = {}
        with self.lock:
            for span, since in self._spans().items():
                group = lambda col: [list(r) for r in self.db.execute(
                    f"SELECT {col}, SUM(used), SUM(cache) FROM messages WHERE ts>=? GROUP BY {col} ORDER BY 2 DESC LIMIT 8", (since,))]
                out[span] = {"projects": group("project"), "models": group("model"), "total": list(self.db.execute(
                    "SELECT COALESCE(SUM(used),0), COALESCE(SUM(cache),0) FROM messages WHERE ts>=?", (since,)).fetchone())}
            out["since"] = int(self.db.execute("SELECT COALESCE(MIN(ts),0) FROM messages").fetchone()[0])
        return out

    def totals(self):
        """Для стика: сегодня, 7 дней, всё время и начало счёта. Он спрашивает часто, поэтому считаем не чаще раза в 5 секунд."""
        if not self.ready:
            return None
        at, val = self._totals
        if val is None or time.monotonic() - at > 5:
            s = self.summary()
            val = [s[k]["total"][0] for k in ("today", "week", "all")] + [s["since"]]
            self._totals = (time.monotonic(), val)
        return val
