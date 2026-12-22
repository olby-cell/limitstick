// Claude Limit v2 — M5StickC Plus2
// Плата: M5StickCPlus2. Библиотеки: M5Unified, ArduinoJson
//
// Кнопка A (большая, M5)  — следующий стиль (запоминается)
// Кнопка B (сбоку)        — обновить сейчас
// Кнопка B, держать 1 сек — перевернуть экран на 180°
// Кнопка питания (левый бок) — выключить Stick. Включить — снова кнопка питания.
// Любая кнопка будит экран; через 45 сек без нажатий он притухает.
// Если компьютер недоступен 10 сек подряд — Stick выключается сам.
// Стили: ORBIT (кольцо), TERMINAL (ретро-зелёный), BLOCK (крупный цвет), CELL (батарейка), CLASSIC (первая версия)
// Звук: двойной «дзинь», когда лимит сбросился; низкий бип, когда осталось меньше 10%.

#include <M5Unified.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <Preferences.h>

const char* WIFI_SSID = "YOUR_WIFI";
const char* WIFI_PASS = "";   // пусто — сеть без пароля
// IP компьютера вписывать не нужно: стик находит server.py сам и запоминает адрес
const uint16_t DISCOVERY_PORT = 8766;
String serverUrl = "";

// ---------- палитра (RGB888) ----------
constexpr uint32_t C_BG     = 0x0B0D12;
constexpr uint32_t C_TRACK  = 0x1C212B;
constexpr uint32_t C_TEXT   = 0xF2EFEA;
constexpr uint32_t C_DIM    = 0x7A8190;
constexpr uint32_t C_ACCENT = 0xD97757;  // тёплый терракотовый
constexpr uint32_t C_GREEN  = 0x3DDC97;
constexpr uint32_t C_AMBER  = 0xFFB547;
constexpr uint32_t C_RED    = 0xFF5A5F;

M5Canvas cv(&M5.Display);

int  sessionUsed = -1, weekUsed = -1, prevLeft = -1;
long sessionReset = 0, weekReset = 0, serverNow = 0;
unsigned long fetchedAtMs = 0, lastFetch = 0, lastInput = 0;
String err = "";
float shownLeft = 0, shownWeek = 0, starAngle = 0;
bool flipped = false, dimmed = false;
uint32_t frame = 0;
int style = 0;
const int STYLES = 5;
const char* STYLE_NAMES[STYLES] = {"ORBIT", "TERMINAL", "BLOCK", "CELL", "CLASSIC"};
unsigned long toastUntil = 0;
Preferences prefs;
unsigned long offlineSince = 0;   // когда пропала связь с ПК (0 — связь есть)
const unsigned long OFFLINE_OFF_MS = 10000;

// ---------- утилиты ----------
uint32_t mix(uint32_t a, uint32_t b, float t) {
  t = constrain(t, 0.f, 1.f);
  int r = ((a >> 16) & 255) + (((int)((b >> 16) & 255) - (int)((a >> 16) & 255)) * t);
  int g = ((a >> 8) & 255)  + (((int)((b >> 8) & 255)  - (int)((a >> 8) & 255)) * t);
  int bl = (a & 255)        + (((int)(b & 255)          - (int)(a & 255)) * t);
  return (uint32_t)(r << 16 | g << 8 | bl);
}

uint32_t levelColor(float left) {
  if (left > 50) return C_GREEN;
  if (left > 20) return C_AMBER;
  return C_RED;
}

long nowSec() { return serverNow + (long)((millis() - fetchedAtMs) / 1000); }

void arc(int x, int y, int r0, int r1, float a0, float a1, uint32_t col) {
  if (a1 <= a0) return;
  if (a1 > 360) {
    if (a0 < 360) cv.fillArc(x, y, r0, r1, a0, 360, col);
    cv.fillArc(x, y, r0, r1, max(0.f, a0 - 360), a1 - 360, col);
  } else {
    cv.fillArc(x, y, r0, r1, a0, a1, col);
  }
}

