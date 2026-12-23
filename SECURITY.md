# Security

**Never post your session key anywhere**, including issues, logs and screenshots. If it leaks, sign out of all devices on claude.ai: the old key stops working.

## Report a problem

Please don't open a public issue for a vulnerability. Use **Security → Report a vulnerability** in this repository. For anything that is not sensitive, a normal issue is fine.

## How it is protected

- **Session key:** encrypted with Windows (DPAPI) for your account, stored in `.limitstick` in your user folder, sent only to claude.ai.
- **Dashboard:** opens only on the same computer. Requests from other websites are refused.
- **Local network:** the stick gets percentages, reset times, PC load, the project folder name and its own settings without a password. Anyone on your network can read those and change the stick's settings.
- **Answers from the stick:** the stick and the computer share a key that is passed over USB. Requests are encrypted and signed, and each answer works once. Text that doesn't fit on the stick can't be approved from it.
- **Updates:** downloaded over HTTPS from this repository's releases only, checked against the checksum GitHub shows, and only if the version is newer. Nothing is installed without your click.

A program running under your Windows account can read what you can read, including the data above. LimitStick can't protect you from malware on your computer.

---

**Никому не отправляйте session key.** Если он попал к другим, выйдите на claude.ai со всех устройств. Об уязвимостях сообщайте через **Security → Report a vulnerability**, а не в открытых issues.
