// LimitStick — M5StickC Plus и Plus2
// Плата: M5StickCPlus2 или M5StickCPlus (Partition Scheme: Huge APP). Библиотеки: M5Unified, ArduinoJson, U8g2
//
// Нижняя боковая кнопка    — следующий экран, в меню вниз
// Верхняя боковая кнопка   — предыдущий экран, в меню вверх (меняются местами при перевороте)
// M5                       — обновить, в меню выбрать; держать — открыть меню
// Обе боковые вместе       — на уровень назад
// Кнопка питания, держать  — выключить, с отсчётом 3-2-1
// Первое нажатие на погасший экран или сигнал только будит и закрывает его.
//
// Файлы: pip.h — персонаж, scenes.h — его сценки, screens.h — экраны, sound.h — сигналы, ask.h — ответ на запрос разрешения, menu.h — меню, portal.h — Wi-Fi с телефона, usb.h — настройка из установщика.

#include <M5Unified.h>
#include <U8g2lib.h>   // только шрифт с кириллицей
#include <WiFi.h>
#include <WiFiUdp.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <Preferences.h>

const char* FW = "4.1";
const uint16_t DISCOVERY_PORT = 8771;

// ---------- палитра (RGB888) ----------
constexpr uint32_t C_BG     = 0x140E0A;
constexpr uint32_t C_TRACK  = 0x32261C;
constexpr uint32_t C_CARD   = 0x211812;
constexpr uint32_t C_TEXT   = 0xFCEFDC;
constexpr uint32_t C_DIM    = 0xA08A76;
constexpr uint32_t C_ACCENT = 0xEBA45A;  // цвет Пипа
constexpr uint32_t C_GREEN  = 0x3DDC97;
constexpr uint32_t C_AMBER  = 0xFFB547;
constexpr uint32_t C_RED    = 0xFF5A5F;
constexpr uint32_t C_BLUE   = 0x5CB8E6;  // линия ChatGPT рядом с Claude
constexpr uint32_t TFT_WHITE_RGB = 0xFFFFFF;

M5Canvas cv(&M5.Display);
Preferences prefs;

// данные с компьютера
int  sessionUsed = -1, weekUsed = -1, prevLeft = -1, prevWeek = -1, proj = -1;
long sessionReset = 0, weekReset = 0, serverNow = 0, etaAt = 0, tzOff = 0, warnedReset = 0;
float rate = -1;
bool gptMain = false;                 // главные лимиты сейчас от ChatGPT
long win = 18000;                     // длина главного окна, с
// ChatGPT рядом с Claude, когда в настройках выбраны оба
bool gptOn = false;
int  gLeft = -1, gWeek = -1, gPrev = -1, gPrevWeek = -1;
long gReset = 0, gWeekReset = 0, gWin = 18000, gEta = 0;
float gRate = -1;
int  gProj = -1, gSparkN = 0;
int8_t gSpark[60];
String gErr = "";
int8_t sparkV[60];
int  sparkN = 0;
bool demo = false;
long lastPing = -1, lastMsg = -1;
unsigned long fetchedAtMs = 0, lastInput = 0;
String err = "";

// настройки из панели (запоминаются в стике)
int  cfgBri = 128, cfgDim = 0, cfgVol = 255, cfgW1 = 20, cfgW2 = 10, cfgK1 = 20, cfgK2 = 10;
bool cfgQuiet = false, cfgClock = false, cfgMotion = true, cfgWf = true, cfgRu = true, cfgHere = true, cfgAwake = true, cfgQuick = true;
int  cfgPip = 0, cfgParty = 10;       // набор сценок и сколько секунд Пип радуется
int  cfgScreens = 4095, cfgPc = 31, cfgShow = 0, cfgPipSvc = 2, cfgGraphSvc = 2, cfgWorkSvc = 2;   // по биту на экран и на датчик
String pendingSet;                    // изменено кнопками, ещё не отправлено в приложение

// чем занят Claude или ChatGPT (Codex)
enum { CL_IDLE, CL_WORK, CL_WAIT, CL_DONE, CL_BG };
int  clSt = CL_IDLE, clBg = 0;
long clSec = 0, lastWait = -1, lastDone = -1, lastTest = -1, lastUac = -1, lastBg = -1;
unsigned long clAt = 0;
String clProject, doneProject;        // закончить могла и не та сессия, что сейчас на экране
long doneSec = 0;
unsigned long doneAt = 0;
bool clRepeat = false, clGpt = false, doneGpt = false;   // это работа ChatGPT

// нагрузка компьютера
const int PC_HIST = 60;
float pcV[8] = {-1, -1, 0, 0, -1, -1, 0, 0};
uint8_t pcHist[5][PC_HIST] = {};
int  pcHead = 0;
bool pcReady = false;
int pcPct(int i) {                    // видеокарта, температура, видеопамять, процессор, память
  float v = i == 0 ? pcV[0] : i == 1 ? pcV[1] : i == 2 ? (pcV[3] > 0 ? pcV[2] / pcV[3] * 100 : 0) : i == 3 ? pcV[4] : pcV[5];
  return constrain((int)roundf(v), 0, 100);
}

