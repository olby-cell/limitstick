"""Ответ на запрос разрешения кнопками стика.

Wi-Fi может быть открытым, поэтому стик и компьютер один раз обмениваются ключом по USB. По сети вопрос идёт
зашифрованным и подписанным, а ответ принимается только с верной подписью и только один раз.
Тексты вопросов живут в памяти, пока на них не ответили, и на диск не пишутся.
"""
import hashlib
import hmac
import json
import re
import secrets
import select
import socket
import threading
import time
import unicodedata

import config
from config import DATA, log

PAIR = DATA / "pair.bin"
STICK_USB = {(0x1A86, 0x55D4), (0x0403, 0x6001)}   # Plus2 и Plus
MAX_TEXT = 600
PHONE_TEXT = 12000
PHONE_SEEN = 20                  # телефон спрашивает раз в 2 с, пока страница открыта
HOLD = 590                       # Claude Code ждёт hook до 600 с
ASK_TOOLS = ("AskUserQuestion", "ExitPlanMode")

TEXT = {
    "ru": {"run": "Запустить команду", "edit": "Изменить файл", "write": "Записать файл", "read": "Прочитать файл",
           "web": "Открыть сайт", "search": "Искать в интернете", "tool": "Инструмент", "question": "Вопрос", "plan": "Проверьте план",
           "deny": "Пользователь отклонил это действие кнопкой на LimitStick.", "cut": "... текст длинный, целиком он на компьютере"},
    "en": {"run": "Run a command", "edit": "Edit a file", "write": "Write a file", "read": "Read a file",
           "web": "Open a site", "search": "Search the web", "tool": "Tool", "question": "Question", "plan": "Review the plan",
           "deny": "The user rejected this action with a button on LimitStick.", "cut": "... the text is long, see all of it on the PC"},
}


def mac(key, kind, rid, data):
    return hmac.new(key, kind + bytes.fromhex(rid) + data, hashlib.sha256).digest()


