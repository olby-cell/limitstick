"""Подпись выпуска: создаёт update.json и update.sig рядом с установщиком.

  py installer/sign.py keys                     — один раз создать основной и запасной ключи
  py installer/sign.py release notes.json       — подписать LimitStick-Setup.exe

Секретные ключи лежат вне проекта, в папке limitstick-signing-key пользователя. На GitHub они не попадают.
Нужна библиотека cryptography.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

ROOT = Path(__file__).resolve().parents[1]
SECRET = Path.home() / "limitstick-signing-key"
sys.path.insert(0, str(ROOT / "app"))


def protect(func, data):
    import config
    return config._dpapi(func, data)


def make_keys():
    main, spare = SECRET / "main.key", SECRET / "SPARE-move-to-usb.pem"
    if main.exists():
        sys.exit("ключи уже есть")
    SECRET.mkdir(exist_ok=True)
    public = []
    for path in (main, spare):
        k = rsa.generate_private_key(65537, 3072)
        pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        # основной ключ открывается только в этой учётной записи Windows, запасной хранится на флешке
        path.write_bytes(protect("CryptProtectData", pem) if path == main else pem)
        public.append(k.public_key().public_numbers().n)
    (ROOT / "app/update_keys.py").write_text(
        '"""Открытые ключи для проверки обновлений: основной и запасной. Подписать ими ничего нельзя."""\nKEYS = (\n'
        + "".join(f"    {n:#x},\n" for n in public) + ")\n", "utf-8")
    print("готово, папка:", SECRET.name)


def release(notes):
    import config
    import updates
    exe = ROOT / "LimitStick-Setup.exe"
    data = exe.read_bytes()
    built = json.loads((Path(os.environ.get("LS_WORK") or ROOT / "build") / "built.json").read_text("ascii"))
    if built != {"version": config.VERSION, "sha256": hashlib.sha256(data).hexdigest()}:
        sys.exit("установщик собран не из этой версии, сначала запустите build.py")
    raw = json.dumps({"app": "LimitStick", "version": config.VERSION, "file": exe.name, "size": len(data),
                      "sha256": hashlib.sha256(data).hexdigest(), "notes": json.loads(Path(notes).read_text("utf-8"))},
                     ensure_ascii=False, indent=1).encode()
    key = serialization.load_pem_private_key(protect("CryptUnprotectData", (SECRET / "main.key").read_bytes()), None)
    sig = key.sign(raw, padding.PKCS1v15(), hashes.SHA256())
    assert updates.verify(raw, sig), "подпись не сходится с update_keys.py"
    (ROOT / "update.json").write_bytes(raw)
    (ROOT / "update.sig").write_bytes(sig)
    print("подписано:", config.VERSION)


if __name__ == "__main__":
    make_keys() if sys.argv[1:] == ["keys"] else release(sys.argv[2])