// экран
unsigned long pwrSince = 0;           // когда нажали кнопку питания
float shownLeft = 0, shownWeek = 0, starAngle = 0;
bool flipped = false, swapSides = false, dimmed = false;
uint32_t frame = 0;
int style = 0;
const int STYLES = 12, S_CLOCK = 8, S_PC = 9, S_GPT = 11;
double tokV[3] = {-1, -1, -1};          // токены: сегодня, 7 дней, всё время
long tokSince = 0;
const char* STYLE_NAMES[STYLES] = {"ORBIT", "TERMINAL", "BLOCK", "CELL", "CLASSIC", "FORECAST", "GRAPH", "PIP", "CLOCK", "PC", "TOKENS", "CHATGPT"};
const char* service() { return gptMain ? "CHATGPT" : "CLAUDE"; }
String winName(long w) { return w == 604800 ? String("WEEK") : w >= 86400 ? String(w / 86400) + "D" : String(w / 3600) + "H"; }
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
void storeConfig();
void setupPortal();
void sendAnswer();
extern String answerQuery;
const char* L(const char* ru, const char* en) { return cfgRu ? ru : en; }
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
bool pcOnline() { return everOnline && !offlineSince; }

// перечёркнутый значок — связи нет; мигает, пока стик подключается
void drawNoLink(int x, int y) { if (frame / 10 % 2) cv.drawWideLine(x, y + 9, x + 11, y, 0.7f, C_RED); }

void drawWifiIcon(int x, int y, uint32_t fg, uint32_t dim) {
  bool on = WiFi.status() == WL_CONNECTED;
  static int rssi = 0;
  static unsigned long at = 0;
  if (on && (!at || millis() - at > 2000)) { at = millis(); rssi = WiFi.RSSI(); }
  int lv = !on ? 0 : rssi > -62 ? 3 : rssi > -74 ? 2 : 1;
  cv.fillCircle(x + 5, y + 8, 1, lv ? fg : dim);
  cv.fillArc(x + 5, y + 9, 4, 5, 225, 315, lv > 1 ? fg : dim);
  cv.fillArc(x + 5, y + 9, 7, 8, 225, 315, lv > 2 ? fg : dim);
  if (!on) drawNoLink(x, y);
}

void drawPcIcon(int x, int y, uint32_t fg, uint32_t dim) {
  bool on = pcOnline();
  uint32_t c = on ? fg : dim;
  cv.drawRect(x, y, 12, 8, c);
  if (on) cv.fillRect(x + 2, y + 2, 8, 4, c);
  cv.drawFastHLine(x + 5, y + 8, 2, c);
  cv.drawFastHLine(x + 3, y + 9, 6, c);
  if (!on) drawNoLink(x, y);
}

// правый верхний угол на всех экранах: Wi-Fi, компьютер, батарея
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
  if (label) {
    cv.setFont(&fonts::Font0);
    cv.setTextSize(1);
    cv.setTextDatum(middle_right);
    cv.setTextColor(dim);
    cv.drawString(String(lvl) + "%", x - 4, y + 5);
    x -= 28;
  }
  drawPcIcon(x - 17, y, fg, dim);
  drawWifiIcon(x - 33, y - 1, fg, dim);
  cv.setFont(&fonts::Font0);
  cv.setTextDatum(datum);   // дальше текст рисуют с прежним выравниванием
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
  cv.drawString("LEFT  " + winName(win), cx, cy + 22);
}

