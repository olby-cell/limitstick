# Contributing

Enthusiasts are welcome here, and new devices most of all. You don't have to write code: testing, translations, ideas and good bug reports help just as much. English and Russian are both fine.

## Help wanted

- **M5StickC Plus:** the firmware builds but nobody has run it yet. Buttons, power off and battery are the likely trouble spots.
- **Other boards:** M5StickS3, M5Stack Core and CoreS3, LilyGO, Waveshare, round screens.
- **The phone page:** checks on different phones, tablets and browsers.
- **AMD and Intel graphics:** load and temperature. Only NVIDIA is supported now.
- **macOS and Linux:** the app is Windows-only for now.

## How it fits together

The computer does the work, the stick only shows it. The stick asks `http://<pc>:8770/usage` every few seconds and gets one JSON answer with limits, Claude's state, PC load and settings. It finds the computer by itself: it broadcasts `LIMITSTICK?` over UDP port 8771 and the app replies `LIMITSTICK:8770`. A new device needs only that, a screen and Wi-Fi.

Try the answer without a stick: run `demo.bat` and type `localhost:8770/usage` in the browser address bar.

| Path | What it is |
|---|---|
| `app/` | Windows app: limits, Claude state, dashboard, updates |
| `phone.html`, `m/*.js`, `pip.js`, `phone.py`, `qr.py` in `app/` | the phone page and its tabs, Pip for the browser, the encrypted exchange, the QR code |
| `firmware/limitstick/limitstick.ino` | network, buttons, settings |
| `pip.h`, `scenes.h` | the hamster and his scenes |
| `screens.h`, `menu.h`, `ask.h`, `sound.h` | screens, menu, answers, melodies |
| `portal.h`, `usb.h` | Wi-Fi setup from a phone and over USB |
| `installer/` | the installer; `make.py` runs the tests and builds everything |
| [`docs/PROTOCOL.md`](docs/PROTOCOL.md) | everything the app sends to a device and accepts from it |

## Porting to a new device

1. If M5Unified supports your board, start by building the current sketch for it. Many things may already work.
2. Screens are drawn for 240x135 on one canvas, `cv`. For a bigger screen, the quickest first step is to scale the canvas when it is shown.
3. Buttons are in `handleButtons()`. Every action needs a way to do it: next, previous, select, back, power off.
4. The model name is in `usb.h`, and the chip and USB ids for the installer are in `app/flasher.py`.
5. Open a draft pull request early, with a photo. It is easier to help while the work is in progress.

## Pull requests

- Keep one change per pull request and say how you checked it. For screens, add a photo or a screenshot: with the stick on USB, send `S` at 921600 baud and it returns the picture (see `screenshot()`).
- Run `py -m unittest discover -s tests`.
- Comments in the code are in Russian. Write yours in Russian or English.
- Never include session keys, real usage data, names or Wi-Fi details.

By contributing you agree that your code is released under the GNU GPL v3.

---

Энтузиастам здесь рады, а новым устройствам особенно. Писать код не обязательно: помогают проверки, переводы, идеи и понятные сообщения об ошибках. Писать можно по-русски.
