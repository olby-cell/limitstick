<div align="center">

# LimitStick

**A tiny desk companion for Claude. Pip the hamster shows how much of your limit is left, how busy your PC is, and calls you when Claude needs an answer.**

[Download](https://github.com/olby-cell/limitstick/releases/latest) · [Русская версия](README.ru.md) · [Add a new device](CONTRIBUTING.md) · [Security](SECURITY.md)

![Stick screens](docs/stick.png)

</div>

Pip lives on an M5StickC Plus2, a pocket-sized screen with buttons. His cheeks are full while you have plenty of limit left and get thinner as you use it. He runs in his wheel while Claude works, reaches for nuts while something runs in the background, and sleeps in a jar of seeds when there is nothing to do.

<p align="center"><img src="docs/pip.gif" width="264" alt="Pip runs in the wheel, reaches for nuts, calls you, celebrates and sleeps"></p>

## What it does

- **Limits:** the 5-hour and weekly limits, a forecast of whether they last until the reset, history and charts. For Claude, ChatGPT or both, your choice.
- **Signals:** a double beep when Claude needs your answer, a melody when it is done. Sound, volume, repeat and quiet hours are set separately for each event.
- **Answer from the stick:** see what Claude wants to do, then allow or deny it with a button.
- **PC load:** NVIDIA GPU load, temperature and memory, CPU and RAM.
- **Windows prompts:** Pip notices the "Do you want to allow this app to make changes?" window and calls you.
- **A dashboard on your computer:** charts, tokens by project, every setting. The stick is optional.
- **A page for your phone (beta):** Pip, the limits, charts, projects, computer load, the stick and its settings. Off by default, see [Phone](#phone).

![Scene sets](docs/scenes.png)

## Install

You need Windows 10 or 11. For the stick: an M5StickC Plus2, a USB cable that carries data and 2.4 GHz Wi-Fi.

1. Download `LimitStick-Setup.exe` from the [latest release](https://github.com/olby-cell/limitstick/releases/latest).
2. Connect the stick by USB and run the file.
3. Follow Pip: he installs the app, flashes the stick, connects it to Wi-Fi and helps you connect Claude. No Python, no Arduino, no terminal.

The installer is not code-signed, so Windows may warn about an unknown publisher: **More info → Run anyway**. If you would rather not trust a ready-made file, build it from this code, see below.

New versions show up in the dashboard. Nothing is downloaded or installed until you press the button, and updates come only from the releases of this repository.

### Buttons

| Button | Press | Hold |
|---|---|---|
| Lower side | next screen, down in the menu | |
| Upper side | previous screen, up in the menu | |
| M5 | refresh, select, allow | open the menu |
| Both sides together | back | |
| Power | same as a side button | 3 s: power off |

## Phone

**Beta:** the page is new and has been tried on few phones. [Tell me how it works on yours](https://github.com/olby-cell/limitstick/issues/new/choose).

The phone page has six tabs: Home with Pip, the limits and what Claude Code is doing, then Charts, Projects, Computer, Stick and Settings. From it you can refresh the limits, find the stick, send it a message, test its signals and change settings. The page is off by default.

To only look, turn off **Allow buttons and settings from the phone** in the dashboard. Your session key, updates and quitting LimitStick are never available from the phone. Permission requests can be answered from the phone only after you turn on **Answer Claude Code requests from the phone** in the dashboard. It is off by default.

<p align="center"><img src="docs/phone.png" width="720" alt="The phone page: home, charts and computer tabs, sample data"></p>

1. In the dashboard open **Settings → Phone** and turn it on.
2. Scan the QR code with a phone on the same Wi-Fi. You can add the page to the home screen.

It works on your home Wi-Fi while the computer is on and LimitStick is running. If the page stops opening because the computer got a new address, scan the code again. If someone else has the link, replace it in the same place: the old one stops working at once. The data is encrypted with the key from the link, but the page itself loads over plain HTTP, so use it only on networks you trust, see [Security](SECURITY.md). Home screen icons, messages and what to do when the page does not open: [phone guide](docs/PHONE.md).

## Your Claude account

LimitStick can read your limits in two ways:

- **With a session key from claude.ai.** Works with the Claude app and the website. The key gives access to your account, so it is encrypted with Windows, stays on your computer and is only ever sent to claude.ai. This way uses an internal claude.ai address that may change without notice, and it is up to you to decide whether it fits the terms you use Claude under.
- **Without a key.** Claude Code in the terminal reports limits through its [status line](https://code.claude.com/docs/en/statusline). Data updates only while you work there.

## ChatGPT limits

They come from [Codex](https://learn.chatgpt.com/docs/app-server.md), the official OpenAI app that shares its limit with ChatGPT. No browser key is needed.

1. Install Codex: `winget install OpenAI.Codex`.
2. In the dashboard open Settings → "Whose limits to show" and choose "ChatGPT only" or "Claude and ChatGPT".
3. Press "Sign in to ChatGPT" and sign in in your browser.

LimitStick asks Codex for percentages and reset times every two minutes. Codex keeps the sign-in, LimitStick never reads it. When both are shown, the main screens stay with Claude, and ChatGPT gets its own stick screen and its own card in the dashboard and on the phone. Whose limit Pip and the charts show is a separate choice: Claude, ChatGPT or both. Regular chat messages may not count towards this limit. 

Pip also shows Codex at work: it runs while a task is going and celebrates when it is done. LimitStick learns this from the Codex logs on the computer and takes only the start and end of a task and the folder name. Chats on chatgpt.com and on the phone cannot be seen this way. The "needs your answer" signal and tokens by project are for Claude Code only.

## Signals and data

Signals use [Claude Code hooks](https://code.claude.com/docs/en/hooks). They are added when LimitStick starts and removed when it closes. Your other settings are not touched.

LimitStick has no server and no analytics. It connects to claude.ai for your Claude limits and to GitHub to check for updates, and you can turn the update check off.

## Devices

| Device | Status |
|---|---|
| M5StickC Plus2 | Works, tested |
| M5StickC Plus | Firmware builds, **needs someone to test it** |
| Your device | Let's add it |

**I'm glad to support enthusiasts, and I'd love help with new devices.** Have another board, or a different screen you want Pip on? [Open an issue](https://github.com/olby-cell/limitstick/issues/new/choose), even if you don't write code: a photo, a test report or an idea already helps. [CONTRIBUTING.md](CONTRIBUTING.md) explains how the firmware is put together and how to port it.

## Build it yourself

Run the app from source: install [Python 3](https://www.python.org/downloads/) with "Add to PATH" checked and double-click `start.bat`. `demo.bat` shows it with made-up data and needs no account or stick.

Firmware: Arduino IDE with the M5Stack board package, the M5Unified, ArduinoJson and U8g2 libraries. Open `firmware/limitstick/limitstick.ino`, pick M5StickCPlus2 and upload. For the Plus, pick M5StickCPlus and the "Huge APP" partition scheme.

Tests: `py -m unittest discover -s tests`. `py installer/make.py` runs them and builds the firmware and the installer.

## License

The code is under the [GNU GPL v3](LICENSE): use it, change it, share it, and keep your changes open too. The LimitStick name and Pip the hamster are not covered by that license, see [TRADEMARK.md](TRADEMARK.md).

LimitStick is an independent project. It is not made, endorsed or supported by Anthropic. Claude is a trademark of Anthropic.