void drawRight(int x0) {
  long now = nowSec();

  // заголовок
  float speed = 0.03f + (100 - shownLeft) * 0.0025f;  // чем меньше лимита, тем «нервнее» искра
  starAngle += speed;
  sparkle(x0 + (gptMain ? 1 : 5), 9, 6 + sinf(frame * 0.08f), starAngle, C_ACCENT);
  cv.setFont(&fonts::Font0);
  cv.setTextDatum(middle_left);
  cv.setTextColor(C_ACCENT);
  cv.drawString(service(), x0 + (gptMain ? 8 : 13), 9);   // «CHATGPT» длиннее: иначе упрётся в значок Wi-Fi
  drawBattery(238, 5, C_TEXT, C_DIM, false);

  // таймер сессии
  cv.setTextColor(C_DIM);
  cv.drawString("RESETS IN", x0, 27);
  long s = sessionReset > now ? sessionReset - now : 0;
  char t[12];
  if (sessionReset == 0) snprintf(t, sizeof(t), "--:--");
  else if (s >= 86400) snprintf(t, sizeof(t), "%ldd %ldh", s / 86400, (s % 86400) / 3600);
  else snprintf(t, sizeof(t), "%ld:%02ld", s / 3600, (s % 3600) / 60);
  if (s >= 86400) cv.setFont(&fonts::FreeSansBold12pt7b);
  else cv.setFont(&fonts::FreeSansBold18pt7b);
  cv.setTextDatum(top_left);
  cv.setTextColor(C_TEXT);
  cv.drawString(t, x0 - 1, 34);
  // секунды мигающей точкой
  if (sessionReset) {
    cv.fillCircle(232, 56, 2, (frame / 15) % 2 ? C_ACCENT : C_TRACK);
  }
  // прогресс окна
  float elapsed = sessionReset ? 1.f - constrain(s / (float)win, 0.f, 1.f) : 0;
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

void drawWaiting();       // ниже, рисует Пипа

// ---------- общие данные для стилей ----------
long sessLeftSec() { long n = nowSec(); return sessionReset > n ? sessionReset - n : 0; }
long weekLeftSec() { long n = nowSec(); return weekReset > n ? weekReset - n : 0; }
String weekStr(long s);
String hm(long s) { if (s >= 86400) return weekStr(s); char b[12]; snprintf(b, sizeof(b), "%ld:%02ld", s / 3600, (s % 3600) / 60); return b; }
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
  cv.drawString(gptMain ? "> chatgpt --limit" : "> claude --limit", 4, 4);
  if ((frame / 15) % 2) cv.fillRect(4 + 6 * (gptMain ? 18 : 17), 4, 6, 8, G);  // курсор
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

  if (sessLeftSec() >= 86400) cv.setFont(&fonts::Font4);   // в Font7 нет букв
  else cv.setFont(&fonts::Font7);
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
  cv.drawString(String(service()) + " / " + winName(win) + " LEFT", 8, 6);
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
  cv.drawString(String(service()) + " CHARGE", 8, 8);
  drawBattery(238, 5);

  const int RX = 166;
  cv.setTextColor(C_DIM);
  cv.drawString("RESET", RX, 30);
  if (sessLeftSec() >= 86400) cv.setFont(&fonts::FreeSansBold9pt7b);
  else cv.setFont(&fonts::FreeSansBold12pt7b);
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
  cv.printf("%s (%s)", service(), winName(win).c_str());

  cv.setTextColor(classicColor(sLeft));
  cv.setTextSize(5);
  cv.setCursor(6, 18);
  cv.printf("%d%%", sLeft);

  cv.setTextColor(TFT_WHITE);
  cv.setTextSize(2);
  cv.setCursor(150, 22);
  cv.printf(sSec >= 86400 ? "%ldd" : "%ldh", sSec >= 86400 ? sSec / 86400 : sSec / 3600);
  cv.setCursor(150, 44);
  if (sSec >= 86400) cv.printf("%ldh", (sSec % 86400) / 3600);
  else cv.printf("%02ldm", (sSec % 3600) / 60);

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

  drawBattery(236, 4, TFT_WHITE_RGB, C_DIM);
  cv.setTextSize(1);
  if (err.length()) {
    cv.setTextColor(TFT_RED);
    cv.setCursor(6, 124);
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
  xSemaphoreTake(netMux, portMAX_DELAY);
  String set = pendingSet;
  xSemaphoreGive(netMux);
  HTTPClient http;
  http.setConnectTimeout(1500);
  http.setTimeout(4000);
  if (!http.begin(serverUrl + "?fw=" + FW + "&bat=" + batLvl + "&chg=" + (batChg ? 1 : 0) + "&rssi=" + WiFi.RSSI() +
                  "&scr=" + STYLE_NAMES[style] + "&pc=1" + (set.length() ? "&set=" + set : String()))) return -1;
  int code = http.GET();
  if (code == 200) {
    body = http.getString();
    xSemaphoreTake(netMux, portMAX_DELAY);
    if (pendingSet == set) pendingSet = "";     // приложение запомнило
    xSemaphoreGive(netMux);
  }
  http.end();
  return code;
}

void netTask(void*) {
  unsigned long last = 0, lastJoin = 0;
  bool ok = false;
  for (;;) {
    delay(50);
    if (portalActive || !(netNow || answerQuery.length() || !last || millis() - last > (!ok || clSt == CL_WORK || clSt == CL_WAIT || style == S_PC ? 2000UL : 4000UL))) continue;
    netBusy = true;
    netNow = false;
    sendAnswer();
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
#include "sound.h"
void centerText(const String& s, int y, uint32_t col);
#include "ask.h"
#include "menu.h"

bool evOpen[EVENTS] = {};             // сигнал на экране, пока не ответили или не нажали кнопку
unsigned long evAt[EVENTS] = {}, evBeep[EVENTS] = {};

void openSignal(int ev) {
  evOpen[ev] = true;
  evAt[ev] = evBeep[ev] = millis();
  fireSignal(ev);
}

void drawPowerOff() {
  if (!M5.BtnPWR.isPressed() || !M5.BtnPWR.pressedFor(700) || M5.BtnB.isPressed()) return;
  int left = 3 - (int)(millis() - pwrSince) / 1000;
  cv.fillRoundRect(40, 32, 160, 72, 12, C_CARD);
  cv.drawRoundRect(40, 32, 160, 72, 12, C_ACCENT);
  cv.setTextSize(1);
  cv.setTextDatum(middle_center);
  cv.setFont(&FONT_CYR);
  cv.setTextColor(C_TEXT);
  cv.drawString(L("Выключаю", "Power off"), 120, 50);
  cv.setFont(&fonts::FreeSansBold18pt7b);
  cv.setTextColor(C_ACCENT);
  cv.drawString(String(max(1, left)), 120, 80);
}

void render() {
  if (evOpen[EV_UAC]) { drawUac(); drawPowerOff(); cv.pushSprite(0, 0); frame++; return; }
  if (askOpen) { drawAsk(); drawPowerOff(); cv.pushSprite(0, 0); frame++; return; }
  if (menuPage) { renderMenu(); drawPowerOff(); cv.pushSprite(0, 0); frame++; return; }
  bool night = offlineSince && cfgClock && everOnline && millis() - offlineSince > 20000;
  if (sessionUsed < 0) { cv.fillScreen(C_BG); drawWaiting(); }
  else switch (night ? S_CLOCK : style) {
    case 1:  renderTerminal(); break;
    case 2:  renderBlock(); break;
    case 3:  renderCell(); break;
    case 4:  renderClassic(); break;
    case 5:  renderForecast(); break;
    case 6:  renderGraph(); break;
    case 7:  renderPip(); break;
    case 8:  renderClock(); break;
    case 9:  renderPc(); break;
    case 10: renderTokens(); break;
    case S_GPT: renderGpt(); break;
    default: cv.fillScreen(C_BG); drawRing(64, 72); drawRight(130); break;
  }
  if (demo && sessionUsed >= 0) {
    cv.setFont(&fonts::Font0); cv.setTextSize(1); cv.setTextDatum(bottom_right);
    cv.setTextColor(C_BG, C_ACCENT); cv.drawString(" DEMO ", 240, 135); cv.setTextColor(C_TEXT);
  }
  drawOverlay();
  if (evOpen[EV_WAIT]) drawSignal(true);
  else if (evOpen[EV_DONE] && millis() - evAt[EV_DONE] < cfgParty * 1000UL) drawSignal(false);
  else if (evOpen[EV_BG]) drawBackground();
  else drawToast();
  drawPowerOff();
  cv.pushSprite(0, 0);
  frame++;
}

void centerText(const String& s, int y, uint32_t col) {
  cv.setFont(&FONT_CYR);
  cv.setTextSize(1);
  cv.setTextDatum(middle_center);
  cv.setTextColor(col);
  cv.drawString(s, 120, y);
}

// Первые секунды после включения — это подключение, а не ошибка. О проблеме говорим, только если она затянулась
bool startingUp() { return !everOnline && millis() < 25000; }

void drawWaiting() {
  drawBattery(236, 5);
  bool wifi = WiFi.status() == WL_CONNECTED, trouble = !pcOnline() && !startingUp();
  drawPip(120, 54, 0.66f, trouble ? PIP_LOST : PIP_CALM, 0.7f);
  String s, sub;
  if (pcOnline()) s = err.length() ? L("Лимитов пока нет", "No limits yet") : L("Почти готово...", "Almost ready...");
  else if (!trouble) s = wifi ? L("Ищу компьютер...", "Finding the PC...") : L("Подключаюсь...", "Connecting...");
  else if (!wifi) { s = L("Нет Wi-Fi", "No Wi-Fi"); sub = L("сменить сеть: держите M5", "change network: hold M5"); }
  else { s = L("Компьютер не найден", "PC not found"); sub = L("запустите на нём LimitStick", "start LimitStick on it"); }
  centerText(s, 103, C_TEXT);
  cv.setFont(&FONT_SM);
  cv.setTextColor(C_DIM);
  if (sub.length()) cv.drawString(sub, 120, 123);
}

void splash() {                              // включение
  for (int i = 0; i < 40; i++, frame++) {
    cv.fillScreen(C_BG);
    float t = min(1.f, i / 14.f);
    drawPip(120, 150 - 96 * t * (2 - t), 0.8f, i > 18 ? PIP_PARTY : PIP_CALM, t);
    if (i > 10) centerText("LimitStick", 116, C_ACCENT);
    cv.pushSprite(0, 0);
    delay(25);
  }
}

void farewell(const char* why) {
  M5.Display.setBrightness(cfgBri);
  for (int i = 0; i < 34; i++, frame++) {
    cv.fillScreen(C_BG);
    drawPip(120, 54, 0.75f, PIP_SLEEP, shownLeft / 100);
    drawZzz(160, 28);
    centerText(why, 116, C_TEXT);
    cv.pushSprite(0, 0);
    if (i > 24) M5.Display.setBrightness(cfgBri * (34 - i) / 10);
    delay(33);
  }
  tone(1800, 60); delay(80); tone(1200, 90); delay(120);
  M5.Display.setBrightness(0);
  unsigned long t = millis();                // выключаемся, когда кнопку отпустили, иначе стик включится снова
  while (M5.BtnPWR.isPressed() && millis() - t < 4000) { M5.update(); delay(10); }
}

// полное выключение (кнопка питания)
void shutdown(const char* why) {
  farewell(why);
  M5.Power.powerOff();
}

#include "usb.h"
#include "portal.h"

// ---------- ответ компьютера ----------
void storeConfig() {
  prefs.putInt("bri", cfgBri);
  prefs.putInt("dim", cfgDim);
  prefs.putInt("vol", cfgVol);
  prefs.putBool("clock", cfgClock);
  prefs.putBool("ru", cfgRu);
  prefs.putInt("scr", cfgScreens);
  prefs.putInt("pcm", cfgPc);
  prefs.putInt("pip", cfgPip);
  prefs.putInt("party", cfgParty);
}

void applyConfig(JsonObject c) {
  if (c.isNull() || pendingSet.length()) return;   // сначала приложение должно узнать о наших изменениях
  cfgQuiet = c["quiet"] | false;
  cfgMotion = c["motion"] | true;
  cfgWf = c["wf"] | true;
  cfgHere = c["here"] | true;
  cfgAwake = c["awake"] | true;
  cfgQuick = c["quick"] | true;
  cfgW1 = c["w1"] | 20;
  cfgW2 = c["w2"] | 10;
  cfgK1 = c["k1"] | 20;
  cfgK2 = c["k2"] | 10;
  for (int e = 0; e < EVENTS; e++) {
    JsonArray a = c[EV_KEY[e]];
    if (a.size() == 5) sig[e] = {constrain(a[0].as<int>(), 0, SOUNDS - 1), a[1], a[2], a[3], a[4]};
  }
  int bri = c["bri"] | cfgBri, dim = c["dim"] | cfgDim, vol = c["vol"] | cfgVol, scr = c["scr"] | cfgScreens, pcm = c["pcm"] | cfgPc, pip = c["pip"] | cfgPip, party = c["party"] | cfgParty, show = c["show"] | 0, ps = c["pips"] | 2, gs = c["graphs"] | 2, ws = c["works"] | 2;
  bool clk = c["clock"] | cfgClock, ru = c["ru"] | cfgRu;
  if (bri == cfgBri && dim == cfgDim && vol == cfgVol && scr == cfgScreens && pcm == cfgPc && clk == cfgClock && ru == cfgRu && pip == cfgPip && party == cfgParty && show == cfgShow && ps == cfgPipSvc && gs == cfgGraphSvc && ws == cfgWorkSvc) return;
  if (bri != cfgBri) { wakeScreen(); M5.Display.setBrightness(bri); }
  cfgBri = bri; cfgDim = dim; cfgVol = vol; cfgScreens = scr; cfgPc = pcm; cfgClock = clk; cfgRu = ru; cfgPip = constrain(pip, 0, 3); cfgParty = party; cfgShow = constrain(show, 0, 2); cfgPipSvc = constrain(ps, 0, 2); cfgGraphSvc = constrain(gs, 0, 2); cfgWorkSvc = constrain(ws, 0, 2);
  storeConfig();
  menuDirty = true;
}

void applyClaude(JsonObject c) {
  if (c.isNull()) return;
  String st = c["st"] | "idle";
  int prev = clSt;
  clSt = st == "work" ? CL_WORK : st == "wait" ? CL_WAIT : st == "done" ? CL_DONE : st == "bg" ? CL_BG : CL_IDLE;
  clBg = c["bg"] | 0;
  clSec = c["sec"] | 0L;
  clAt = millis();
  clProject = c["project"] | "";
  clGpt = String(c["svc"] | "") == "chatgpt";
  clRepeat = c["repeat"] | false;
  long w = c["wait_id"] | 0L, d = c["done_id"] | 0L;
  if (clSt != CL_WAIT) evOpen[EV_WAIT] = false;
  else if (w != lastWait) openSignal(EV_WAIT);
  JsonObject fin = c["done"];
  if (clSt == CL_DONE && prev != CL_DONE && lastDone >= 0 && (fin["ago"] | 0) < cfgParty) doneAt = max(1UL, millis());
  if (fin.isNull()) evOpen[EV_DONE] = false;
  else if (lastDone >= 0 && d != lastDone) {
    doneProject = fin["project"] | "";
    doneGpt = String(fin["svc"] | "") == "chatgpt";
    doneSec = fin["sec"] | 0L;
    openSignal(EV_DONE);
  }
  long g = c["bg_id"] | 0L;
  if (!clBg) evOpen[EV_BG] = false;
  else if (lastBg >= 0 && g != lastBg) openSignal(EV_BG);
  lastBg = g;
  lastWait = w;
  lastDone = d;
}

void applyUac(JsonObject u) {                  // окно Windows «Разрешить приложению вносить изменения?»
  bool on = u["on"] | false;
  long id = u["id"] | 0L;
  if (!on) evOpen[EV_UAC] = false;
  else if (id != lastUac) openSignal(EV_UAC);
  lastUac = id;
}

void applyPc(JsonArray a) {
  if (a.size() != 8) return;
  for (int i = 0; i < 8; i++) pcV[i] = a[i];
  pcReady = pcV[4] >= 0;
  if (!pcReady) return;
  for (int i = 0; i < 5; i++) pcHist[i][pcHead] = pcPct(i);
  pcHead = (pcHead + 1) % PC_HIST;
}

const char* errText(const String& ec) {
  return ec == "cookie" ? "update session key" : ec == "cloudflare" ? "claude.ai blocked" : ec == "net" ? "PC: no internet"
       : ec == "init" ? "loading..." : ec == "no_source" ? "finish setup on PC" : ec == "no_codex" ? "install Codex on PC"
       : ec == "codex_login" ? "sign in on PC" : ec == "no_limits" ? "no limits on plan" : ec == "codex_fail" ? "Codex error"
       : gptMain ? "ChatGPT error" : "claude.ai error";
}

void stepStyle(int d);

void applyGpt(JsonObject g) {                  // второй сервис: приходит, только когда показываем оба
  gptOn = !g.isNull();
  if (!gptOn) {
    gLeft = gWeek = gPrev = gPrevWeek = -1;
    if (style == S_GPT && (cfgScreens & ~(1 << S_GPT))) stepStyle(1);
    return;
  }
  gErr = g["ok"] | false ? "" : errText(g["error"] | "");
  if (g["left"].isNull()) { gLeft = -1; return; }
  gLeft = g["left"]; gWeek = g["week_left"] | -1;
  gReset = g["reset"] | 0L; gWeekReset = g["week_reset"] | 0L; gWin = max(3600L, g["win"] | 18000L);
  gEta = g["eta"] | 0L; gRate = g["rate"] | -1.f; gProj = g["proj"] | -1;
  gSparkN = 0;
  for (JsonVariant v : g["spark"].as<JsonArray>()) if (gSparkN < 60) gSpark[gSparkN++] = v.as<int>();
  if (gErr.length()) return;
  auto low = [](int was, int now, int a, int b) { return was >= 0 && ((was > b && now <= b) || (was > a && now <= a)); };
  if (gPrev >= 0 && gLeft - gPrev >= 30) { overlay(L("ChatGPT: лимит снова есть", "ChatGPT limit is back"), String(gLeft) + L("% доступно", "% available"), C_GREEN, 8000); openSignal(EV_LIMIT); }
  else if (low(gPrev, gLeft, cfgW1, cfgW2)) { overlay(String("ChatGPT: ") + gLeft + "%", L("сброс через ", "resets in ") + hm(max(0L, gReset - nowSec())), gLeft <= cfgW2 ? C_RED : C_AMBER, 8000); openSignal(EV_LIMIT); }
  else if (gWin <= 86400 && low(gPrevWeek, gWeek, cfgK1, cfgK2)) { overlay(L("ChatGPT, неделя: ", "ChatGPT week: ") + String(gWeek) + "%", L("сброс через ", "resets in ") + weekStr(max(0L, gWeekReset - nowSec())), gWeek <= cfgK2 ? C_RED : C_AMBER, 8000); openSignal(EV_LIMIT); }
  gPrev = gLeft; gPrevWeek = gWeek;
}

void applyUsage(JsonDocument& doc) {
  serverNow = doc["now"];
  tzOff = doc["tz"];
  demo = doc["demo"] | false;
  fetchedAtMs = millis();
  applyConfig(doc["cfg"]);
  applyClaude(doc["claude"]);
  applyPc(doc["pc"]);
  JsonArray tok = doc["tok"];
  if (tok.size() == 4) { for (int i = 0; i < 3; i++) tokV[i] = tok[i].as<double>(); tokSince = tok[3]; }
  applyUac(doc["uac"]);
  bool beeped = evOpen[EV_WAIT] && millis() - evAt[EV_WAIT] < 200;
  if (applyAsk(doc["ask"]) && !beeped) openSignal(EV_WAIT);   // следующий вопрос, пока ждали ответа на прошлый

  long ping = doc["ping"] | 0L, msg = doc["msg_id"] | 0L;
  if (lastPing >= 0 && ping != lastPing && ping > 0) {
    overlay(L("Я здесь!", "I'm here!"), "", C_ACCENT, 6000);
    if (cfgVol == 0) M5.Speaker.setVolume(120);           // «найти стик» слышно даже без звука
    for (int i = 0; i < 6; i++) { M5.Speaker.tone(i % 2 ? 3600 : 2600, 120); delay(150); }
    M5.Speaker.setVolume(cfgVol);
  }
  if (lastMsg >= 0 && msg != lastMsg && msg > 0) {
    overlay(L("Сообщение", "Message"), doc["msg"] | "", C_ACCENT, 20000);
    tone(2800, 60); delay(90); tone(3400, 60);
  }
  long test = doc["test_id"] | 0L;
  if (lastTest >= 0 && test != lastTest && test > 0)
    for (int e = 0; e < EVENTS; e++) if (doc["test"] == EV_KEY[e]) fireSignal(e, true);
  lastTest = test;
  lastPing = ping;
  lastMsg = msg;

  bool gm = doc["svc"] == "chatgpt";
  if (gm != gptMain) {                                    // сменили сервис: прежние числа не его
    gptMain = gm;
    sessionUsed = weekUsed = prevLeft = prevWeek = -1;
    warnedReset = 0;
  }
  applyGpt(doc["gpt"]);

  if (!doc["ok"]) {                                       // приложение работает, но лимитов нет
    err = errText(doc["error_code"] | "");
    return;
  }
  err = "";
  sessionUsed  = doc["session_used"];
  weekUsed     = doc["week_used"];
  sessionReset = doc["session_reset"];
  weekReset    = doc["week_reset"];
  win = max(3600L, doc["win"] | 18000L);
  rate  = doc["rate"] | -1.f;
  proj  = doc["proj"] | -1;
  etaAt = doc["eta"] | 0L;
  sparkN = 0;
  for (JsonVariant v : doc["spark"].as<JsonArray>()) if (sparkN < 60) sparkV[sparkN++] = v.as<int>();

  int left = 100 - sessionUsed;
  if (prevLeft >= 0) {
    if (left - prevLeft >= 30) { overlay(L("Лимит вернулся!", "Limit is back!"), String(left) + L("% доступно", "% available"), C_GREEN, 8000); openSignal(EV_LIMIT); }
    else if (prevLeft > cfgW2 && left <= cfgW2) { overlay(L("Осталось ", "Left: ") + String(left) + "%", L("сброс в ", "reset at ") + whenStr(sessionReset), C_RED, 8000); openSignal(EV_LIMIT); }
    else if (prevLeft > cfgW1 && left <= cfgW1) { overlay(L("Осталось ", "Left: ") + String(left) + "%", L("сброс в ", "reset at ") + whenStr(sessionReset), C_AMBER, 6000); openSignal(EV_LIMIT); }
    else if (cfgWf && etaAt && sessionUsed >= 40 && sessionReset - etaAt >= 900 && abs(warnedReset - sessionReset) > 120) {
      warnedReset = sessionReset;
      overlay(L("Помедленнее", "Slow down"), L("лимит кончится в ", "runs out at ") + whenStr(etaAt), C_AMBER, 8000);
      openSignal(EV_LIMIT);
    }
  }
  prevLeft = left;

  int wl = 100 - weekUsed;
  if (win <= 86400 && prevWeek >= 0 && ((prevWeek > cfgK2 && wl <= cfgK2) || (prevWeek > cfgK1 && wl <= cfgK1))) {
    overlay(L("Неделя: осталось ", "Week left: ") + String(wl) + "%", L("сброс через ", "resets in ") + weekStr(weekLeftSec()), wl <= cfgK2 ? C_RED : C_AMBER, 8000);
    openSignal(EV_LIMIT);
  }
  prevWeek = wl;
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
    if (!offlineSince) offlineSince = max(1UL, millis());
    // короткий сбой связи виден по значкам, текст об ошибке — только если она не вернулась
    if (!startingUp() && millis() - offlineSince > 8000) err = code == -2 ? "no wifi" : "pc offline";
  }
}

// по USB: S — снимок экрана, R — обновить, 0..9 — выбрать экран, W — настройка Wi-Fi,
// M — меню, U и D — вверх и вниз, E — выбрать, B — назад
void screenshot() {
  Serial.printf("\nSHOT %d %d\n", cv.width(), cv.height());
  Serial.write((const uint8_t*)cv.getBuffer(), cv.width() * cv.height() * 2);
  Serial.flush();
}

void setStyle(int s) {
  style = s % STYLES;
  prefs.putInt("style", style);
  toastUntil = millis() + 1200;
  netNow = true;
}

void stepStyle(int d) {                       // листаем только включённые экраны
  int s = style;
  do s = (s + d + STYLES) % STYLES; while ((!(cfgScreens >> s & 1) || (s == S_GPT && !gptOn)) && s != style);
  setStyle(s);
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
  swapSides = prefs.getBool("swap", false);
  loadPair();
  cfgRu = prefs.getBool("ru", true);
  cfgScreens = prefs.getInt("scr", cfgScreens);
  cfgPc = prefs.getInt("pcm", cfgPc);
  cfgPip = constrain((int)prefs.getInt("pip", cfgPip), 0, 3);
  cfgParty = prefs.getInt("party", cfgParty);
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
  M5.BtnA.setHoldThresh(600);
  M5.BtnB.setHoldThresh(600);
  M5.BtnPWR.setHoldThresh(600);
  readBattery();
  splash();
  lastInput = millis();

  netMux = xSemaphoreCreateMutex();
  WiFi.mode(WIFI_STA);
  if (!wifiSaved()) setupPortal();              // первый запуск; выходит только перезагрузкой
  WiFi.begin();                                 // сеть и пароль стик помнит сам
  xTaskCreatePinnedToCore(netTask, "net", 8192, nullptr, 1, nullptr, 0);
}

void handleButtons() {
  auto& a = M5.BtnA; auto& b = M5.BtnB; auto& p = M5.BtnPWR;
  static bool swallow = false, chord = false;
  if (p.wasPressed()) pwrSince = millis();
  if (a.wasPressed() || b.wasPressed() || p.wasPressed()) {
    bool alarm = false, uac = evOpen[EV_UAC];
    for (bool& o : evOpen) { alarm |= o; o = false; }
    // запрос разрешения не закрываем: этими кнопками на него отвечают
    swallow = dimmed || uac || (!askOpen && (ovUntil || alarm));       // это нажатие только будит экран или закрывает сигнал
    if (alarm) playing = nullptr;
    ovUntil = 0;
    wakeScreen();
  }
  if (b.isPressed() && p.isPressed()) {         // обе боковые вместе
    if (!chord && askOpen) { askOpen = false; tone(2000, 18); }
    else if (!chord && menuPage) { menuBack(); tone(2000, 18); }
    chord = true;
  }
  if (p.isPressed() && !chord && millis() - pwrSince > 3000) shutdown(L("Пока!", "Bye!"));
  if (!swallow && !chord) {
    // при таком положении экрана нижней оказывается то одна, то другая боковая кнопка
    bool bLower = flipped != swapSides;
    bool down = bLower ? b.wasClicked() : p.wasClicked(), up = bLower ? p.wasClicked() : b.wasClicked();
    if (askOpen) {
      if (!answerState) {
        if (down) askMove(1);
        if (up) askMove(-1);
        if (a.wasClicked()) askSelect();
      }
    } else if (menuPage) {
      if (down) menuMove(1);
      if (up) menuMove(-1);
      if (a.wasClicked()) menuSelect();
    } else {
      if (down) { stepStyle(1); tone(3200, 18); }
      if (up) { stepStyle(-1); tone(3200, 18); }
      if (a.wasClicked()) { netNow = true; tone(2800, 18); }
      if (a.wasHold()) { openMenu(MENU_MAIN); tone(2400, 30); }
    }
  }
  if (!b.isPressed() && !p.isPressed() && !b.wasReleased() && !p.wasReleased()) chord = false;
}

void handleSerial() {
  char k = serialKey();
  if (handleUsb(k, false)) return;
  if (k == 'S') screenshot();
  else if (k >= '0' && k <= '9') setStyle(k - '0');
  else if (k == 'T') setStyle(10);
  else if (k == 'G') setStyle(S_GPT);
  else if (k == 'W') setupPortal();
  else if (k == 'R') netNow = true;
  else if (k == 'K') readPairKey();
  else if (k == 'M') openMenu(MENU_MAIN);
  else if (askOpen && (k == 'D' || k == 'U')) askMove(k == 'D' ? 1 : -1);   // листать можно, отвечать только кнопкой
  else if (menuPage && k == 'U') menuMove(-1);
  else if (menuPage && k == 'D') menuMove(1);
  else if (menuPage && k == 'E') menuSelect();
  else if (menuPage && k == 'B') menuBack();
}

void loop() {
  M5.update();
  handleNet();

  handleButtons();
  handleSerial();
  soundLoop();
  askLoop();
  for (int e = 0; e < EVENTS; e++) {            // повтор сигнала, пока человек не отозвался
    if (!evOpen[e]) continue;
    int rep = sig[e].repeat;
    unsigned long shown = e == EV_DONE ? cfgParty * 1000UL : 8000;
    if (!rep && e != EV_WAIT && e != EV_UAC && millis() - evAt[e] > shown) evOpen[e] = false;
    else if (rep && (e != EV_WAIT || clRepeat) && millis() - evBeep[e] > rep * 1000UL) { evBeep[e] = millis(); fireSignal(e); }
  }
  if (menuPage && millis() - lastInput > 60000) menuPage = MENU_OFF;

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
  bool stay = askOpen || (cfgAwake && !menuPage && !offlineSince && (style == S_PC || style == S_CLOCK));
  if (cfgDim && !dimmed && !stay && millis() - lastInput > cfgDim * 1000UL) {
    M5.Display.setBrightness(min(cfgBri, 20));
    dimmed = true;
  }

  // без компьютера выключаемся, если в панели не выбраны часы
  unsigned long grace = everOnline ? 20000 : 40000;
  if (offlineSince && !(cfgClock && everOnline) && millis() - offlineSince > grace)
    shutdown(WiFi.status() != WL_CONNECTED ? L("Нет Wi-Fi", "No Wi-Fi") : L("Компьютер выключен", "PC is off"));

  if (sessionUsed >= 0) {                       // плавная анимация чисел
    shownLeft += ((100 - sessionUsed) - shownLeft) * 0.12f;
    shownWeek += ((100 - weekUsed) - shownWeek) * 0.12f;
  }
  render();
  delay(25);
}
