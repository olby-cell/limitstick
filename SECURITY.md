# Security

**Never post your session key anywhere**, including issues, logs and screenshots. If it leaks, sign out of all devices on claude.ai: the old key stops working.

## Report a problem

Please don't open a public issue for a vulnerability. Use **Security → Report a vulnerability** in this repository. For anything that is not sensitive, a normal issue is fine.

## How it is protected

- **Session key:** encrypted with Windows (DPAPI) for your account, stored in `.limitstick` in your user folder, sent only to claude.ai.
- **Dashboard:** opens only on the same computer. Requests from other websites are refused.
- **Local network:** the stick gets percentages, reset times, PC load, the project folder name and its own settings without a password. Anyone on your network can read those and change the stick's settings.
- **Phone page:** off by default, local network only. The link holds a random key, which the computer stores encrypted with Windows. Requests and answers are encrypted and signed with that key, and a captured request can't be sent again. The key itself is not sent over the network. The page files and the icon open without the key but hold no data.
  - **What the link gives:** the limits, charts, project names, computer load and the state of the stick. With buttons allowed, also refreshing the limits, finding the stick, sending it a message, testing signals and changing the stick, warning and quiet hours settings. To leave only viewing, turn off **Allow buttons and settings from the phone** in the dashboard. The phone can't turn it back on.
  - **Never available from the phone:** the session key, pairing the stick, connecting to Claude Code, starting with Windows, updates, quitting LimitStick and the phone access settings themselves. Permission requests can be answered from the phone only after you turn on **Answer Claude Code requests from the phone** in the dashboard. It is off by default. Anyone with the link could then allow Claude Code to act on the computer, so use it only in your own home network.
  - **The weak point:** the page files come over plain HTTP. Someone who only listens to traffic can't read the data. Someone who can actively alter traffic in the same network could replace the page, steal the key and then do everything the link allows. Use the page only on networks you trust.
  - Anyone on your network who has the link can open the page, so don't share it or the QR code. To revoke it, replace the link in **Settings → Phone**: the old one stops working at once. Turning the page off stops the data at once, but the same link works again when you turn it back on.
- **Answers from the stick:** the stick and the computer share a key that is passed over USB. Requests are encrypted and signed, and each answer works once. Text that doesn't fit on the stick can't be approved from it.
- **Updates:** downloaded over HTTPS from this repository's releases only, checked against the checksum GitHub shows, and only if the version is newer. Nothing is installed without your click.

A program running under your Windows account can read what you can read, including the data above. LimitStick can't protect you from malware on your computer.

---

**Никому не отправляйте session key.** Если он попал к другим, выйдите на claude.ai со всех устройств. Об уязвимостях сообщайте через **Security → Report a vulnerability**, а не в открытых issues.

**Страница для телефона** по умолчанию выключена и доступна только в локальной сети. Запросы и ответы зашифрованы и подписаны ключом из ссылки, сам ключ по сети не передаётся. Но файлы страницы загружаются по обычному HTTP. Тот, кто только слушает сеть, данные не прочитает, а тот, кто может подменять трафик в той же сети, способен подменить страницу, украсть ключ и сделать всё, что разрешает ссылка: увидеть лимиты и названия проектов, управлять стиком и менять часть настроек. Поэтому включайте страницу только в сетях, которым доверяете, и никому не отправляйте ссылку и QR-код.

В панели, «Настройки» → «Телефон», можно оставить только просмотр или заменить ссылку. Session key, обновления и выключение LimitStick с телефона недоступны. На запросы разрешения можно отвечать с телефона, если включить в панели «Отвечать с телефона на запросы Claude Code». По умолчанию это выключено.
