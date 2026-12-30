"""Чем занят Claude Code: работает, ждёт ответа, оставил работу в фоне или закончил. Источник — официальные hooks.
Сюда же codexwork.py сообщает о работе Codex (ChatGPT).

Документация: https://code.claude.com/docs/en/hooks
Храним только номер сессии, имя папки и состояние. Текст запросов и команд не сохраняется.
"""
import ctypes
import json
import os
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

from config import DEMO, PORT

SETTINGS = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"
URL = f"http://127.0.0.1:{PORT}/hook"
ASK_TOOLS = "AskUserQuestion|ExitPlanMode"      # эти инструменты сами ждут ответа человека
EVENTS = {
    "UserPromptSubmit": None, "PreToolUse": None, "PostToolUse": None, "PostToolUseFailure": None,
    "PermissionRequest": None, "Notification": "permission_prompt|elicitation_dialog|agent_needs_input",
    "Stop": None, "StopFailure": None, "Interrupt": None, "SessionEnd": None,
}
WORK_TTL, WAIT_TTL, DONE_TTL = 3 * 3600, 3600, 600
CODEX_TTL = 1800      # Codex пишет журнал всё время: молчит полчаса — задачу бросили


def background(d):
    """Сколько фоновых задач ещё идёт. Берём только количество, описания задач не нужны."""
    tasks = d.get("background_tasks")
    over = ("completed", "failed", "killed", "stopped", "cancelled", "canceled", "done", "error")
    return sum(isinstance(t, dict) and str(t.get("status", "running")).lower() not in over for t in tasks) if isinstance(tasks, list) else 0


def idle_seconds():
    """Сколько секунд никто не трогал клавиатуру и мышь."""
    class Info(ctypes.Structure):
        _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]
    i = Info(size=ctypes.sizeof(Info))
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - i.tick) & 0xFFFFFFFF) / 1000