// 4-лучевая искра
void sparkle(int cx, int cy, float r, float ang, uint32_t col) {
  for (int i = 0; i < 4; i++) {
    float a = ang + i * PI / 2;
    float s = (i % 2) ? r * 0.65f : r;
    cv.fillTriangle(cx + cosf(a) * s, cy + sinf(a) * s,
                    cx + cosf(a + 0.6f) * r * 0.22f, cy + sinf(a + 0.6f) * r * 0.22f,
                    cx + cosf(a - 0.6f) * r * 0.22f, cy + sinf(a - 0.6f) * r * 0.22f, col);
  }
  cv.fillCircle(cx, cy, max(1.f, r * 0.18f), col);
}

void beepReset() { M5.Speaker.tone(2600, 70); delay(90); M5.Speaker.tone(3600, 120); }
void beepLow()   { M5.Speaker.tone(900, 200); }

// ---------- сеть ----------
// спрашиваем всю сеть, где server.py; true — нашли, адрес в serverUrl
bool discoverServer() {
  WiFiUDP udp;
  if (!udp.begin(DISCOVERY_PORT + 1)) return false;
  bool found = false;
  for (int i = 0; i < 3 && !found; i++) {
    udp.beginPacket(WiFi.broadcastIP(), DISCOVERY_PORT);
    udp.print("CLAUDE_LIMIT?");
    udp.endPacket();
    unsigned long t = millis();
    while (!found && millis() - t < 400) {
      if (udp.parsePacket() > 0) {
        char buf[32] = {};
        udp.read(buf, sizeof(buf) - 1);
        int port = 0;
        if (sscanf(buf, "CLAUDE_LIMIT:%d", &port) == 1 && port > 0) {
          String url = "http://" + udp.remoteIP().toString() + ":" + port + "/usage";
          if (url != serverUrl) { serverUrl = url; prefs.putString("srv", url); }
          found = true;
        }
      }
      delay(10);
    }
  }
  udp.stop();
  return found;
}

int httpGet(HTTPClient& http) {
  if (!serverUrl.length()) return -1;
  http.begin(serverUrl);
  http.setConnectTimeout(1500);
  http.setTimeout(5000);
  return http.GET();
}

void fetchUsage() {
  if (WiFi.status() != WL_CONNECTED) {
    err = "no wifi"; WiFi.reconnect();
    if (!offlineSince) offlineSince = millis();
    return;
  }
  HTTPClient http;
  int code = httpGet(http);
  if (code != 200) {                          // адрес сменился — ищем компьютер заново
    http.end();
    if (discoverServer()) code = httpGet(http);
  }
  if (code == 200) {
    JsonDocument doc;
    bool parsed = !deserializeJson(doc, http.getString());
    if (parsed && !doc["ok"]) {                 // сервер жив, но claude.ai ответил ошибкой
      const char* ec = doc["error_code"] | "";
      if (!strcmp(ec, "cookie"))          err = "update cookie!";
      else if (!strcmp(ec, "cloudflare")) err = "cloudflare block";
      else if (!strcmp(ec, "net"))        err = "pc: no internet";
      else if (!strcmp(ec, "init"))       err = "loading...";
      else                                err = "claude.ai error";
      offlineSince = 0;
    } else if (parsed) {
      sessionUsed  = doc["session_used"];
      weekUsed     = doc["week_used"];
      sessionReset = doc["session_reset"];
      weekReset    = doc["week_reset"];
      serverNow    = doc["now"];
      fetchedAtMs  = millis();
      err = "";
      offlineSince = 0;
      int left = 100 - sessionUsed;
      if (prevLeft >= 0) {
        if (left - prevLeft >= 30) beepReset();
        else if (prevLeft > 10 && left <= 10) beepLow();
      }
      prevLeft = left;
    } else { err = "bad reply"; offlineSince = 0; }
  } else {
    err = "pc offline";
    if (!offlineSince) offlineSince = millis();
  }
  http.end();
}

// ---------- рисование ----------
void drawBattery(int xRight, int y, uint32_t fg = C_TEXT, uint32_t dim = C_DIM) {
  int lvl = M5.Power.getBatteryLevel();
  bool chg = M5.Power.isCharging() == m5::Power_Class::is_charging;
  int x = xRight - 20;
  cv.drawRoundRect(x, y, 18, 9, 2, dim);
  cv.fillRect(x + 18, y + 3, 2, 3, dim);
  int w = 14 * constrain(lvl, 0, 100) / 100;
  cv.fillRect(x + 2, y + 2, w, 5, lvl > 20 ? fg : C_RED);
  if (chg) {  // молния
    cv.fillTriangle(x + 10, y + 1, x + 6, y + 5, x + 9, y + 5, C_ACCENT);
    cv.fillTriangle(x + 8, y + 8, x + 12, y + 4, x + 9, y + 4, C_ACCENT);
  }
  cv.setFont(&fonts::Font0);
  cv.setTextDatum(middle_right);
  cv.setTextColor(dim);
  cv.drawString(String("STICK ") + lvl + "%", x - 4, y + 5);
}

