"""Настройки, папка с данными и зашифрованное хранение session key."""
import ctypes
import json
import logging
import os
import threading
from ctypes import wintypes
from pathlib import Path

VERSION = "4.1"
DEMO = os.environ.get("LIMITSTICK_DEMO") == "1"
PORT = int(os.environ.get("LIMITSTICK_PORT", 8770))
DISCOVERY_PORT = int(os.environ.get("LIMITSTICK_DISCOVERY_PORT", 8771))

# Данные лежат вне папки проекта: ключ не попадёт ни в архив, ни на GitHub, ни в OneDrive
DATA = Path(os.environ.get("LIMITSTICK_DATA") or Path.home() / ".limitstick")
_old = Path.home() / ".claude_limit"  # так папка называлась до переименования в LimitStick
if "LIMITSTICK_DATA" not in os.environ and _old.is_dir() and not DATA.exists():
    _old.rename(DATA)
if DEMO:
    DATA = DATA / "demo"
DATA.mkdir(parents=True, exist_ok=True)

log = logging.getLogger("limitstick")

# имя: (значение по умолчанию, проверка)
SCHEMA = {
    "lang":          ("ru",   ("ru", "en")),
    "source":        ("auto", ("auto", "key", "claude_code")),
    "show":          ("claude", ("claude", "chatgpt", "both")),   # чьи лимиты показывать
    "pip_svc":       ("both", ("claude", "chatgpt", "both")),     # когда показываем оба: чей лимит у Пипа
    "work_svc":      ("both", ("claude", "chatgpt", "both")),     # чью работу показывает Пип и о чьей сигналит стик
    "graph_svc":     ("both", ("claude", "chatgpt", "both")),     # и на графиках
    "notify":        (True,   bool),
    "warn1":         (20,     (5, 90)),
    "warn2":         (10,     (1, 50)),
    "warn_forecast": (True,   bool),
    "week1":         (20,     (5, 90)),       # недельный лимит
    "week2":         (10,     (1, 50)),
    "check_updates": (True,   bool),
    "hooks":         (False,  bool),          # сигналы подключены к Claude Code, пока приложение работает
    "phone":         (False,  bool),          # страница для телефона, меняется только через /api/phone
    "phone_approve": (False,  bool),          # отвечать с телефона на запросы разрешения, тоже только через /api/phone
    "phone_control": (True,   bool),          # менять настройки и управлять стиком с телефона, тоже только через /api/phone
    "bright":        (128,    (10, 255)),
    "dim_after":     (0,      (0, 3600)),     # сек, 0 — не притухать
    "sound":         (True,   bool),
    "volume":        (255,    (0, 255)),
    "quiet_from":    (23,     (0, 23)),
    "quiet_to":      (8,      (0, 23)),
    "offline":       ("off",  ("off", "clock")),
    "motion_wake":   (True,   bool),
    "screens":       (4095,   (1, 4095)),     # какие экраны листаются, по биту на экран
    "screens_known": (12,     (12, 12)),      # сколько экранов было, когда настройки сохраняли: новые включаем сами
    "pc_items":      (31,     (1, 31)),       # видеокарта, её температура и память, процессор, ОЗУ
    "pip_set":       ("mix",  ("mix", "seed", "wheel", "jar")),   # сценки Пипа: классика, семечка, колесо, банка
    "party_sec":     (10,     (3, 600)),      # сколько Пип радуется, потом засыпает
    "done_min":      (15,     (0, 3600)),     # о коротких ответах не сигналим, сек
    "approve":       (True,   bool),          # разрешать и запрещать кнопками связанного стика
    "approve_quick": (True,   bool),          # M5 разрешает сразу, не открывая описание
    "pc_awake":      (True,   bool),          # нагрузка и часы не притухают
    "stop_when_here": (True,  bool),          # не повторять, если человек уже за компьютером
}
# сигналы: свой набор настроек для каждого события
SOUNDS = ("off", "double", "triple", "squeak", "melody", "bells", "rise", "drop")
for _ev, _sound, _repeat in (("wait", "double", 10), ("done", "melody", 0), ("limit", "bells", 0), ("uac", "triple", 10), ("bg", "drop", 0)):
    SCHEMA.update({
        _ev + "_sound":  (_sound,  SOUNDS),
        _ev + "_vol":    (100,     (5, 100)),     # % от общей громкости
        _ev + "_screen": (True,    bool),
        _ev + "_repeat": (_repeat, (0, 600)),     # сек, 0 — один раз
        _ev + "_night":  (False,   bool),         # звучать и в тихие часы
    })