class ClaudeState:
    def __init__(self, settings, idle=idle_seconds):
        self.settings = settings
        self.idle = idle
        self.lock = threading.Lock()
        self.sessions = {}     # номер сессии -> {st, since, started, project, waits: {агент: (время, инструмент)}}
        self.wait_id = self.done_id = self.bg_id = 0
        self.last_seen = 0
        self.on_answer = lambda sid, agent=None: None   # вопрос снят

    def watches(self, svc):
        """Следим ли за этим сервисом. Когда показываем один, то только за ним."""
        s = self.settings
        return (s["work_svc"] if s["show"] == "both" else s["show"]) in (svc, "both")

    def alive(self, sid, now):
        """Задача жива, хотя новых событий нет."""
        with self.lock:
            if s := self.sessions.get(sid):
                s["touch"] = max(s["touch"], now)

    def event(self, d, now=None, svc="claude", loud=True):
        """loud=False: событие было до запуска программы, сигналить о нём поздно."""
        now = now or time.time()
        loud = loud and self.watches(svc)
        name, sid = d.get("hook_event_name"), str(d.get("session_id") or "")
        if not sid or name not in EVENTS:
            return
        agent, tool = str(d.get("agent_id") or ""), str(d.get("tool_name") or "")
        with self.lock:
            self.last_seen = now
            if name in ("SessionEnd", "UserPromptSubmit", "Stop", "StopFailure", "Interrupt"):
                self.on_answer(sid)
            if name == "SessionEnd":
                self.sessions.pop(sid, None)
                return
            s = self.sessions.setdefault(sid, {"st": "work", "since": now, "started": now, "project": "", "waits": {}, "svc": svc})
            cwd = str(d.get("cwd") or "").replace("\\", "/").rstrip("/")
            s["project"] = "" if "scratch-workspaces" in cwd else cwd.split("/")[-1][:24]
            s["touch"] = now
            asks = tool in ASK_TOOLS.split("|")
            if name == "UserPromptSubmit":
                s.update(st="work", since=now, started=now, waits={})
            elif name in ("PermissionRequest", "Notification") or (name == "PreToolUse" and asks):
                if not s["waits"]:
                    self.wait_id += loud
                    s.update(st="wait", since=now, before="bg" if s["st"] == "bg" else "work")
                    s["waits"][agent] = (now, tool)
                elif name != "Notification":      # напоминание о том же вопросе новым не считаем
                    s["waits"].setdefault(agent, (now, tool))
            elif name in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
                w = s["waits"].get(agent)
                # другой инструмент из той же пачки не означает, что на вопрос уже ответили
                if w and (now - w[0] > 3 if name == "PreToolUse" else w[1] in ("", tool)):
                    del s["waits"][agent]
                    self.on_answer(sid, agent)
                if s["waits"]:
                    return
                if s["st"] == "wait":
                    s.update(st=s.pop("before", "work"), since=now)
                # действия фонового помощника не значат, что основной Claude снова отвечает
                if s["st"] != "work" and not (agent and s["st"] == "bg"):
                    s.update(st="work", since=now)
            elif name in ("Stop", "StopFailure"):
                bg, was = background(d), s.pop("bg_since", None)
                long = now - s["started"] >= self.settings["done_min"]
                if bg:                               # ответ готов, но работа ещё идёт
                    if s["st"] != "bg" and (long or not was):
                        self.bg_id += loud
                    s.update(st="bg", since=now, bg=bg, bg_since=was or s["started"], waits={})
                    return
                if s["st"] != "done" and (long or was):   # после фоновой работы «готово» звучит всегда
                    self.done_id += loud
                s.update(st="done", since=now, took=round(now - (was or s["started"])), waits={})
            elif name == "Interrupt":
                s.pop("bg_since", None)
                s.update(st="idle", since=now, waits={})

    def answered(self, sid, agent):
        """На вопрос ответили: стиком или в окне Claude."""
        with self.lock:
            s = self.sessions.get(sid)
            if s and s["waits"].pop(agent, None) and not s["waits"]:
                s.update(st=s.pop("before", "work"), since=time.time())

    def summary(self, now=None):
        now = now or time.time()
        if DEMO:  # работает 30 с, ждёт ответа 10 с, в фоне 8 с, готово 12 с
            n, t = divmod(int(now), 60)
            st, sec = ("work", 160 + t) if t < 30 else ("wait", t - 30) if t < 40 else ("bg", 160 + t) if t < 48 else ("done", 208)
            svc = "chatgpt" if self.watches("chatgpt") and (n % 2 or not self.watches("claude")) else "claude"
            if svc == "chatgpt" and st in ("wait", "bg"):       # таких сигналов от Codex нет
                st, sec = "work", 160 + t
            return {"st": st, "svc": svc, "sec": sec, "project": "online-shop", "count": 1 if st != "done" else 0,
                    "repeat": st == "wait", "wait_id": n + (t >= 30), "bg_id": n + (t >= 40),
                    "done_id": n + (t >= 48), "bg": int(st == "bg"),
                    "done": {"svc": svc, "project": "online-shop", "sec": 208, "ago": t - 48} if st == "done" else None}
        ttl = {"work": WORK_TTL, "wait": WAIT_TTL, "bg": WORK_TTL, "done": DONE_TTL, "idle": 0}
        with self.lock:
            for k in [k for k, s in self.sessions.items() if now - s["touch"] > WORK_TTL]:
                del self.sessions[k]
            live = [s for s in self.sessions.values() if s["st"] != "idle" and self.watches(s["svc"])
                    and now - s["touch"] < (CODEX_TTL if s["svc"] == "chatgpt" and s["st"] == "work" else ttl[s["st"]])]
            best = min(live, key=lambda s: (("wait", "work", "bg", "done").index(s["st"]), -s["since"]), default=None)
            out = {"st": best["st"] if best else "idle", "svc": best["svc"] if best else "claude" if self.watches("claude") else "chatgpt", "wait_id": self.wait_id, "done_id": self.done_id,
                   "bg_id": self.bg_id, "done": None, "bg": sum(s["bg"] for s in live if s["st"] == "bg"), "repeat": False,
                   "sec": 0, "project": "", "count": sum(s["st"] in ("work", "wait") for s in live)}
            if best:
                start = {"work": best["started"], "bg": best.get("bg_since")}.get(best["st"]) or best["since"]
                out.update(project=best["project"], sec=best.get("took", 0) if best["st"] == "done" else int(now - start))
            # закончить могла и не та сессия, которая сейчас на экране: стик сообщит о ней отдельно
            last = max((s for s in live if s["st"] == "done"), key=lambda s: s["since"], default=None)
            if last:
                out["done"] = {"svc": last["svc"], "project": last["project"], "sec": last.get("took", 0), "ago": max(0, int(now - last["since"]))}
            waiting = [s["since"] for s in live if s["st"] == "wait"]
        if waiting:
            # человек подошёл к компьютеру после вопроса — больше не пищим
            here = self.settings["stop_when_here"] and self.idle() < now - max(waiting) - 1
            out["repeat"] = not here
        return out