void drawStatusDot(int x, int y) {
  uint32_t c = C_GREEN;
  if (err.length()) c = C_RED;
  else if (millis() - fetchedAtMs > 90000) c = C_AMBER;
  float p = 0.55f + 0.45f * sinf(frame * 0.12f);
  cv.fillCircle(x, y, 3, mix(C_BG, c, p));
}

void drawRing(int cx, int cy) {
  const int R0 = 46, R1 = 56;
  const float A0 = 135, SWEEP = 270;
  float left = shownLeft;
  uint32_t col = levelColor(left);
  if (left <= 10) col = mix(C_BG, col, 0.55f + 0.45f * sinf(frame * 0.25f)); // пульс

  arc(cx, cy, R0, R1, A0, A0 + SWEEP, C_TRACK);
  float a1 = A0 + SWEEP * left / 100.f;
  if (left > 0.5f) {
    arc(cx, cy, R0, R1, A0, a1, col);
    float rm = (R0 + R1) / 2.f, rr = (R1 - R0) / 2.f;
    cv.fillCircle(cx + cosf(A0 * DEG_TO_RAD) * rm, cy + sinf(A0 * DEG_TO_RAD) * rm, rr, col);
    float tx = cx + cosf(a1 * DEG_TO_RAD) * rm, ty = cy + sinf(a1 * DEG_TO_RAD) * rm;
    cv.fillCircle(tx, ty, rr, col);
    cv.fillCircle(tx, ty, 2, C_BG);  // «бусинка» на конце
  }

  // число в центре
  char num[6];
  snprintf(num, sizeof(num), "%d", (int)roundf(left));
  cv.setFont(&fonts::FreeSansBold18pt7b);
  cv.setTextDatum(middle_center);
  cv.setTextColor(C_TEXT);
  int w = cv.textWidth(num);
  cv.drawString(num, cx - 6, cy - 4);
  cv.setFont(&fonts::FreeSansBold9pt7b);
  cv.setTextDatum(middle_left);
  cv.setTextColor(col);
  cv.drawString("%", cx - 6 + w / 2 + 1, cy - 8);

  cv.setFont(&fonts::Font0);
  cv.setTextDatum(middle_center);
  cv.setTextColor(C_DIM);
  cv.drawString("LEFT  5H", cx, cy + 22);
}