# это можно менять кнопками стика; ключ и источник данных по сети не меняются
STICK_KEYS = {"show", "pip_svc", "graph_svc", "work_svc", "bright", "dim_after", "motion_wake", "sound", "volume", "offline", "screens", "pc_items", "pc_awake", "pip_set", "party_sec", "stop_when_here", "lang"} | {
    k for k in SCHEMA if k.split("_")[0] in ("wait", "done", "limit", "uac", "bg")}

# это видно и меняется с телефона
PHONE_KEYS = STICK_KEYS | {"notify", "warn1", "warn2", "week1", "week2", "warn_forecast", "done_min", "quiet_from", "quiet_to"}


def _valid(rule, value):
    if rule is bool:
        return isinstance(value, bool)
    if isinstance(rule[0], str):
        return value in rule
    return isinstance(value, int) and not isinstance(value, bool) and rule[0] <= value <= rule[1]


class Settings:
    def __init__(self, path=DATA / "settings.json"):
        self.path = path
        self.lock = threading.Lock()
        self.values = {k: v[0] for k, v in SCHEMA.items()}
        try:
            saved = json.loads(path.read_text("utf-8"))
            self.values.update({k: v for k, v in saved.items() if k in SCHEMA and _valid(SCHEMA[k][1], v)})
            if "screens" in saved:                    # «Токены» появились в 4.0, «ChatGPT» в 4.1
                known = saved.get("screens_known", 10)
                for bit in range(known if isinstance(known, int) and known >= 10 else 10, SCHEMA["screens_known"][0]):
                    self.values["screens"] |= 1 << bit
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as e:
            log.warning("Настройки не прочитаны, беру стандартные: %s", e)

    def __getitem__(self, key):
        return self.values[key]

    def update(self, changes):
        """Меняет настройки. ValueError, если хоть одно значение не подходит."""
        if not isinstance(changes, dict):
            raise ValueError("settings")
        for k, v in changes.items():
            if k not in SCHEMA or not _valid(SCHEMA[k][1], v):
                raise ValueError(k)
        with self.lock:
            new = {**self.values, **changes}
            for lo, hi in (("warn2", "warn1"), ("week2", "week1")):
                if new[lo] >= new[hi]:
                    raise ValueError(lo)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(new, ensure_ascii=False, indent=2), "utf-8")
            os.replace(tmp, self.path)
            self.values = new


# ---------- session key: шифрование Windows (DPAPI), открыть может только этот пользователь ----------
class _Blob(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("pb", ctypes.POINTER(ctypes.c_char))]


def _dpapi(func_name, data):
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), _Blob()
    func = getattr(ctypes.windll.crypt32, func_name)
    if not func(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise OSError("DPAPI: " + str(ctypes.GetLastError()))
    try:
        return ctypes.string_at(dst.pb, dst.cb)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(dst.pb, ctypes.c_void_p))


SECRET = DATA / "secret.bin"


def clean_key(raw):
    key = str(raw or "").strip().strip("\"'").strip()
    if key.lower().startswith("sessionkey="):
        key = key[11:]
    if not key.startswith("sk-ant-sid") or not key.isascii() or any(c.isspace() or c == ";" for c in key):
        return None
    return key


def save_key(key):
    tmp = SECRET.with_suffix(".tmp")
    tmp.write_bytes(_dpapi("CryptProtectData", key.encode()))
    os.replace(tmp, SECRET)


def load_key():
    try:
        return _dpapi("CryptUnprotectData", SECRET.read_bytes()).decode()
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        log.warning("Ключ не расшифрован: %s", e)
        return None


def delete_key():
    SECRET.unlink(missing_ok=True)
