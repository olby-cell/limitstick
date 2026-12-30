"""Чем занят Codex (ChatGPT): работает или закончил. Источник — журналы задач, которые он пишет на компьютер.

Из журнала берём только начало, конец и остановку задачи, номер и имя папки. Текст переписки не разбираем и не храним.
Вопросов к человеку в журнале нет, поэтому сигнала «нужен ответ» от Codex не бывает.
"""
import json
import os
import time
from datetime import datetime
from pathlib import Path

from config import DEMO, log

FOLDER = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
MARKS = {b'"task_started"': "UserPromptSubmit", b'"task_complete"': "Stop", b'"turn_aborted"': "Interrupt"}
HEAD = 200            # вид события стоит в начале строки; дальше может быть текст, туда не смотрим
RECENT = 1800         # столько молчит журнал, и задачу считаем брошенной
MANY = 300            # старых журналов бывают тысячи: их проверяем реже


def _when(line, now):
    try:
        return min(now, datetime.fromisoformat(json.loads(line)["timestamp"].replace("Z", "+00:00")).timestamp())
    except (ValueError, KeyError, TypeError, AttributeError):
        return now


class CodexWork:
    def __init__(self, state, folder=None, started=None):
        self.state, self.folder = state, folder or FOLDER
        self.started = time.time() if started is None else started
        self.files = {}        # путь -> {pos, sid, cwd}; sid пустой у помощников самого Codex
        self.turn = 0

    def _paths(self):
        found = sorted(self.folder.glob("*/*/*/*.jsonl"), key=lambda p: p.name, reverse=True)
        self.turn += 1
        return found if self.turn % 15 == 1 else found[:MANY] + [p for p in found[MANY:] if (self.files.get(p) or {}).get("sid")]

    @staticmethod
    def _meta(path):
        """Первая строка журнала: номер задачи и папка."""
        with open(path, "rb") as f:
            line = f.readline()
        if not line.endswith(b"\n"):
            return None                              # ещё дописывается
        try:
            d = json.loads(line)["payload"]
            helper = not isinstance(d.get("source"), str)     # проверяющие и другие помощники: это часть чужой задачи
            return {"sid": "" if helper else "codex:" + str(d["id"]), "cwd": str(d.get("cwd") or "")}
        except (ValueError, KeyError, TypeError, AttributeError):
            return {"sid": "", "cwd": ""}

    def _read(self, path, now):
        info = os.stat(path)                         # не из списка папки: у открытого файла там старый размер
        f = self.files.get(path)
        if f is None:
            f = self.files[path] = {"pos": 0 if now - info.st_mtime < RECENT else info.st_size}
        if info.st_size <= f["pos"]:
            f["pos"] = info.st_size
            return
        if "sid" not in f:
            if not (meta := self._meta(path)):
                return
            f.update(meta)
        if not f["sid"]:
            f["pos"] = info.st_size
            return
        with open(path, "rb") as src:
            src.seek(f["pos"])
            while line := src.readline():
                if not line.endswith(b"\n"):
                    break
                f["pos"] += len(line)
                head = line[:HEAD]
                name = next((v for k, v in MARKS.items() if k in head), None) if b'"event_msg"' in head else None
                if name:
                    at = _when(line, now)
                    self.state.event({"hook_event_name": name, "session_id": f["sid"], "cwd": f["cwd"]}, at, "chatgpt", at >= self.started)
        self.state.alive(f["sid"], info.st_mtime)

    def poll_once(self, now=None):
        now = now or time.time()
        for path in self._paths():
            try:
                self._read(path, now)
            except OSError:
                continue                             # убрали или заняли: посмотрим в следующий раз

    def run(self):
        while not DEMO:
            try:
                if self.state.watches("chatgpt") and self.folder.is_dir():
                    self.poll_once()
            except Exception:  # noqa: BLE001 — наблюдение не должно останавливать программу
                log.exception("Журналы Codex")
            time.sleep(2)