void drawRight(int x0) {
  long now = nowSec();

  // заголовок
  float speed = 0.03f + (100 - shownLeft) * 0.0025f;  // чем меньше лимита, тем «нервнее» искра
  starAngle += speed;
  sparkle(x0 + 5, 9, 6 + sinf(frame * 0.08f), starAngle, C_ACCENT);
  cv.setFont(&fonts::Font0);
  cv.setTextDatum(middle_left);
  cv.setTextColor(C_ACCENT);
  cv.drawString("CLAUDE", x0 + 15, 9);
  drawStatusDot(x0 + 58, 9);
  drawBattery(238, 5);

  // таймер сессии
  cv.setTextColor(C_DIM);
  cv.drawString("RESETS IN", x0, 27);
  long s = sessionReset > now ? sessionReset - now : 0;
  char t[12];
  if (sessionReset == 0) snprintf(t, sizeof(t), "--:--");
  else snprintf(t, sizeof(t), "%ld:%02ld", s / 3600, (s % 3600) / 60);
  cv.setFont(&fonts::FreeSansBold18pt7b);
  cv.setTextDatum(top_left);
  cv.setTextColor(C_TEXT);
  cv.drawString(t, x0 - 1, 34);
  // секунды мигающей точкой
  if (sessionReset) {
    cv.fillCircle(232, 56, 2, (frame / 15) % 2 ? C_ACCENT : C_TRACK);
  }
  // прогресс 5-часового окна
  float elapsed = sessionReset ? 1.f - constrain(s / 18000.f, 0.f, 1.f) : 0;
  cv.fillRoundRect(x0, 66, 104, 3, 1, C_TRACK);
  cv.fillRoundRect(x0, 66, (int)(104 * elapsed), 3, 1, C_ACCENT);

  // неделя
  cv.setFont(&fonts::Font0);
  cv.setTextDatum(middle_left);
  cv.setTextColor(C_DIM);
  cv.drawString("WEEK", x0, 84);
  uint32_t wc = levelColor(shownWeek);
  cv.setFont(&fonts::Font2);
  cv.setTextDatum(middle_right);
  cv.setTextColor(wc);
  cv.drawString(String((int)roundf(shownWeek)) + "%", 238, 84);
  cv.fillRoundRect(x0, 95, 104, 8, 4, C_TRACK);
  int ww = (int)(104 * shownWeek / 100.f);
  if (ww > 8) cv.fillRoundRect(x0, 95, ww, 8, 4, wc);

  cv.setFont(&fonts::Font0);
  cv.setTextDatum(middle_left);
  if (err.length()) {
    cv.setTextColor(C_RED);
    cv.drawString(err, x0, 118);
  } else {
    long ws = weekReset > now ? weekReset - now : 0;
    char wt[24];
    if (ws >= 86400) snprintf(wt, sizeof(wt), "resets %ldd %ldh", ws / 86400, (ws % 86400) / 3600);
    else snprintf(wt, sizeof(wt), "resets %ldh %02ldm", ws / 3600, (ws % 3600) / 60);
    cv.setTextColor(C_DIM);
    cv.drawString(wt, x0, 118);
  }
}

void drawWaiting() {
  starAngle += 0.08f;
  sparkle(120, 55, 18 + 3 * sinf(frame * 0.1f), starAngle, C_ACCENT);
  cv.setFont(&fonts::Font2);
  cv.setTextDatum(middle_center);
  cv.setTextColor(err.length() ? C_RED : C_DIM);
  cv.drawString(err.length() ? err : "connecting...", 120, 95);
  drawBattery(238, 5);
}


// ---------- общие данные для стилей ----------
long sessLeftSec() { long n = nowSec(); return sessionReset > n ? sessionReset - n : 0; }
long weekLeftSec() { long n = nowSec(); return weekReset > n ? weekReset - n : 0; }
String hm(long s) { char b[12]; snprintf(b, sizeof(b), "%ld:%02ld", s / 3600, (s % 3600) / 60); return b; }
String weekStr(long s) {
  char b[16];
  if (s >= 86400) snprintf(b, sizeof(b), "%ldd %ldh", s / 86400, (s % 86400) / 3600);
  else snprintf(b, sizeof(b), "%ldh %02ldm", s / 3600, (s % 3600) / 60);
  return b;
}

// ---------- стиль 2: TERMINAL ----------
void renderTerminal() {
  const uint32_t BG = 0x020804, G = 0x39FF7A, GD = 0x127A3A, GS = 0x06200F;
  cv.fillScreen(BG);
  for (int y = 0; y < 135; y += 3) cv.drawFastHLine(0, y, 240, GS);  // сканлайны

  cv.setFont(&fonts::Font0);
  cv.setTextDatum(top_left);
  cv.setTextColor(G);
  cv.drawString("> claude --limit", 4, 4);
  if ((frame / 15) % 2) cv.fillRect(4 + 6 * 17, 4, 6, 8, G);  // курсор
  drawBattery(238, 3, G, GD);

  float left = shownLeft;
  bool low = left <= 10;
  uint32_t numCol = low && (frame / 10) % 2 ? GD : G;

  cv.setFont(&fonts::Font7);
  cv.setTextDatum(top_left);
  cv.setTextColor(numCol);
  cv.drawString(String((int)roundf(left)), 4, 22);
  cv.setFont(&fonts::Font0);
  cv.setTextColor(GD);
  cv.drawString("SESSION %", 6, 74);

  cv.setFont(&fonts::Font7);
  cv.setTextDatum(top_right);
  cv.setTextColor(G);
  cv.drawString(sessionReset ? hm(sessLeftSec()) : String("--:--"), 236, 22);
  cv.setFont(&fonts::Font0);
  cv.setTextColor(GD);
  cv.drawString("RESET IN", 234, 74);

  auto bar = [&](int y, const char* label, float pct) {
    const int N = 22;
    int fill = (int)roundf(N * pct / 100.f);
    String b = String(label) + " [";
    for (int i = 0; i < N; i++) b += i < fill ? '#' : '.';
    b += "] " + String((int)roundf(pct)) + "%";
    cv.setTextDatum(top_left);
    cv.setTextColor(G);
    cv.drawString(b, 4, y);
  };
  bar(92, "SES", left);
  bar(104, "WK ", shownWeek);

  cv.setTextColor(err.length() ? 0xFF4040 : GD);
  cv.drawString(err.length() ? "ERR: " + err : "week reset " + weekStr(weekLeftSec()), 4, 120);
}

