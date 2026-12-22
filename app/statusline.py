"""Строка состояния для Claude Code: показывает лимиты и передаёт их приложению. Ключ не нужен.

Подключается вручную, см. README. Документация: https://code.claude.com/docs/en/statusline
"""
import json
import os
import sys
import time
from pathlib import Path


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except ValueError:
        return
    limits = data.get("rate_limits") or {}
    out = [str((data.get("model") or {}).get("display_name") or "Claude")]
    keep = {"ts": int(time.time())}
    for key, label in (("five_hour", "5h"), ("seven_day", "7d")):
        w = limits.get(key) or {}
        if w.get("used_percentage") is not None:
            keep[key] = {"used_percentage": w["used_percentage"], "resets_at": w.get("resets_at")}
            out.append(f"{label} {100 - round(w['used_percentage'])}%")
    if "five_hour" in keep or "seven_day" in keep:
        folder = Path(os.environ.get("LIMITSTICK_DATA") or Path.home() / ".limitstick")
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f"claude_code.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(keep), "utf-8")
        try:
            os.replace(tmp, folder / "claude_code.json")
        except OSError:
            tmp.unlink(missing_ok=True)
    print(" · ".join(out))


if __name__ == "__main__":
    main()