# ---------- подключение к Claude Code ----------
def _parse(text):
    data = json.loads(text or "{}")
    hooks = data.get("hooks", {}) if isinstance(data, dict) else None
    if not isinstance(hooks, dict) or not all(isinstance(v, list) for v in hooks.values()):
        raise ValueError("settings.json")
    return data


def _text():
    try:
        return SETTINGS.read_text("utf-8-sig")
    except FileNotFoundError:
        return ""


def _read():
    return _parse(_text())


def _is_ours(h):
    return isinstance(h, dict) and h.get("type") == "http" and str(h.get("url", "")).endswith("/hook") \
        and "X-LimitStick" in (h.get("headers") or {})


def _without_ours(data):
    hooks = {}
    for event, groups in data.get("hooks", {}).items():
        keep = []
        for g in groups if isinstance(groups, list) else []:
            inner = g.get("hooks") if isinstance(g, dict) else None
            if not isinstance(inner, list) or not any(map(_is_ours, inner)):
                keep.append(g)
            elif rest := [h for h in inner if not _is_ours(h)]:
                keep.append({**g, "hooks": rest})
        if keep or not isinstance(groups, list):
            hooks[event] = keep if isinstance(groups, list) else groups
    out = {k: v for k, v in data.items() if k != "hooks"}
    return {**out, "hooks": hooks} if hooks else out


def _change(func):
    """Меняет настройки, не теряя чужих правок: если файл успели изменить, начинаем заново. Без нужды файл не трогаем."""
    for _ in range(5):
        text = _text()
        data = _parse(text)
        new = func(data)
        if new == data:
            return
        target = SETTINGS.resolve()                      # файл может быть ссылкой, сохраняем её
        target.parent.mkdir(parents=True, exist_ok=True)
        copy = SETTINGS.with_name("settings.before-limitstick.json")
        if text and not copy.exists():                   # настройки, какими они были до LimitStick
            copy.write_text(text, "utf-8")
        tmp = target.with_name("settings.limitstick.tmp")
        tmp.write_text(json.dumps(new, ensure_ascii=False, indent=2), "utf-8")
        if _text() == text:
            return os.replace(tmp, target)
        tmp.unlink()
        time.sleep(0.2)
    raise OSError("settings.json занят")


def connected(answers=False):
    """answers — подключено так, что стик успеет ответить на запрос разрешения."""
    try:
        hooks = _read().get("hooks", {})
    except (OSError, ValueError):
        return False
    return all(any(_is_ours(h) and h["url"] == URL and (not answers or e != "PermissionRequest" or h.get("timeout") == 600) for g in hooks.get(e, []) if isinstance(g, dict) for h in g.get("hooks", []))
               for e in EVENTS)


def _with_ours(data):
    data = _without_ours(data)
    hooks = dict(data.get("hooks", {}))
    for event, matcher in EVENTS.items():
        ours = {"hooks": [{"type": "http", "url": URL, "timeout": 600 if event == "PermissionRequest" else 3, "headers": {"X-LimitStick": "1"}}]}
        hooks[event] = [*hooks.get(event, []), {"matcher": matcher, **ours} if matcher else ours]
    return {**data, "hooks": hooks}


def connect():
    """Добавляет наши hooks в настройки Claude Code. Чужие настройки не меняются, рядом остаётся копия."""
    if not connected(True):
        _change(_with_ours)


def disconnect():
    _change(_without_ours)


# ---------- лимиты без ключа: строка состояния Claude Code ----------
def _statusline_command():
    if getattr(sys, "frozen", False):
        path = Path(sys.executable).with_name("limitstick-statusline.exe")
        return f'"{path.as_posix()}"'
    return f'py "{Path(__file__).with_name("statusline.py").as_posix()}"'


def _our_statusline(data):
    s = data.get("statusLine")
    cmd = str(s.get("command", "")) if isinstance(s, dict) else ""
    return cmd == _statusline_command() or "limitstick-statusline.exe" in cmd


def connect_statusline():
    def add(data):
        if data.get("statusLine") and not _our_statusline(data):
            raise FileExistsError("statusLine")     # у человека уже своя строка состояния
        return {**data, "statusLine": {"type": "command", "command": _statusline_command()}}
    _change(add)


def disconnect_statusline():
    _change(lambda data: {k: v for k, v in data.items() if k != "statusLine"} if _our_statusline(data) else data)