// ---------- стиль 3: BLOCK ----------
void renderBlock() {
  float left = shownLeft;
  uint32_t col = levelColor(left);
  if (left <= 10) col = mix(0x400000, col, 0.6f + 0.4f * sinf(frame * 0.25f));
  cv.fillScreen(col);
  const uint32_t INK = 0x101010, INK2 = mix(col, INK, 0.55f);

  cv.setFont(&fonts::Font0);
  cv.setTextDatum(top_left);
  cv.setTextColor(INK);
  cv.drawString("CLAUDE / 5H LEFT", 8, 6);
  drawBattery(234, 5, INK, INK2);

  char num[6];
  snprintf(num, sizeof(num), "%d", (int)roundf(left));
  cv.setFont(&fonts::FreeSansBold24pt7b);
  cv.setTextDatum(middle_left);
  cv.setTextColor(INK);
  cv.setTextSize(1.5f);
  cv.drawString(num, 4, 62);
  int w = cv.textWidth(num);
  cv.setTextSize(1);
  cv.setFont(&fonts::FreeSansBold18pt7b);
  cv.drawString("%", 8 + w, 50);

  cv.setFont(&fonts::FreeSansBold12pt7b);
  cv.setTextDatum(middle_right);
  cv.drawString(sessionReset ? hm(sessLeftSec()) : String("--:--"), 234, 52);
  cv.setFont(&fonts::Font0);
  cv.setTextColor(INK2);
  cv.drawString("RESET IN", 234, 72);

  cv.fillRect(0, 106, 240, 29, INK);
  cv.setFont(&fonts::Font2);
  cv.setTextDatum(middle_left);
  cv.setTextColor(levelColor(shownWeek));
  cv.drawString(String("WEEK ") + (int)roundf(shownWeek) + "%", 8, 120);
  cv.setTextDatum(middle_right);
  cv.setTextColor(err.length() ? C_RED : C_DIM);
  cv.drawString(err.length() ? err : "reset " + weekStr(weekLeftSec()), 234, 120);
}

// ---------- стиль 4: CELL (батарейка) ----------
void renderCell() {
  cv.fillScreen(C_BG);
  float left = shownLeft;
  uint32_t col = levelColor(left);
  const int X = 8, Y = 24, W = 140, H = 78, SEG = 10;

  cv.drawRoundRect(X, Y, W, H, 8, C_DIM);
  cv.drawRoundRect(X + 1, Y + 1, W - 2, H - 2, 7, C_DIM);
  cv.fillRoundRect(X + W, Y + H / 2 - 12, 7, 24, 3, C_DIM);

  int inner = W - 12;
  int segW = (inner - (SEG - 1) * 3) / SEG;
  float filled = SEG * left / 100.f;
  for (int i = 0; i < SEG; i++) {
    int sx = X + 6 + i * (segW + 3);
    float f = constrain(filled - i, 0.f, 1.f);
    uint32_t c = f > 0 ? mix(C_TRACK, col, f) : C_TRACK;
    if (i == (int)filled && left > 0 && left < 100)          // «живой» сегмент мерцает
      c = mix(C_TRACK, col, (0.4f + 0.6f * f) * (0.6f + 0.4f * sinf(frame * 0.2f)));
    cv.fillRoundRect(sx, Y + 6, segW, H - 12, 3, c);
  }

  char num[8];
  snprintf(num, sizeof(num), "%d%%", (int)roundf(left));
  cv.setFont(&fonts::FreeSansBold18pt7b);
  cv.setTextDatum(middle_center);
  cv.setTextColor(C_BG);
  cv.drawString(num, X + W / 2 + 1, Y + H / 2 + 1);   // тень
  cv.setTextColor(C_TEXT);
  cv.drawString(num, X + W / 2, Y + H / 2);

  cv.setFont(&fonts::Font0);
  cv.setTextDatum(top_left);
  cv.setTextColor(C_ACCENT);
  cv.drawString("CLAUDE CHARGE", 8, 8);
  drawBattery(238, 5);

  const int RX = 166;
  cv.setTextColor(C_DIM);
  cv.drawString("RESET", RX, 30);
  cv.setFont(&fonts::FreeSansBold12pt7b);
  cv.setTextColor(C_TEXT);
  cv.drawString(sessionReset ? hm(sessLeftSec()) : String("--:--"), RX, 42);

  cv.setFont(&fonts::Font0);
  cv.setTextColor(C_DIM);
  cv.drawString("WEEK", RX, 74);
  cv.setFont(&fonts::FreeSansBold12pt7b);
  cv.setTextColor(levelColor(shownWeek));
  cv.drawString(String((int)roundf(shownWeek)) + "%", RX, 86);

  cv.setFont(&fonts::Font0);
  cv.setTextColor(err.length() ? C_RED : C_DIM);
  cv.drawString(err.length() ? err : "week " + weekStr(weekLeftSec()), 8, 116);
}