def crypt(key, rid, data):
    """Поток из HMAC-SHA256: номер запроса случайный и не повторяется, поэтому не повторяется и поток."""
    out = bytearray()
    for i in range(0, len(data), 32):
        block = mac(key, b"enc", rid, (i // 32).to_bytes(4, "big"))
        out += bytes(a ^ b for a, b in zip(data[i:i + 32], block))
    return bytes(out)


def _change(inp):
    """Правка для телефона: места хватает и на старый текст, и на новый."""
    if isinstance(inp.get("old_string"), str) and isinstance(inp.get("new_string"), str) and not inp.get("edits"):
        rows = [p + x for p, k in (("- ", "old_string"), ("+ ", "new_string")) for x in inp[k].split("\n")]
        return ("replace_all\n" if inp.get("replace_all") else "") + "\n".join(rows)
    return json.dumps(inp, ensure_ascii=False, indent=1)


def describe(tool, inp, cwd="", lang="ru", phone=False):
    """Заголовок, текст и можно ли разрешить со стика или телефона (нельзя, если текст не поместился целиком)."""
    limit = PHONE_TEXT if phone else MAX_TEXT
    t, inp = TEXT[lang], inp if isinstance(inp, dict) else {}
    get = lambda k: str(inp.get(k) or "")
    path = get("file_path") or get("notebook_path") or get("path")
    if cwd and path.lower().startswith(cwd.lower().rstrip("\\/") + "\\"):
        path = path[len(cwd.rstrip("\\/")) + 1:]
    allow = True
    if tool in ("Bash", "PowerShell"):
        title, text = t["run"], (get("description") + "\n\n" if get("description") else "") + get("command")
    elif tool in ("Edit", "MultiEdit", "NotebookEdit"):
        title, text = t["edit"], path + "\n\n" + (_change(inp) if phone else get("new_string") or get("new_source"))
    elif tool == "Write":
        title, text = t["write"], path + "\n\n" + get("content")
    elif tool == "Read":
        title, text = t["read"], path
    elif tool == "WebFetch":
        title, text = t["web"], get("url")
    elif tool == "WebSearch":
        title, text = t["search"], get("query")
    elif tool == "AskUserQuestion":
        title, allow = t["question"], False
        qs = [q for q in inp.get("questions") or [] if isinstance(q, dict)]
        text = "\n\n".join(str(q.get("question", "")) + "".join(
            "\n- " + str(o.get("label", "")) for o in q.get("options") or [] if isinstance(o, dict)) for q in qs)
    elif tool == "ExitPlanMode":
        title, text, allow = t["plan"], get("plan"), False
    else:
        title = t["tool"]
        text = tool.replace("mcp__", "").replace("__", ": ") + "\n\n" + json.dumps(inp, ensure_ascii=False)
    # в шрифте стика есть латиница и кириллица; остальное показываем знаком вопроса, а не прячем
    if phone:                                  # невидимые знаки и смену направления текста показываем, а не прячем
        text = "".join(c if c == "\n" or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs", "Zl", "Zp") else "\ufffd"
                       for c in text.replace("\r\n", "\n").replace("\t", "  ")).strip()
    else:
        text = re.sub(r"[^\n\x20-\x7eЀ-џ]", "?", text.replace("\r", "").replace("\t", "  ").replace("—", "-").replace("–", "-")
                  .replace("«", '"').replace("»", '"').replace("…", "...")).strip()
    if len(text) > limit:
        text, allow = text[:limit].rstrip() + "\n" + t["cut"], False
    return title, text, allow


def _hosted(transcript):
    """Приложение Claude и VS Code принимают ответ hook параллельно со своим окном, про терминал это не обещано."""
    try:
        with open(transcript, encoding="utf-8") as f:
            for _ in range(60):
                m = re.search(r'"entrypoint":"([^"]+)"', f.readline())
                if m:
                    return m.group(1) != "cli"
    except (OSError, ValueError, TypeError):
        pass
    return False


def _closed(conn):
    try:
        return bool(select.select([conn], [], [], 0)[0]) and conn.recv(1, socket.MSG_PEEK) == b""
    except OSError:
        return True


class Approvals:
    def __init__(self, settings, claude, stick_online):
        self.settings, self.claude, self.stick_online = settings, claude, stick_online
        self.lock = threading.Lock()
        self.items = []
        self.phone_seen = 0.0
        self.key = self._load()
        claude.on_answer = self.forget

    # ---------- ключ ----------
    def _load(self):
        try:
            key = config._dpapi("CryptUnprotectData", PAIR.read_bytes())
            return key if len(key) == 32 else None
        except FileNotFoundError:
            return None
        except OSError as e:
            log.warning("Ключ стика не расшифрован: %s", e)
            return None

    def pair(self):
        """Передаёт стику новый ключ по USB. Возвращает код ошибки или None."""
        import serial
        from serial.tools import list_ports
        port = next((p.device for p in list_ports.comports() if (p.vid, p.pid) in STICK_USB), None)
        if not port:
            return "no_usb"
        key = secrets.token_bytes(32)
        s = serial.Serial(None, 921600, timeout=0.5, write_timeout=2)
        s.port, s.dtr, s.rts = port, False, False   # без перезагрузки стика
        try:
            with s:
                for _ in range(3):
                    s.reset_input_buffer()
                    s.write(b"K" + key.hex().encode() + b"\n")
                    end = time.monotonic() + 2
                    while time.monotonic() < end:
                        if b"KEY OK" in s.readline():
                            PAIR.write_bytes(config._dpapi("CryptProtectData", key))
                            self.key = key
                            log.info("Стик связан по USB")
                            return None
        except (OSError, serial.SerialException) as e:
            log.warning("Связь по USB: %s", type(e).__name__)
            return "usb_busy"
        return "no_reply"

    def unpair(self):
        PAIR.unlink(missing_ok=True)
        self.key = None

    # ---------- вопросы ----------
    def _add(self, d):
        rid = secrets.token_hex(16)
        title, text, allow = describe(str(d.get("tool_name") or ""), d.get("tool_input"), str(d.get("cwd") or ""), self.settings["lang"])
        info = d.get("tool_name") in ASK_TOOLS
        key, net = self.key, None
        if key:
            box = crypt(key, rid, json.dumps({"t": title, "x": text, "ok": allow, "info": info}, ensure_ascii=False).encode())
            net = {"id": rid, "box": box.hex(), "mac": mac(key, b"ask", rid, box).hex()}
        cwd = str(d.get("cwd") or "")
        full = describe(str(d.get("tool_name") or ""), d.get("tool_input"), cwd, self.settings["lang"], True)
        phone = {"id": rid, "title": full[0], "text": full[1], "allow": full[2], "info": info,
                 "project": "" if "scratch-workspaces" in cwd else cwd.replace("\\", "/").rstrip("/").split("/")[-1][:40]}
        item = {"id": rid, "who": (str(d.get("session_id") or ""), str(d.get("agent_id") or "")), "allow": allow, "decision": None,
                "done": threading.Event(), "at": time.time(), "net": net, "phone": phone}
        with self.lock:
            self.items.append(item)
        return item

    def _drop(self, item):
        with self.lock:
            if item in self.items:
                self.items.remove(item)

    def forget(self, sid, agent=None):
        """На вопрос ответили на компьютере или сессия пошла дальше."""
        with self.lock:
            gone = [i for i in self.items if i["who"][0] == sid and agent in (None, i["who"][1])]
            self.items = [i for i in self.items if i not in gone]
        for i in gone:
            i["done"].set()

    def current(self):
        with self.lock:
            self.items = [i for i in self.items if time.time() - i["at"] < 3600]
            return next((i["net"] for i in self.items if i["net"]), None) if self.key and self.settings["approve"] else None

    def phone_on(self):
        return all(self.settings[k] for k in ("phone", "phone_control", "phone_approve"))

    def phone_items(self):
        self.phone_seen = time.time()
        with self.lock:
            return [i["phone"] for i in self.items if not i["decision"] and time.time() - i["at"] < 3600][:10]

    def answer(self, rid, decision, sign):
        """Ответ стика. Подпись проверяется до всего остального."""
        if not self.key or decision not in ("allow", "deny") or not re.fullmatch(r"[0-9a-f]{32}", rid):
            return False
        if not hmac.compare_digest(mac(self.key, b"ans", rid, decision.encode()).hex().encode(), sign.encode()):
            log.warning("Ответ стика с неверной подписью отклонён")
            return False
        return self.decide(rid, decision, "stick")

    def decide(self, rid, decision, who):
        """Принимается только первый ответ, а разрешить можно лишь то, что показано целиком."""
        with self.lock:
            item = next((i for i in self.items if i["id"] == rid), None)
            allow = item and (item["phone"]["allow"] if who == "phone" else item["allow"])
            if not item or item["decision"] or item["phone"]["info"] or (decision == "allow" and not allow):
                return False
            item["decision"], item["by"] = decision, who
        item["done"].set()
        return True

    def handle(self, d, conn):
        """Держит запрос разрешения, пока на него не ответят. Возвращает ответ для Claude Code или None."""
        name, tool = d.get("hook_event_name"), str(d.get("tool_name") or "")
        stick, phone = self.key and self.settings["approve"] and self.stick_online(), self.phone_on()
        if not stick and not phone:
            return None
        if name == "PreToolUse" and tool in ASK_TOOLS:
            self._add(d)                      # только показать: отвечать нужно на компьютере
            return None
        if name != "PermissionRequest" or tool in ASK_TOOLS:
            return None
        hosted, start = _hosted(d.get("transcript_path")), time.time()
        if not stick and not hosted and start - self.phone_seen > PHONE_SEEN:
            return None                       # терминал ждал бы зря: страница на телефоне закрыта
        item = self._add(d)
        try:
            while not item["done"].wait(0.3):
                if _closed(conn):             # ответили на компьютере
                    self.claude.answered(*item["who"])
                    return None
                now = time.time()
                if now - start > HOLD or not hosted and self.claude.idle() < now - start - 1:
                    return None               # в терминале не задерживаем человека, который уже подошёл
        finally:
            self._drop(item)
        if not item["decision"]:
            return None
        self.claude.answered(*item["who"])
        out = {"behavior": item["decision"]}
        if item["decision"] == "deny":
            out["message"] = TEXT[self.settings["lang"]]["deny"]
        log.info("Ответ %s: %s", "с телефона" if item["by"] == "phone" else "со стика", item["decision"])
        return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": out}}
