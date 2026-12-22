// LimitStick v3 — M5StickC Plus2
// Плата: M5StickCPlus2. Библиотеки: M5Unified, ArduinoJson, U8g2
//
// Кнопка A (большая, M5)   — следующий экран (запоминается); держать 2 сек — настройка Wi-Fi
// Кнопка B (сбоку)         — обновить сейчас; держать 1 сек — перевернуть экран
// Кнопка питания           — выключить или включить стик
// Любая кнопка будит экран и закрывает сообщение.
//
// Wi-Fi настраивается с телефона (portal.h), компьютер стик находит сам.
// Яркость, звук, тихие часы и поведение без компьютера задаются в панели на компьютере.

#include <M5Unified.h>
#include <U8g2lib.h>   // только шрифт с кириллицей
#include <WiFi.h>
#include <WiFiUdp.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <Preferences.h>

const char* FW = "3.0";
const uint16_t DISCOVERY_PORT = 8771;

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
Preferences prefs;

// данные с компьютера
int  sessionUsed = -1, weekUsed = -1, prevLeft = -1, proj = -1;
long sessionReset = 0, weekReset = 0, serverNow = 0, etaAt = 0, tzOff = 0, warnedReset = 0;
float rate = -1;
int8_t sparkV[60];
int  sparkN = 0;
bool demo = false;
long lastPing = -1, lastMsg = -1;
unsigned long fetchedAtMs = 0, lastInput = 0;
String err = "";

// настройки из панели (запоминаются в стике)
int  cfgBri = 90, cfgDim = 45, cfgVol = 80, cfgW1 = 20, cfgW2 = 10;
bool cfgQuiet = false, cfgClock = false, cfgMotion = true, cfgWf = true;

// экран
float shownLeft = 0, shownWeek = 0, starAngle = 0;
bool flipped = false, dimmed = false;
uint32_t frame = 0;
int style = 0;
const int STYLES = 9;
const char* STYLE_NAMES[STYLES] = {"ORBIT", "TERMINAL", "BLOCK", "CELL", "CLASSIC", "FORECAST", "GRAPH", "LUMI", "CLOCK"};
unsigned long toastUntil = 0;
int  batLvl = 0;
bool batChg = false;

// сеть живёт в отдельной задаче, чтобы анимация не замирала
SemaphoreHandle_t netMux;
String netBody, serverUrl;
volatile int netCode = 0;             // 200 — есть ответ, -1 — нет компьютера, -2 — нет Wi-Fi
volatile bool netReady = false, netNow = false, netBusy = false, portalActive = false;
unsigned long offlineSince = 0;       // когда пропала связь (0 — связь есть)
bool everOnline = false;

void shutdown(const char* why);
void screenshot();
void tone(int hz, int ms) { if (cfgVol > 0 && !cfgQuiet) M5.Speaker.tone(hz, ms); }
void wakeScreen() { lastInput = millis(); if (dimmed) { dimmed = false; M5.Display.setBrightness(cfgBri); } }
char serialKey() { return Serial.available() ? Serial.read() : 0; }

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

void beepReset() { tone(2600, 70); delay(90); tone(3600, 120); }
void beepLow()   { tone(900, 200); }