// ---------- стиль 5: CLASSIC (первая версия) ----------
uint16_t classicColor(int leftPct) {
  if (leftPct > 50) return TFT_GREEN;
  if (leftPct > 20) return TFT_YELLOW;
  return TFT_RED;
}
void classicBar(int x, int y, int w, int h, int pct, uint16_t col) {
  cv.drawRoundRect(x, y, w, h, 3, TFT_DARKGREY);
  cv.fillRoundRect(x + 2, y + 2, (w - 4) * constrain(pct, 0, 100) / 100, h - 4, 2, col);
}
void renderClassic() {
  cv.fillScreen(TFT_BLACK);
  cv.setFont(&fonts::Font0);
  cv.setTextDatum(top_left);
  int sLeft = 100 - sessionUsed, wLeft = 100 - weekUsed;
  long sSec = sessLeftSec(), wSec = weekLeftSec();

  cv.setTextColor(TFT_LIGHTGREY);
  cv.setTextSize(1);
  cv.setCursor(6, 4);
  cv.print("SESSION (5h)");

  cv.setTextColor(classicColor(sLeft));
  cv.setTextSize(5);
  cv.setCursor(6, 18);
  cv.printf("%d%%", sLeft);

  cv.setTextColor(TFT_WHITE);
  cv.setTextSize(2);
  cv.setCursor(150, 22);
  cv.printf("%ldh", sSec / 3600);
  cv.setCursor(150, 44);
  cv.printf("%02ldm", (sSec % 3600) / 60);

  classicBar(6, 64, 228, 14, sLeft, classicColor(sLeft));

  cv.setTextColor(TFT_LIGHTGREY);
  cv.setTextSize(1);
  cv.setCursor(6, 88);
  cv.printf("WEEK  reset in %ldd %ldh", wSec / 86400, (wSec % 86400) / 3600);

  cv.setTextColor(classicColor(wLeft));
  cv.setTextSize(2);
  cv.setCursor(180, 84);
  cv.printf("%d%%", wLeft);

  classicBar(6, 104, 228, 12, wLeft, classicColor(wLeft));

  cv.setTextColor(TFT_DARKGREY);
  cv.setTextSize(1);
  cv.setCursor(6, 124);
  cv.printf("bat %d%%", M5.Power.getBatteryLevel());
  if (err.length()) {
    cv.setTextColor(TFT_RED);
    cv.setCursor(90, 124);
    cv.print(err);
  }
}

void drawToast() {
  if (millis() > toastUntil) return;
  const char* name = STYLE_NAMES[style];
  cv.setTextSize(1);
  cv.setFont(&fonts::FreeSansBold9pt7b);
  int w = cv.textWidth(name) + 24;
  cv.fillRoundRect(120 - w / 2, 54, w, 28, 14, 0x000000);
  cv.drawRoundRect(120 - w / 2, 54, w, 28, 14, C_ACCENT);
  cv.setTextDatum(middle_center);
  cv.setTextColor(C_TEXT);
  cv.drawString(name, 120, 68);
}

