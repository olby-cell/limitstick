# LimitStick protocol

This document is for people who want to run Pip on another device. It describes how a device finds the LimitStick app on a Windows PC, reads data from it and sends settings back. It covers app version 4.0. The reference client is [firmware/limitstick](../firmware/limitstick).

The device asks and the PC answers; the PC never opens a connection to the device.

1. Find the PC with a UDP broadcast.
2. Ask `GET /usage` every 2 to 4 seconds.
3. Optionally, send changed settings with the same request.
4. Optionally, pair over USB to show and answer permission requests from Claude Code.

There is no version number in the protocol. Ignore fields you do not know, and use a default when a field is missing.

## Finding the PC

| | |
|---|---|
| Transport | UDP over IPv4 |
| Port on the PC | 8771 |
| Request | `LIMITSTICK?` |
| Answer | `LIMITSTICK:8770`, where the number is the HTTP port |

Send the request to the broadcast address of the network. The answer goes to the address and port the request came from. The IP address of the PC is the sender address of the answer. The app answers only private and loopback addresses.

The stick sends up to 3 requests and waits 400 ms after each. It stores the address it found and searches again when a request to that address fails.

Both ports can be changed on the PC with `LIMITSTICK_PORT` and `LIMITSTICK_DISCOVERY_PORT`, so take the HTTP port from the answer.

## GET /usage

```
GET /usage?fw=1.0&bat=87&chg=0&rssi=-58&scr=PIP&pc=1 HTTP/1.1
Host: 192.0.2.10:8770
```

The `Host` header must contain the IP address and the port, not a computer name. Most HTTP libraries do this when the URL contains the IP address. The app answers with HTTP/1.0 and closes the connection, so open a new one for each request.

### Query parameters

All parameters are optional. A parameter with an empty value counts as missing.