// ---------- рисование ----------
void drawBattery(int xRight, int y, uint32_t fg = C_TEXT, uint32_t dim = C_DIM, bool label = true) {
  auto datum = cv.getTextDatum();
  int lvl = batLvl;
  bool chg = batChg;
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
  cv.drawString(String(label ? "STICK " : "") + lvl + "%", x - 4, y + 5);
  cv.setTextDatum(datum);   // дальше текст рисуют с прежним выравниванием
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
  cv.drawString("CLAUDE", x0 + 13, 9);
  drawStatusDot(x0 + 53, 9);
  drawBattery(238, 5, C_TEXT, C_DIM, false);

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
  cv.drawString(err.length() ? err : "connecting...", 120, 92);
  if (err == "pc offline") { cv.setFont(&fonts::Font0); cv.setTextColor(C_DIM); cv.drawString("start the app on your PC", 120, 110); }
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
  cv.printf("bat %d%%", batLvl);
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

// ---------- сеть ----------
// спрашиваем всю сеть, где приложение; true — нашли, адрес в serverUrl
bool discoverServer() {
  WiFiUDP udp;
  if (!udp.begin(DISCOVERY_PORT + 1)) return false;
  bool found = false;
  for (int i = 0; i < 3 && !found; i++) {
    udp.beginPacket(WiFi.broadcastIP(), DISCOVERY_PORT);
    udp.print("LIMITSTICK?");
    udp.endPacket();
    unsigned long t = millis();
    while (!found && millis() - t < 400) {
      if (udp.parsePacket() > 0) {
        char buf[32] = {};
        udp.read(buf, sizeof(buf) - 1);
        int port = 0;
        if (sscanf(buf, "LIMITSTICK:%d", &port) == 1 && port > 0) {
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

int httpGet(String& body) {
  if (!serverUrl.length()) return -1;
  HTTPClient http;
  http.setConnectTimeout(1500);
  http.setTimeout(4000);
  if (!http.begin(serverUrl + "?fw=" + FW + "&bat=" + batLvl + "&chg=" + (batChg ? 1 : 0) + "&rssi=" + WiFi.RSSI() +
                  "&scr=" + STYLE_NAMES[style])) return -1;
  int code = http.GET();
  if (code == 200) body = http.getString();
  http.end();
  return code;
}

void netTask(void*) {
  unsigned long last = 0, lastJoin = 0;
  bool ok = false;
  for (;;) {
    delay(50);
    if (portalActive || !(netNow || !last || millis() - last > (ok ? 15000UL : 2000UL))) continue;
    netBusy = true;
    netNow = false;
    String body;
    int code = -2;
    if (WiFi.status() == WL_CONNECTED) {
      code = httpGet(body);
      if (code != 200) code = discoverServer() ? httpGet(body) : -1;   // адрес сменился — ищем заново
      if (code != 200) code = -1;
    } else if (millis() - lastJoin > 10000) {
      lastJoin = millis();
      WiFi.reconnect();
    }
    ok = code == 200;
    last = millis();
    xSemaphoreTake(netMux, portMAX_DELAY);
    netBody = body;
    netCode = code;
    netReady = true;
    xSemaphoreGive(netMux);
    netBusy = false;
  }
}

#include "screens.h"

void render() {
  bool night = offlineSince && cfgClock && everOnline && millis() - offlineSince > 20000;
  if (sessionUsed < 0) { cv.fillScreen(C_BG); drawWaiting(); }
  else switch (night ? 8 : style) {
    case 1:  renderTerminal(); break;
    case 2:  renderBlock(); break;
    case 3:  renderCell(); break;
    case 4:  renderClassic(); break;
    case 5:  renderForecast(); break;
    case 6:  renderGraph(); break;
    case 7:  renderPet(); break;
    case 8:  renderClock(); break;
    default: cv.fillScreen(C_BG); drawRing(64, 72); drawRight(130); break;
  }
  if (demo && sessionUsed >= 0) {
    cv.setFont(&fonts::Font0); cv.setTextSize(1); cv.setTextDatum(bottom_right);
    cv.setTextColor(C_BG, C_ACCENT); cv.drawString(" DEMO ", 240, 135); cv.setTextColor(C_TEXT);
  }
  drawOverlay();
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
  tone(1800, 60); delay(80); tone(1200, 90); delay(120);
  M5.Display.setBrightness(0);
}

// полное выключение (кнопка питания)
void shutdown(const char* why) {
  farewell(why);
  M5.Power.powerOff();
}

#include "portal.h"

// ---------- ответ компьютера ----------
void applyConfig(JsonObject c) {
  if (c.isNull()) return;
  int bri = c["bri"] | cfgBri, dim = c["dim"] | cfgDim, vol = c["vol"] | cfgVol;
  bool clk = c["clock"] | cfgClock;
  cfgQuiet = c["quiet"] | false;
  cfgMotion = c["motion"] | true;
  cfgWf = c["wf"] | true;
  cfgW1 = c["w1"] | 20;
  cfgW2 = c["w2"] | 10;
  if (bri != cfgBri) { cfgBri = bri; prefs.putInt("bri", bri); wakeScreen(); M5.Display.setBrightness(bri); }
  if (dim != cfgDim) { cfgDim = dim; prefs.putInt("dim", dim); }
  if (vol != cfgVol) { cfgVol = vol; prefs.putInt("vol", vol); M5.Speaker.setVolume(vol); }
  if (clk != cfgClock) { cfgClock = clk; prefs.putBool("clock", clk); }
}

void applyUsage(JsonDocument& doc) {
  serverNow = doc["now"];
  tzOff = doc["tz"];
  demo = doc["demo"] | false;
  fetchedAtMs = millis();
  applyConfig(doc["cfg"]);

  long ping = doc["ping"] | 0L, msg = doc["msg_id"] | 0L;
  if (lastPing >= 0 && ping != lastPing && ping > 0) {
    overlay("I'm here!", "", C_ACCENT, 6000);
    if (cfgVol == 0) M5.Speaker.setVolume(120);           // «найти стик» слышно даже без звука
    for (int i = 0; i < 6; i++) { M5.Speaker.tone(i % 2 ? 3600 : 2600, 120); delay(150); }
    M5.Speaker.setVolume(cfgVol);
  }
  if (lastMsg >= 0 && msg != lastMsg && msg > 0) {
    overlay("Message", doc["msg"] | "", C_ACCENT, 20000);
    tone(2800, 60); delay(90); tone(3400, 60);
  }
  lastPing = ping;
  lastMsg = msg;

  if (!doc["ok"]) {                                       // приложение работает, но лимитов нет
    String ec = doc["error_code"] | "";
    err = ec == "cookie" ? "update session key" : ec == "cloudflare" ? "claude.ai blocked" : ec == "net" ? "PC: no internet"
        : ec == "init" ? "loading..." : ec == "no_source" ? "finish setup on PC" : "claude.ai error";
    return;
  }
  err = "";
  sessionUsed  = doc["session_used"];
  weekUsed     = doc["week_used"];
  sessionReset = doc["session_reset"];
  weekReset    = doc["week_reset"];
  rate  = doc["rate"] | -1.f;
  proj  = doc["proj"] | -1;
  etaAt = doc["eta"] | 0L;
  sparkN = 0;
  for (JsonVariant v : doc["spark"].as<JsonArray>()) if (sparkN < 60) sparkV[sparkN++] = v.as<int>();

  int left = 100 - sessionUsed;
  if (prevLeft >= 0) {
    if (left - prevLeft >= 30) { overlay("Limit is back!", String(left) + "% available", C_GREEN, 8000); beepReset(); }
    else if (prevLeft > cfgW2 && left <= cfgW2) { overlay(String(left) + "% left", "reset at " + clockStr(sessionReset), C_RED, 8000); beepLow(); }
    else if (prevLeft > cfgW1 && left <= cfgW1) { overlay(String(left) + "% left", "reset at " + clockStr(sessionReset), C_AMBER, 6000); beepLow(); }
    else if (cfgWf && etaAt && sessionUsed >= 40 && sessionReset - etaAt >= 900 && abs(warnedReset - sessionReset) > 120) {
      warnedReset = sessionReset;
      overlay("Slow down", "runs out at " + clockStr(etaAt), C_AMBER, 8000);
      tone(1400, 120);
    }
  }
  prevLeft = left;
}

void handleNet() {
  if (!netReady) return;
  xSemaphoreTake(netMux, portMAX_DELAY);
  String body = netBody;
  int code = netCode;
  netBody = "";
  netReady = false;
  xSemaphoreGive(netMux);
  if (code == 200) {
    JsonDocument doc;
    offlineSince = 0;
    everOnline = true;
    if (deserializeJson(doc, body)) err = "bad reply";
    else applyUsage(doc);
  } else {
    err = code == -2 ? "no wifi" : "pc offline";
    if (!offlineSince) offlineSince = max(1UL, millis());
  }
}

// по USB: S — снимок экрана, R — обновить, N — следующий экран, 0..8 — выбрать экран, W — настройка Wi-Fi
void screenshot() {
  Serial.printf("\nSHOT %d %d\n", cv.width(), cv.height());
  Serial.write((const uint8_t*)cv.getBuffer(), cv.width() * cv.height() * 2);
  Serial.flush();
}

void setStyle(int s) {
  style = s % STYLES;
  prefs.putInt("style", style);
  toastUntil = millis() + 1200;
}

void readBattery() {
  batLvl = constrain((int)M5.Power.getBatteryLevel(), 0, 100);
  batChg = M5.Power.isCharging() == m5::Power_Class::is_charging;
}

// ---------- setup / loop ----------
void setup() {
  auto cfg = M5.config();
  cfg.serial_baudrate = 921600;
  M5.begin(cfg);

  prefs.begin("climit", false);
  style = constrain((int)prefs.getInt("style", 0), 0, STYLES - 1);
  flipped = prefs.getBool("flip", false);
  serverUrl = prefs.getString("srv", "");
  cfgBri = prefs.getInt("bri", cfgBri);
  cfgDim = prefs.getInt("dim", cfgDim);
  cfgVol = prefs.getInt("vol", cfgVol);
  cfgClock = prefs.getBool("clock", cfgClock);

  M5.Display.setRotation(flipped ? 3 : 1);
  M5.Display.setBrightness(cfgBri);
  M5.Speaker.setVolume(cfgVol);
  cv.setColorDepth(16);
  cv.createSprite(240, 135);
  M5.BtnA.setHoldThresh(2000);
  M5.BtnB.setHoldThresh(1000);
  readBattery();
  lastInput = millis();

  netMux = xSemaphoreCreateMutex();
  WiFi.mode(WIFI_STA);
  if (!wifiSaved()) setupPortal();              // первый запуск; выходит только перезагрузкой
  WiFi.begin();                                 // сеть и пароль стик помнит сам
  xTaskCreatePinnedToCore(netTask, "net", 8192, nullptr, 1, nullptr, 0);
}

void loop() {
  M5.update();
  handleNet();

  if (M5.BtnPWR.wasClicked()) shutdown("bye!");
  static bool swallow = false;                  // нажатие, которое будит экран, больше ничего не делает
  if (M5.BtnA.wasPressed() || M5.BtnB.wasPressed()) {
    swallow = dimmed || ovUntil;
    ovUntil = 0;
    wakeScreen();
  }
  if (M5.BtnA.wasHold()) setupPortal();
  else if (M5.BtnA.wasClicked() && !swallow) { setStyle(style + 1); tone(3200, 25); }
  if (M5.BtnB.wasHold()) {
    flipped = !flipped;
    prefs.putBool("flip", flipped);
    M5.Display.setRotation(flipped ? 3 : 1);
    tone(2000, 40);
  } else if (M5.BtnB.wasClicked() && !swallow) { netNow = true; tone(2800, 20); }

  char k = serialKey();
  if (k == 'S') screenshot();
  else if (k == 'N') setStyle(style + 1);
  else if (k >= '0' && k <= '8') setStyle(k - '0');
  else if (k == 'W') setupPortal();
  else if (k == 'R') netNow = true;

  static unsigned long lastBat = 0, lastMove = 0;
  if (millis() - lastBat > 5000) { lastBat = millis(); readBattery(); }
  if (millis() - lastMove > 150) {              // взяли в руки — включаем экран
    lastMove = millis();
    static float px = 0, py = 0, pz = 0;
    float x = 0, y = 0, z = 0;
    if (cfgMotion && M5.Imu.isEnabled() && M5.Imu.getAccel(&x, &y, &z)) {
      if (dimmed && fabsf(x - px) + fabsf(y - py) + fabsf(z - pz) > 0.35f) wakeScreen();
      px = x; py = y; pz = z;
    }
  }
  if (cfgDim && !dimmed && millis() - lastInput > cfgDim * 1000UL) {
    M5.Display.setBrightness(min(cfgBri, 20));
    dimmed = true;
  }

  // без компьютера выключаемся, если в панели не выбраны часы
  unsigned long grace = everOnline ? 20000 : 40000;
  if (offlineSince && !(cfgClock && everOnline) && millis() - offlineSince > grace)
    shutdown(err == "no wifi" ? "no wifi, bye" : "PC off, bye");

  if (sessionUsed >= 0) {                       // плавная анимация чисел
    shownLeft += ((100 - sessionUsed) - shownLeft) * 0.12f;
    shownWeek += ((100 - weekUsed) - shownWeek) * 0.12f;
  }
  render();
  delay(25);
}