void render() {
  if (sessionUsed < 0) { cv.fillScreen(C_BG); drawWaiting(); }
  else switch (style) {
    case 1:  renderTerminal(); break;
    case 2:  renderBlock(); break;
    case 3:  renderCell(); break;
    case 4:  renderClassic(); break;
    default: cv.fillScreen(C_BG); drawRing(64, 72); drawRight(130); break;
  }
  drawToast();
  cv.pushSprite(0, 0);
  frame++;
}


void farewell(const char* why) {
  M5.Display.setBrightness(90);
  for (int i = 0; i < 30; i++) {           // короткая анимация прощания
    cv.fillScreen(C_BG);
    float t = i / 29.f;
    sparkle(120, 55, 22 * (1 - t) + 2, starAngle += 0.25f, mix(C_ACCENT, C_BG, t));
    cv.setFont(&fonts::Font2);
    cv.setTextSize(1);
    cv.setTextDatum(middle_center);
    cv.setTextColor(mix(C_TEXT, C_BG, t));
    cv.drawString(why, 120, 98);
    cv.pushSprite(0, 0);
    delay(33);
  }
  M5.Speaker.tone(1800, 60); delay(80); M5.Speaker.tone(1200, 90); delay(120);
  M5.Display.setBrightness(0);
}

// полное выключение (кнопка питания)
void shutdown(const char* why) {
  farewell(why);
  M5.Power.powerOff();
}

// ---------- setup / loop ----------
void setup() {
  auto cfg = M5.config();
  M5.begin(cfg);

  M5.Display.setRotation(1);
  M5.Display.setBrightness(90);
  M5.Speaker.setVolume(80);
  cv.setColorDepth(16);
  cv.createSprite(240, 135);
  M5.BtnB.setHoldThresh(1000);
  prefs.begin("climit", false);
  style = prefs.getInt("style", 0) % STYLES;
  flipped = prefs.getBool("flip", false);
  M5.Display.setRotation(flipped ? 3 : 1);

  WiFi.mode(WIFI_STA);
  serverUrl = prefs.getString("srv", "");
  if (WiFi.status() != WL_CONNECTED) WiFi.begin(WIFI_SSID, WIFI_PASS);
  unsigned long t = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t < 15000) { M5.update(); render(); delay(30); }
  fetchUsage();
  lastFetch = lastInput = millis();
}

void loop() {
  M5.update();

  if (M5.BtnPWR.wasClicked()) shutdown("bye!");

  bool anyPress = M5.BtnA.wasPressed() || M5.BtnB.wasPressed();
  if (anyPress) {
    lastInput = millis();
    if (dimmed) {                       // первое нажатие только будит экран
      M5.Display.setBrightness(90); dimmed = false;
      return;
    }
  }
  if (M5.BtnA.wasPressed()) {
    style = (style + 1) % STYLES;
    prefs.putInt("style", style);
    toastUntil = millis() + 1200;
    M5.Speaker.tone(3200, 25);
  }
  if (M5.BtnB.wasHold()) {
    flipped = !flipped;
    prefs.putBool("flip", flipped);
    M5.Display.setRotation(flipped ? 3 : 1);
    M5.Speaker.tone(2000, 40);
  } else if (M5.BtnB.wasClicked()) {
    lastFetch = millis();
    fetchUsage();
    M5.Speaker.tone(2800, 20);
  }
  if (!dimmed && millis() - lastInput > 45000) { M5.Display.setBrightness(20); dimmed = true; }

  // без связи опрашиваем чаще, чтобы быстро понять, что ПК выключен
  unsigned long interval = offlineSince ? 2000 : 30000;
  if (millis() - lastFetch > interval) { lastFetch = millis(); fetchUsage(); }
  if (offlineSince && millis() - offlineSince > OFFLINE_OFF_MS) shutdown("PC off, bye");

  if (sessionUsed >= 0) {  // плавная анимация чисел
    shownLeft += ((100 - sessionUsed) - shownLeft) * 0.12f;
    shownWeek += ((100 - weekUsed) - shownWeek) * 0.12f;
  }

  render();
  delay(33);
}
