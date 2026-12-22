"""Какие проекты расходуют токены: счётчики из локальных журналов Claude Code.

Берём только числа, модель и имя папки. Текст переписки не сохраняется и никуда не отправляется.
"""
import json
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
                    "models": [["claude-opus", 415000, 5000000]]}}
ROOT = Path.home() / ".claude" / "projects"
DAYS = 7


class Projects:
    def __init__(self, root=ROOT):
        self.root = root
        self.lock = threading.Lock()
        self.offsets = {}
        self.items = {}  # id сообщения -> (ts, проект, модель, вход, выход, запись кэша, чтение кэша)

    def scan(self):
        since = time.time() - DAYS * 86400
        if self.root.is_dir():
            for path in self.root.rglob("*.jsonl"):
                try:
                    st = path.stat()
                    pos = self.offsets.get(path, 0)
                    if st.st_mtime < since or st.st_size == pos:
                        continue
                    self._read(path, 0 if st.st_size < pos else pos)
                except OSError:
                    continue
        with self.lock:
            self.items = {k: v for k, v in self.items.items() if v[0] >= since}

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
                    found[m["id"]] = (ts, name, str(m.get("model") or ""), *(
                        int(u.get(k) or 0) for k in ("input_tokens", "output_tokens",
                                                     "cache_creation_input_tokens", "cache_read_input_tokens")))
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
        with self.lock:
            self.items.update(found)
        self.offsets[path] = pos

    def summary(self):
        if DEMO:
            return SAMPLE
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        with self.lock:
            items = list(self.items.values())

        def group(rows, idx):
            out = {}
            for r in rows:
                g = out.setdefault(r[idx], [0, 0])
                g[0] += r[3] + r[4] + r[5]
                g[1] += r[6]
            return sorted(([k, *v] for k, v in out.items()), key=lambda x: -x[1])[:8]
        today = [r for r in items if r[0] >= midnight]
        return {"week": {"projects": group(items, 1), "models": group(items, 2)},
                "today": {"projects": group(today, 1), "models": group(today, 2)}}