| Name | Value | Meaning |
|---|---|---|
| `bat` | integer, limited to 0..100 | Battery, %. **The app registers the device only if this parameter is present** |
| `chg` | `1` or `0` | Charging |
| `rssi` | integer, limited to -120..0 | Wi-Fi signal, dBm |
| `fw` | up to 12 characters | Firmware version |
| `scr` | up to 12 characters | Name of the current screen |
| `pc` | `1` | Add the `pc` field with the PC load |
| `set` | `key:value,key:value` | Changed settings, see [below](#sending-settings-back) |

`chg`, `rssi`, `fw` and `scr` are used only together with `bat`. If `bat` is not a number, the device is still registered and its battery level is unknown.

The app keeps the state of one device, the last one that sent `bat`. The panel shows it as connected for 90 seconds after a request. Permission requests need a request with `bat` within the last 20 seconds.

### Example

From an app in demo mode (`LIMITSTICK_DEMO=1`), with `spark` shortened:

```json
{
  "now": 1798048847, "tz": 7200, "svc": "claude", "demo": true,
  "ping": 0, "msg_id": 0, "msg": "", "test_id": 0, "test": "",
  "claude": {
    "st": "bg", "svc": "claude", "sec": 207, "project": "online-shop", "count": 1, "repeat": false,
    "wait_id": 29967481, "bg_id": 29967481, "done_id": 29967480, "bg": 1, "done": null
  },
  "uac": {"on": false, "id": 0},
  "cfg": {
    "bri": 128, "dim": 0, "vol": 255, "quiet": false, "clock": false, "motion": true,
    "w1": 20, "w2": 10, "wf": true, "k1": 20, "k2": 10, "ru": true,
    "scr": 4095, "show": 0, "pips": 2, "graphs": 2, "works": 2, "pip": 0, "party": 10, "pcm": 31, "here": true, "awake": true, "quick": true,
    "wait": [1, 100, 1, 10, 0], "done": [4, 100, 1, 0, 0], "limit": [5, 100, 1, 0, 0],
    "uac": [2, 100, 1, 10, 0], "bg": [7, 100, 1, 0, 0]
  },
  "pc": [-1, -1, 0, 0, -1, -1, 0, 0],
  "ok": true, "win": 18000,
  "session_used": 61, "session_reset": 1798056000,
  "week_used": 79, "week_reset": 1798070400,
  "rate": 26.8, "eta": 1798054068, "proj": 100, "wproj": 82,
  "spark": [0, 0, 6, 9, 11, 13, 15, 17, 18, 19, 20]
}
```

This was the first request with `pc=1`, so the load had not been measured yet. A later request returned `"pc": [28, 57, 7.4, 12.0, 55, 58, 18.6, 32.0]`.

### Limits

All times are Unix time in seconds, UTC.

| Field | Type | Meaning |
|---|---|---|
| `ok` | boolean | `true`: the fields below are present. `false`: they are all missing and `error_code` is present |
| `svc` | `claude` or `chatgpt` | Whose limits the fields of this section describe. Always present since 4.1. When it changes, forget the previous values, or the change will look like a reset |
| `win` | integer, seconds | Length of the main window: 18000 for 5 hours. ChatGPT plans that have only a weekly limit give 604800, and then the `session_` and `week_` fields describe the same window. Wherever this document says "5-hour limit", read "main window" |
| `gpt` | object | ChatGPT limits next to Claude. Present only when both services are shown, also when `ok` is `false`. See below |
| `session_used` | integer, % | Used part of the 5-hour limit. Left = 100 - used |
| `session_reset` | number | When the 5-hour limit resets. `0`: no active window or time unknown |
| `week_used` | integer, % | Used part of the weekly limit |
| `week_reset` | number | When the weekly limit resets. `0`: as above |
| `rate` | number, % per hour | Speed of use over the last hour of the current window. `-1`: not enough data; at least 10 minutes of history are needed |
| `eta` | integer | When the 5-hour limit will run out at this speed. `0`: it is not expected to run out before the reset |
| `proj` | integer, % | Expected use at the 5-hour reset, at most 100. `-1`: not enough data |
| `wproj` | integer, % | Expected use at the weekly reset, at most 999. `-1`: no forecast, including the first 10% of the week |
| `tok` | array of 4 numbers | Claude Code tokens without cache reads: today, 7 days, all time, and the Unix time the count starts from. Missing until the logs have been read. The numbers can exceed 32 bits |
| `spark` | array of integers, % | Use in the current 5-hour window, split into 60 equal slots (5 minutes each in a 5-hour window), from its start until now. `-1`: no data for that slot. Empty array: no active window |

`error_code` is one of:

| Code | Meaning |
|---|---|
| `init` | The app has just started |
| `no_source` | No data source is set up, or Claude Code has not sent data yet |
| `cookie` | The session key was not accepted |
| `net` | The PC cannot reach claude.ai |
| `cloudflare` | The request was blocked by Cloudflare |
| `busy` | claude.ai answered "too many requests" |
| `http` | Another unexpected answer from claude.ai |
| `no_codex` | ChatGPT: Codex is not installed on the PC |
| `codex_login` | ChatGPT: Codex is not signed in |
| `codex_fail` | ChatGPT: Codex did not answer or could not get the limits |
| `no_limits` | ChatGPT: the plan has no limits to show |
| `other` | Any other error |

`gpt` has `ok` and `error` (a code from this table or `null`). Once the limits have been read, it also has the fields below, and keeps the last values when an error comes later:

| Field | Type | Meaning |
|---|---|---|
| `left`, `reset`, `win` | integers | Main window: % left, reset time, length in seconds |
| `week_left`, `week_reset` | integers | Weekly limit: % left, reset time |
| `eta` | integer | When the main window will run out at this speed. `0`: not expected before the reset |
| `ts` | integer | When the limits were read |
| `rate`, `proj`, `spark` | as above | The same as the main fields, for the ChatGPT main window |

The remaining fields (`claude`, `cfg`, `uac` and so on) are sent even when `ok` is `false`.

### Time, messages and tests

| Field | Type | Meaning |
|---|---|---|
| `now` | integer | Current time on the PC. The device can keep time from this value without its own clock |
| `tz` | integer, seconds | Offset of the PC time zone from UTC. Local time = `now` + `tz` |
| `demo` | boolean | The app shows made-up data |
| `ping` | integer | Counter of "find the stick" presses in the panel |
| `msg_id`, `msg` | integer, string | Number and text of the last message from the panel, up to 80 characters |
| `test_id`, `test` | integer, string | Number and name of the last signal tested from the panel: `wait`, `done`, `limit`, `uac` or `bg` |

### Claude Code and Codex: `claude`

These values come from Claude Code hooks and from the task logs Codex keeps on the computer. Without either `st` stays `idle`. Codex reports only `work` and `done`.

| Field | Type | Meaning |
|---|---|---|
| `st` | string | `idle`: nothing is happening. `work`: working. `wait`: waiting for the person. `bg`: the answer is ready but background tasks are running. `done`: finished |
| `svc` | `claude` or `chatgpt` | Whose work it is. Since 4.1 |
| `sec` | integer, seconds | `work` and `bg`: time since the work began. `wait`: time since the question. `done`: how long the work took. `idle`: 0 |
| `project` | string | Folder name of the session, up to 24 characters; may be empty |
| `count` | integer | Sessions that are working or waiting |
| `bg` | integer | Background tasks in sessions with the `bg` state |
| `repeat` | boolean | Whether the "waiting" signal should be repeated. Becomes `false` when the person has used the PC since the question, if that setting is on |
| `wait_id`, `done_id`, `bg_id` | integer | Signal numbers, see [Signals](#signals) |
| `done` | object or `null` | The last finished session: `svc`, `project`, `sec` (how long it took) and `ago` (seconds since it finished). It may be a different session from the one in `st` |

With several sessions, `st` describes the most important one, in the order `wait`, `work`, `bg`, `done`. `done` is reported for up to 10 minutes.

### Windows prompt: `uac`

| Field | Type | Meaning |
|---|---|---|
| `on` | boolean | The Windows "Do you want to allow this app to make changes?" window has been open for about 2.5 seconds or longer |
| `id` | integer | Number of this window |

This window can only be answered on the PC.

### PC load: `pc`

Present only with `pc=1`. An array of 8 numbers:

| Index | Meaning | Unit | No sensor or no measurement |
|---|---|---|---|
| 0 | GPU load | % | `-1` |
| 1 | GPU temperature | °C | `-1` |
| 2 | GPU memory used | GB | `0` |
| 3 | GPU memory in total | GB | `0` |
| 4 | CPU load | % | `-1` |
| 5 | RAM load | % | `-1` |
| 6 | RAM used | GB | `0` |
| 7 | RAM in total | GB | `0` |

GPU values are available only for NVIDIA cards. The PC measures every 2 seconds and stops 20 seconds after the last request, so the first answer after a pause can be old or contain `-1`.

### Settings: `cfg`

| Field | Type | Meaning |
|---|---|---|
| `bri` | 10..255 | Screen brightness |
| `dim` | 0..3600, seconds | Dim the screen after this time. `0`: never |
| `vol` | 0..255 | Volume. `0` also when sound is off |
| `quiet` | boolean | Quiet hours are on now |
| `clock` | boolean | Show a clock when the PC is not available |
| `motion` | boolean | Wake the screen when the device is moved |
| `w1`, `w2` | integer, % left | Warning levels for the 5-hour limit |
| `wf` | boolean | Warn when the limit is expected to run out before the reset |
| `k1`, `k2` | integer, % left | Warning levels for the weekly limit |
| `ru` | boolean | `true`: Russian. `false`: English |
| `show` | 0..2 | Whose limits to show: `claude`, `chatgpt`, `both` |
| `works` | 0..2 | When both are shown: whose work `claude` describes. The app already filters it, the stick needs it only for the menu |
| `pips`, `graphs` | 0..2 | When both are shown: whose limit Pip and the graph show. Same values as `show`. Ignore them when `gpt` is missing |
| `scr` | 1..4095 | Enabled screens, one bit each. From bit 0: ORBIT, TERMINAL, BLOCK, CELL, CLASSIC, FORECAST, GRAPH, PIP, CLOCK, PC, TOKENS, CHATGPT |
| `pip` | 0..3 | Pip's scenes: `mix`, `seed`, `wheel`, `jar` |
| `party` | 3..600, seconds | How long Pip celebrates before going to sleep |
| `pcm` | 1..31 | Items on the PC screen, one bit each. From bit 0: GPU, GPU temperature, GPU memory, CPU, RAM |
| `here` | boolean | Do not repeat the "waiting" signal if the person is at the PC. Already included in `claude.repeat` |
| `awake` | boolean | Do not dim the PC load and clock screens |
| `quick` | boolean | Allow a permission request from the first screen, without opening its text |
| `wait`, `done`, `limit`, `uac`, `bg` | array of 5 integers | Signal settings, see below |

A signal setting is `[sound, volume, screen, repeat, night]`:

- `sound`: 0 off, 1 double, 2 triple, 3 squeak, 4 melody, 5 bells, 6 rise, 7 drop. The notes are in [sound.h](../firmware/limitstick/sound.h).
- `volume`: 5..100, % of `vol`.
- `screen`: 1 to wake the screen.
- `repeat`: 0..600, seconds between repeats. `0`: once.
- `night`: 1 to sound during quiet hours too.

## How often to ask

The stick asks:

- every 2 seconds while Claude is working or waiting, while the PC load screen is open, and after a failed request;
- every 4 seconds otherwise;
- at once after a screen change or an answer to a permission request.

The stick allows 1.5 seconds for connecting and 4 seconds for the answer. The app normally updates the limits once a minute, so asking more often does not make them newer. It only makes signals arrive sooner.

## Signals

The app sends no events. The device notices them by comparing numbers with the previous answer. Compare with "not equal", not with "greater than": the counters start again when the app restarts.

| Signal | When the stick starts it | When it stops |
|---|---|---|
| `wait` | `claude.st` is `wait` and `wait_id` has changed | `st` is no longer `wait` |
| `done` | `claude.done` is not `null` and `done_id` has changed | `claude.done` is `null` |
| `bg` | `claude.bg` is not 0 and `bg_id` has changed | `claude.bg` is 0 |
| `uac` | `uac.on` is `true` and `uac.id` has changed | `uac.on` is `false` |
| `limit` | The device decides, see below | |

Pressing a button also dismisses a signal on the stick. `done`, `bg` and `limit` without a repeat close by themselves.

After the device starts, only store `done_id`, `bg_id`, `ping`, `msg_id` and `test_id` from the first answer, otherwise old events will sound again. `wait` and `uac` describe something that is still open, so the stick signals them on the first answer too.

There is no number for `limit`. The stick starts it when:

- the 5-hour limit left grows by 30 percentage points or more between two answers;
- the 5-hour limit left falls to `w1` or `w2`, or the weekly limit left falls to `k1` or `k2`;
- `wf` is on, at least 40% is used and `eta` is at least 15 minutes before `session_reset`; once per window.

When `win` is longer than a day, skip the weekly rule: it is the same window. For `gpt` the stick uses the first two rules with the same levels.

## Sending settings back

Add `set` to a normal `/usage` request:

```
GET /usage?bat=87&set=bright:120,wait_sound:3,motion_wake:0
```

Names here differ from the short names in `cfg`:

| Key | Value | In `cfg` |
|---|---|---|
| `bright` | 10..255 | `bri` |
| `dim_after` | 0..3600 | `dim` |
| `sound` | 0 or 1 | `vol` is 0 when off |
| `volume` | 0..255 | `vol` |
| `motion_wake` | 0 or 1 | `motion` |
| `offline` | 0 `off`, 1 `clock` | `clock` |
| `show` | 0..2 | `show` |
| `pip_svc` | 0..2 | `pips` |
| `graph_svc` | 0..2 | `graphs` |
| `work_svc` | 0..2 | `works` |
| `screens` | 1..4095 | `scr` |
| `pc_items` | 1..31 | `pcm` |
| `pc_awake` | 0 or 1 | `awake` |
| `pip_set` | 0..3 | `pip` |
| `party_sec` | 3..600 | `party` |
| `stop_when_here` | 0 or 1 | `here` |
| `lang` | 0 `ru`, 1 `en` | `ru` |
| `<signal>_sound` | 0..7 | item 0 of the signal |
| `<signal>_vol` | 5..100 | item 1 |
| `<signal>_screen` | 0 or 1 | item 2 |
| `<signal>_repeat` | 0..600 | item 3 |
| `<signal>_night` | 0 or 1 | item 4 |

`<signal>` is `wait`, `done`, `limit`, `uac` or `bg`. For settings with named options the name also works: `wait_sound:squeak`.

Rules:

- Up to 40 settings are read from one request.
- Unknown keys and wrong values are skipped, and the answer is still 200. Check the result in `cfg`, which already includes the change.
- Send a change until you get a 200, then stop. Until then ignore `cfg`, or it will undo the change on the device.
- Other settings, including warning levels, quiet hours, the data source and the session key, cannot be changed this way.

## Access and limits

`/usage` has no password. Any device in the local network can read it, including the project folder name, and change the settings above. The connection is plain HTTP.

The app answers 403 with `{"error": "lan"}` if:

- the address of the device is not private or loopback;
- `Host` is not an IP address (or `localhost`) with the right port;
- the request looks like it came from a browser: it has an `Origin` or `Referer` header, `Sec-Fetch-Site` other than `none`, or `Mozilla` in `User-Agent`.

This stops websites from changing settings through the browser of someone in the network. Do not set a browser-like `User-Agent` in your client. The `User-Agent` check does not apply on the PC itself, so you can open `http://localhost:8770/usage?pc=1` there and look at the answer.

The app handles at most 12 simultaneous connections from one address and 48 from the whole network. Connections above that are closed without an HTTP answer. Requests from the PC itself are not limited. One connection at a time is enough for a device. A connection that sends nothing for 15 seconds is closed.

## Permission requests

A paired device can show a permission request from Claude Code and answer it. This is optional; everything above works without pairing.

**Pairing.** When the person starts pairing in the panel, the app creates a random 32-byte key and sends it over the USB serial port (921600 baud) as `K`, 64 lowercase hex characters and a line feed. The device stores the key and answers `KEY OK`. The key is never sent over Wi-Fi. The app looks only for the USB chips of the two supported sticks (IDs `1A86:55D4` and `0403:6001`). A board with another chip needs a change to `STICK_USB` in [approvals.py](../app/approvals.py).

**Request.** While a request is open, `/usage` contains `ask` with three hex strings: `id` (16 random bytes), `box` (encrypted text) and `mac` (signature). The device checks the signature first and ignores the request if it is wrong. The decrypted JSON contains:

| Field | Meaning |
|---|---|
| `t` | Title |
| `x` | Text: the command, file or address |
| `ok` | Whether it may be allowed from the device. `false` if the text was cut (over 600 characters) or the question must be answered on the PC |
| `info` | `true`: only show it; the answer is given on the PC |

`ask` is sent to every device that calls `/usage`, but only a device with the key can read it. Requests are sent one at a time. When `ask` disappears, the request is closed.

**Answer.** The device sends `GET /answer?id=<id>&d=<allow or deny>&mac=<signature>`. The app answers 200 with `{"ok": true}` if it accepted the answer and 403 with `{"ok": false}` if not. Each request can be answered once, so a copied answer cannot be used again. An `allow` is refused when `ok` was `false`. If the answer is not accepted, tell the person to answer on the PC.

The signatures use HMAC-SHA256 with the pairing key, and the encryption is a stream made with the same function. Separate labels are used for requests, encryption and answers. For the exact byte order, see `mac` and `crypt` in [approvals.py](../app/approvals.py) and `applyAsk` and `askSelect` in [ask.h](../firmware/limitstick/ask.h).

When you port this part, keep three rules: check the signature before decrypting, never offer "allow" when `ok` is `false`, and ignore button presses in the first moments after a request appears (the stick waits 0.9 seconds before a quick "allow").

## Trying it without a device

Start a copy of the app with made-up data and its own ports. In PowerShell, from the project folder:

```powershell
$env:LIMITSTICK_DEMO = "1"
$env:LIMITSTICK_PORT = "9131"
$env:LIMITSTICK_DISCOVERY_PORT = "9132"
$env:LIMITSTICK_DATA = "$env:TEMP\limitstick-demo"
py app/main.py --no-tray
```

Then open `http://localhost:9131/usage?pc=1`. In demo mode `claude` goes through `work`, `wait`, `bg` and `done` every minute. The `uac` signal and permission requests do not appear in demo mode.
