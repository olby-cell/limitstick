"""Откуда берутся лимиты: claude.ai (session key) или Claude Code (строка состояния)."""
import json
import math
import random
import time
from datetime import datetime

from config import DATA

CLAUDE_CODE_FILE = DATA / "claude_code.json"
HEADERS = {
    "accept": "application/json",
    "accept-language": "en-US,en;q=0.9",
    "anthropic-client-platform": "web_claude_ai",
    "content-type": "application/json",
    "origin": "https://claude.ai",
    "referer": "https://claude.ai/settings/usage",
}


class FetchError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


def to_epoch(value):
    """ISO-строка или секунды -> секунды. Округляем до минуты: сервер отдаёт время с дрожанием ±1 с."""
    if not value:
        return 0
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    return int(round(value / 60) * 60)


def reading(five, week, five_field, now, ts=None):
    """Общий вид данных для всех источников. Прошедшее окно считается пустым."""
    def part(w):
        w = w or {}
        used, reset = float(w.get(five_field) or 0), to_epoch(w.get("resets_at"))
        return (0.0, 0) if reset and reset <= now else (min(used, 100.0), reset)
    s, w = part(five), part(week)
    return {"session_used": s[0], "session_reset": s[1], "week_used": w[0], "week_reset": w[1], "ts": int(ts or now)}


class KeySource:
    name = "key"

    def __init__(self, key):
        self.key = key
        self.org = None

    def _get(self, url):
        from curl_cffi import requests
        try:
            r = requests.get(url, headers=HEADERS, cookies={"sessionKey": self.key}, impersonate="chrome", timeout=20)
        except Exception as e:
            raise FetchError("net", f"claude.ai недоступен: {type(e).__name__}")
        if r.status_code == 200:
            try:
                return r.json()
            except ValueError:
                raise FetchError("http", "claude.ai ответил не в формате JSON")
        low = r.text[:2000].lower()
        if "just a moment" in low or "cf-chl" in low or "cloudflare" in low:
            raise FetchError("cloudflare", f"HTTP {r.status_code}: Cloudflare")
        if r.status_code in (401, 403):
            raise FetchError("cookie", f"HTTP {r.status_code}: ключ не принят")
        if r.status_code == 429:
            raise FetchError("busy", "HTTP 429: слишком частые запросы")
        raise FetchError("http", f"HTTP {r.status_code}")

    def fetch(self):
        if not self.org:
            orgs = self._get("https://claude.ai/api/organizations")
            chat = [o for o in orgs if "chat" in (o.get("capabilities") or [])]
            if not orgs:
                raise FetchError("cookie", "у аккаунта нет организаций")
            self.org = (chat or orgs)[0]["uuid"]
        u = self._get(f"https://claude.ai/api/organizations/{self.org}/usage")
        return reading(u.get("five_hour"), u.get("seven_day"), "utilization", time.time())


class ClaudeCodeSource:
    """Официальный способ без ключа: app/statusline.py сохраняет то, что передаёт Claude Code."""
    name = "claude_code"

    def fetch(self):
        try:
            d = json.loads(CLAUDE_CODE_FILE.read_text("utf-8"))
            return reading(d.get("five_hour"), d.get("seven_day"), "used_percentage", time.time(), d["ts"])
        except FileNotFoundError:
            raise FetchError("no_source", "Claude Code ещё не прислал данные")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            raise FetchError("other", f"данные Claude Code не прочитаны: {type(e).__name__}")


class DemoSource:
    """Выдуманные данные для показа. Панель и стик помечают их словом DEMO."""
    name = "demo"

    def __init__(self, shift=0):
        self.shift = shift           # у ChatGPT свои выдуманные числа

    def at(self, t):
        x = int(t) + self.shift
        return {"session_used": demo_used(x), "session_reset": (x // 18000 + 1) * 18000 - self.shift,
                "week_used": demo_week(x), "week_reset": (x // 604800 + 1) * 604800 - self.shift, "ts": int(t)}

    def fetch(self):
        return self.at(time.time())


def demo_used(t):
    start = int(t) // 18000 * 18000
    rnd = random.Random(start)
    hour = time.localtime(start + 9000).tm_hour
    peak = rnd.uniform(55, 118) if 9 <= hour <= 23 else rnd.uniform(0, 12)
    x = (t - start) / 18000
    return round(min(100.0, peak * (x + 0.06 * math.sin(x * 14)) if x > 0.02 else 0.0), 1)


def demo_week(t):
    start = int(t) // 604800 * 604800
    return round(min(100.0, 82 * ((t - start) / 604800) ** 0.9), 1)
