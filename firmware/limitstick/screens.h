// Экраны FORECAST, GRAPH, PIP, CLOCK, PC, а также предупреждения и сообщения поверх экрана
#pragma once
#include <time.h>

static const lgfx::U8g2font FONT_CYR(u8g2_font_10x20_t_cyrillic);
static const lgfx::U8g2font FONT_SM(u8g2_font_6x13_t_cyrillic);
#include "pip.h"

String fitLine(String s, int width) {
  while (s.length() && cv.textWidth(s) > width) {
    int n = s.length() - 1;
    while (n > 0 && (s[n] & 0xC0) == 0x80) n--;
    s.remove(n);
  }
  return s;
}

tm localTm(long epoch) { time_t t = (time_t)epoch + tzOff; tm r; gmtime_r(&t, &r); return r; }
String clockStr(long epoch) { tm r = localTm(epoch); char b[8]; snprintf(b, sizeof(b), "%02d:%02d", r.tm_hour, r.tm_min); return b; }

String dayStr(long epoch) {
  tm r = localTm(epoch);
  char b[8];
  snprintf(b, sizeof(b), "%02d.%02d", r.tm_mday, r.tm_mon + 1);
  return b;
}
// окно длиннее суток: одного времени мало, показываем день
String whenStr(long epoch) { return win <= 86400 ? clockStr(epoch) : dayStr(epoch); }

void header(const char* title) {
  cv.fillScreen(C_BG);
  cv.setFont(&fonts::Font0);
  cv.setTextSize(1);
  cv.setTextDatum(middle_left);
  cv.setTextColor(C_ACCENT);
  cv.drawString(title, 8, 10);
  drawBattery(234, 5);
}

void footer(const String& s, uint32_t col = C_DIM) {
  cv.setFont(&fonts::Font0);
  cv.setTextDatum(middle_left);
  cv.setTextColor(err.length() ? C_RED : col);
  cv.drawString(err.length() ? err : s, 8, 126);
}

// ---------- FORECAST: хватит ли до сброса ----------
void renderForecast() {
  header("FORECAST");
  long now = nowSec(), left = sessLeftSec();
  bool out = etaAt > 0 && etaAt > now && left > 0, empty = sessionUsed >= 100 && left > 0;
  uint32_t col = empty ? C_RED : out ? C_AMBER : C_GREEN;
  String big = !left ? "READY" : empty ? "EMPTY" : out ? whenStr(etaAt) : rate < 0 ? "LEARNING" : "ENOUGH";
  String sub = !left ? "full limit, start any time" : empty ? "back at " + whenStr(sessionReset)
             : out ? win > 86400 ? "limit runs out on this day" : "limit runs out at this time" : rate < 0 ? win > 86400 ? "need more data" : "need ~10 min of data"
             : String("about ") + (100 - proj) + "% left at reset";
  cv.setFont(&fonts::FreeSansBold18pt7b);
  cv.setTextDatum(middle_left);
  cv.setTextColor(col);
  cv.drawString(big, 7, 39);
  cv.setFont(&fonts::Font2);
  cv.setTextColor(C_TEXT);
  cv.drawString(sub, 8, 66);

  // шкала «сейчас -> сброс»: закрашено время, на которое хватит лимита
  const int X = 8, Y = 82, W = 224;
  cv.fillRoundRect(X, Y, W, 8, 4, C_TRACK);
  float ok = !left ? 1 : empty ? 0 : out ? (float)(etaAt - now) / left : 1;
  int w = (int)(W * constrain(ok, 0.f, 1.f));
  if (w > 8) cv.fillRoundRect(X, Y, w, 8, 4, col);
  if (out) cv.fillRect(X + w - 1, Y - 4, 2, 16, C_TEXT);
  cv.setFont(&fonts::Font0);
  cv.setTextColor(C_DIM);
  cv.setTextDatum(top_left);
  cv.drawString("now", X, Y + 14);
  cv.setTextDatum(top_right);
  if (left) cv.drawString("reset " + whenStr(sessionReset), X + W, Y + 14);

  float safe = left ? (100 - sessionUsed) * 3600.f / max(left, 60L) : 0;
  footer(rate < 0 || !left ? "week reset " + weekStr(weekLeftSec())
                          : "pace " + String(rate, 1) + "%/h   safe " + String(min(safe, 100.f), 1) + "%/h", C_TEXT);
}

// ---------- GRAPH: текущее окно и продолжение линии ----------
struct Curve { int used; long reset, len, eta; float rate; int proj; const int8_t* v; int n; };
Curve mainCurve() { return {sessionUsed, sessionReset, win, etaAt, rate, proj, sparkV, sparkN}; }
Curve gptCurve()  { return {100 - gLeft, gReset, gWin, gEta, gRate, gProj, gSpark, gSparkN}; }

void renderGraph() {
  const int X = 26, Y = 24, W = 206, H = 82;
  int mode = gptOn && gLeft >= 0 ? cfgGraphSvc : 0;      // 0 главный сервис, 1 ChatGPT, 2 оба
  header(mode == 2 ? "BOTH WINDOWS" : mode == 1 ? "CHATGPT WINDOW" : "THIS WINDOW");
  cv.setFont(&fonts::Font0);
  cv.setTextColor(C_DIM);
  cv.setTextDatum(middle_right);
  for (int v = 0; v <= 100; v += 50) {
    int y = Y + H - H * v / 100;
    cv.drawFastHLine(X, y, W, C_TRACK);
    cv.drawString(String(v), X - 4, y);
  }
  Curve c[2] = {mode == 1 ? gptCurve() : mainCurve(), gptCurve()};
  int n = mode == 2 ? 2 : 1;
  long now = nowSec(), t0 = 0, t1 = 0;
  for (int pass = 0; pass < 2 && !t1; pass++)            // общая ось времени; недельное окно берём, только если других нет
    for (int k = 0; k < n; k++) {
      if (c[k].reset <= now || (!pass && n == 2 && c[k].len > 86400)) continue;
      t0 = t1 ? min(t0, c[k].reset - c[k].len) : c[k].reset - c[k].len;
      t1 = max(t1, c[k].reset);
    }
  auto px = [&](double t) { return X + (int)(W * constrain((float)((t - t0) / max(1L, t1 - t0)), 0.f, 1.f)); };
  auto py = [&](float left) { return Y + H - (int)(H * constrain(left, 0.f, 100.f) / 100.f); };
  for (int k = 0; k < n; k++) {
    const Curve& s = c[k];
    if (s.reset <= now) continue;
    uint32_t col = n == 1 ? levelColor(100 - s.used) : k ? C_BLUE : C_ACCENT;
    long start = s.reset - s.len;
    auto at = [&](float slot) { return start + s.len * (double)slot / 60; };   // float теряет точность на секундах Unix
    int pi = -1;
    for (int i = 0; i < s.n; i++) {
      if (s.v[i] < 0 || start + s.len * i / 60 < t0) continue;
      if (pi >= 0) {
        int x0 = px(at(pi)), x1 = px(at(i)), y0 = py(100 - s.v[pi]), y1 = py(100 - s.v[i]);
        if (n == 1) for (int x = x0; x <= x1; x++) {
          int y = x1 > x0 ? y0 + (y1 - y0) * (x - x0) / (x1 - x0) : y1;
          cv.drawFastVLine(x, y, Y + H - y, mix(C_BG, col, 0.22f));
        }
        cv.drawWideLine(x0, y0, x1, y1, 1.2f, col);
      }
      pi = i;
    }
    int cx = px(now), cy = py(100 - s.used);
    if (s.rate >= 0) {
      bool out = s.eta > now;
      int ex = px(out ? s.eta : s.reset), ey = py(out ? 0 : 100 - s.proj);
      for (int d = 0; d < 40; d++) {              // бегущий пунктир
        if ((d + frame / 6) % 3) continue;
        float t = d / 40.f;
        cv.fillCircle(cx + (ex - cx) * t, cy + (ey - cy) * t, 1, n == 1 ? C_TEXT : col);
      }
    }
    cv.fillCircle(cx, cy, 4, C_BG);
    cv.fillCircle(cx, cy, 3, col);
  }
  if (t1) {
    auto when = [&](long t) { return t1 - t0 > 86400 ? dayStr(t) : clockStr(t); };
    cv.setTextColor(C_DIM);
    cv.setTextDatum(middle_left);
    cv.drawString(when(t0), X, Y + H + 7);
    cv.setTextDatum(middle_right);
    cv.drawString(when(t1), X + W, Y + H + 7);
  }
  if (n == 2 && !err.length()) {                         // подписи в цвет линий
    auto rest = [&](long r) { return r > now ? hm(r - now) : String("--:--"); };
    cv.setTextDatum(middle_left);
    cv.setTextColor(C_ACCENT);
    cv.drawString("CLAUDE " + String(100 - sessionUsed) + "% " + rest(sessionReset), 8, 126);
    cv.setTextColor(C_BLUE);
    cv.drawString("CHATGPT " + String(gLeft) + "% " + rest(gReset), 122, 126);
    return;
  }
  long left = max(0L, c[0].reset - now);
  footer(String(100 - c[0].used) + "% left, reset in " + (left ? hm(left) : String("--:--")), C_TEXT);
}

// ---------- PIP ----------
bool partying() { return clSt == CL_DONE && doneAt && millis() - doneAt < cfgParty * 1000UL; }

void renderPip() {
  cv.fillScreen(C_BG);
  drawBattery(234, 5);
  int mode = gptOn ? cfgPipSvc : 0;              // чей лимит показывает Пип: 0 главный сервис, 1 ChatGPT, 2 оба
  bool gpt = mode == 1, gKnown = gLeft >= 0;
  // щёки: при двух лимитах берём тот, которого осталось меньше
  float left = gpt ? (gKnown ? gLeft : 50) : mode == 2 && gKnown ? min(shownLeft, (float)gLeft) : shownLeft, ch = left / 100;
  long until = gpt || (mode == 2 && gKnown && gLeft < 100 - sessionUsed) ? gReset : sessionReset;
  long rest = gpt ? max(0L, gReset - nowSec()) : sessLeftSec();
  bool lost = offlineSince && err.length() > 0, empty = gpt || mode == 2 ? left < 0.5f : sessionUsed >= 100, party = partying();
  long sec = clSec + (millis() - clAt) / 1000;
  char t[12];
  snprintf(t, sizeof(t), "%ld:%02ld", sec / 60, sec % 60);
  String line;
  if (lost || party || clSt == CL_WAIT) {
    float hop = party ? 7 * fabsf(sinf(frame * 0.2f)) : 0;
    cv.fillEllipse(62, 125, 40, 4, C_TRACK);
    drawPip(62, 78 - hop, 0.88f, lost ? PIP_LOST : party ? PIP_PARTY : PIP_ALERT, ch);
    line = lost ? L("Где компьютер?", "Where's my PC?") : party ? L("Готово!", "Done!") : L("Жду ответа", "Need an answer");
  } else if (clSt == CL_WORK) {
    drawScene(PS_WORK, ch);
    line = (clGpt ? String("ChatGPT ") : String(L("Работаем ", "Working "))) + String(t);
  } else if (clSt == CL_BG) {
    drawScene(PS_BACK, ch);
    line = L("В фоне ", "Background ") + String(t);
  } else {                                       // после «готово» и без дела Пип спит; без лимита — с пустыми щеками
    drawScene(PS_REST, empty ? 0 : ch, empty);
    line = empty ? L("Сплю до ", "Asleep till ") + (until > nowSec() + 86400 ? dayStr(until) : clockStr(until)) : left <= 20 && (frame / 240) % 2 ? L("Щёки худеют", "Getting thin") : L("Отдыхаю", "Resting");
  }
  cv.setTextSize(1);
  cv.fillRoundRect(130, 22, 106, 24, 8, C_TRACK);
  cv.fillTriangle(131, 32, 131, 40, 123, 41, C_TRACK);
  cv.setFont(&FONT_SM);
  cv.setTextDatum(middle_center);
  cv.setTextColor(C_TEXT);
  cv.drawString(line, 183, 34);
  if (mode == 2) {                               // оба: две строки вместо одной крупной цифры
    for (int i = 0; i < 2; i++) {
      int y = 54 + i * 34, v = i ? gLeft : (int)roundf(shownLeft);
      long r = i ? gReset - nowSec() : sessLeftSec();
      const String& bad = i ? gErr : err;
      cv.setFont(&FONT_SM);
      cv.setTextDatum(middle_left);
      cv.setTextColor(C_TEXT);
      cv.drawString(i ? "ChatGPT" : "Claude", 134, y + 4);
      cv.setTextColor(!lost && bad.length() ? C_RED : C_DIM);
      cv.drawString(!lost && bad.length() ? fitLine(bad, 102) : r > 0 ? hm(r) : String("--:--"), 134, y + 18);
      cv.setFont(&fonts::FreeSansBold12pt7b);
      cv.setTextDatum(middle_right);
      cv.setTextColor(v < 0 ? C_DIM : levelColor(v));
      if (!bad.length() || v >= 0) cv.drawString(v < 0 ? String("--") : String(v) + "%", 236, y + 5);
    }
    cv.setFont(&FONT_SM);
    cv.setTextDatum(middle_left);
    cv.setTextColor(C_DIM);
    cv.drawString(L("нед. ", "wk ") + String((int)roundf(shownWeek)) + "% / " + (gWeek < 0 ? String("--") : String(gWeek) + "%"), 134, 125);
    return;
  }
  cv.setFont(&fonts::FreeSansBold24pt7b);
  cv.setTextDatum(middle_left);
  cv.setTextColor(gpt && !gKnown ? C_DIM : levelColor(left));
  String num = gpt && !gKnown ? String("--") : String((int)roundf(left));
  cv.drawString(num, 131, 73);
  int w = cv.textWidth(num);
  cv.setFont(&fonts::FreeSansBold12pt7b);
  cv.drawString("%", 135 + w, 66);
  cv.setFont(&FONT_SM);
  cv.setTextColor(C_TEXT);
  cv.drawString(L("сброс ", "reset ") + (rest ? hm(rest) : String("--:--")), 134, 105);
  // компьютер на связи, но лимиты не обновились: состояние Claude показываем, а причину пишем снизу
  const String& bad = gpt ? gErr : err;
  bool trouble = !lost && bad.length() > 0;
  if (gpt && !trouble) {                         // не Claude: подписываем вместо недели
    cv.setTextColor(C_DIM);
    cv.drawString("ChatGPT", 134, 121);
    return;
  }
  cv.setTextColor(trouble ? C_RED : C_DIM);
  cv.drawString(trouble ? fitLine(bad, 102) : L("неделя ", "week ") + String((int)roundf(shownWeek)) + "%", 134, 121);
}

// ---------- PC: нагрузка компьютера ----------
String grouped(double v) {                 // 12 345 678
  char b[24];
  snprintf(b, sizeof(b), "%llu", (unsigned long long)v);
  String s = b;
  for (int i = (int)s.length() - 3; i > 0; i -= 3) s = s.substring(0, i) + " " + s.substring(i);
  return s;
}

void renderTokens() {
  cv.fillScreen(C_BG);
  cv.setTextSize(1);
  cv.setFont(&FONT_SM);
  cv.setTextDatum(middle_left);
  cv.setTextColor(C_ACCENT);
  cv.drawString(L("Токены Claude Code", "Claude Code tokens"), 8, 10);
  drawBattery(234, 5);
  if (tokV[0] < 0) {
    cv.setFont(&FONT_SM);                  // drawBattery оставляет шрифт без кириллицы
    cv.setTextDatum(middle_center);
    cv.setTextColor(C_DIM);
    cv.drawString(err.length() ? err : String(L("Считаю...", "Counting...")), 120, 74);
    return;
  }
  static const char* RU[] = {"Сегодня", "7 дней", "Всё время"};
  static const char* EN[] = {"Today", "7 days", "All time"};
  for (int i = 0; i < 3; i++) {
    int y = 21 + i * 38;
    cv.fillRoundRect(2, y, 236, 35, 6, C_CARD);
    cv.setFont(&FONT_SM);
    cv.setTextDatum(middle_left);
    cv.setTextColor(C_DIM);
    cv.drawString(cfgRu ? RU[i] : EN[i], 9, i == 2 && tokSince ? y + 11 : y + 18);
    if (i == 2 && tokSince) {              // Claude Code удаляет старые журналы: показываем, с какого дня идёт счёт
      tm r = localTm(tokSince);
      char b[20];
      snprintf(b, sizeof(b), cfgRu ? "с %02d.%02d.%02d" : "from %02d.%02d.%02d", r.tm_mday, r.tm_mon + 1, r.tm_year % 100);
      cv.drawString(b, 9, y + 24);
    }
    String n = grouped(tokV[i]);
    cv.setTextDatum(middle_right);
    cv.setTextColor(i ? C_TEXT : C_ACCENT);
    cv.setFont(&fonts::FreeSansBold12pt7b);
    if (cv.textWidth(n) > 150) cv.setFont(&fonts::FreeSansBold9pt7b);
    cv.drawString(n, 231, y + 17);
  }
}

// ---------- CHATGPT: второй сервис рядом с Claude ----------
void renderGpt() {
  cv.fillScreen(C_BG);
  cv.setTextSize(1);
  cv.setFont(&FONT_SM);
  cv.setTextDatum(middle_left);
  cv.setTextColor(C_ACCENT);
  cv.drawString(L("Лимиты ChatGPT", "ChatGPT limits"), 8, 10);
  drawBattery(234, 5);
  if (!gptOn || gLeft < 0) {
    cv.setFont(&FONT_SM);
    cv.setTextDatum(middle_center);
    cv.setTextColor(gptOn && gErr.length() ? C_RED : C_DIM);
    cv.drawString(!gptOn ? String(L("Выберите «Оба» в меню", "Choose Both in the menu")) : gErr.length() ? gErr : String(L("Загружаю...", "Loading...")), 120, 74);
    return;
  }
  bool one = gWin > 86400;                 // на плане только недельный лимит
  for (int i = 0; i < (one ? 1 : 2); i++) {
    int y = 22 + i * 50, left = i ? gWeek : gLeft;
    long len = i ? 604800 : gWin, rest = max(0L, (i ? gWeekReset : gReset) - nowSec());
    uint32_t col = levelColor(left);
    cv.fillRoundRect(2, y, 236, 46, 6, C_CARD);
    cv.setFont(&FONT_SM);
    cv.setTextDatum(middle_left);
    cv.setTextColor(C_TEXT);
    cv.drawString(len == 604800 ? String(L("Неделя", "Week")) : len >= 86400 ? String(len / 86400) + L(" дн.", " days") : String(len / 3600) + L(" часов", " hours"), 9, y + 11);
    cv.setTextColor(C_DIM);
    cv.drawString(rest ? L("сброс через ", "resets in ") + hm(rest) : String(L("лимит полный", "full limit")), 9, y + 26);
    cv.setFont(&fonts::FreeSansBold18pt7b);
    cv.setTextDatum(middle_right);
    cv.setTextColor(col);
    cv.drawString(String(left) + "%", 231, y + 19);
    cv.fillRoundRect(9, y + 37, 222, 5, 2, C_TRACK);
    int w = 222 * constrain(left, 0, 100) / 100;
    if (w > 4) cv.fillRoundRect(9, y + 37, w, 5, 2, col);
  }
  if (gErr.length()) {
    cv.setFont(&fonts::Font0);
    cv.setTextDatum(middle_left);
    cv.setTextColor(C_RED);
    cv.drawString(gErr, 8, 128);
  }
}

void renderPc() {
  cv.fillScreen(C_BG);
  cv.setTextSize(1);
  cv.setFont(&FONT_SM);
  cv.setTextDatum(middle_left);
  cv.setTextColor(C_ACCENT);
  cv.drawString(L("Компьютер", "Computer"), 8, 10);
  drawBattery(234, 5);
  // pcV: 0 загрузка, 1 температура, 2-3 видеопамять ГБ, 4 процессор, 5 память %, 6-7 память ГБ
  static const char* RU[] = {"Видео", "Темп.", "Видеопам.", "Проц.", "Память"};
  static const char* EN[] = {"GPU", "GPU temp", "VRAM", "CPU", "RAM"};
  int show[5], n = 0;
  for (int i = 0; i < 5; i++) {
    bool have = i == 0 ? pcV[0] >= 0 : i == 1 ? pcV[1] >= 0 : i == 2 ? pcV[3] > 0 : true;
    if ((cfgPc >> i & 1) && have) show[n++] = i;                 // чего на этом компьютере нет, то не показываем
  }
  if (!pcReady || !n) {
    cv.setTextDatum(middle_center);
    cv.setTextColor(C_DIM);
    cv.drawString(err.length() ? err : String(pcReady ? L("Датчиков нет", "No sensors") : L("Измеряю...", "Measuring...")), 120, 74);
    return;
  }
  int rows = n > 2 ? 2 : 1, top = 21, gap = 4, H = (135 - top - gap * rows) / rows;
  for (int k = 0; k < n; k++) {
    int row = n > 2 && k >= (n + 1) / 2, cols = n <= 2 ? n : row ? n - (n + 1) / 2 : (n + 1) / 2;
    int col = row ? k - (n + 1) / 2 : k, W = (236 - gap * (cols - 1)) / cols;
    int x = 2 + col * (W + gap), y = top + row * (H + gap), i = show[k], pct = pcPct(i);
    uint32_t c = i == 1 ? (pct >= 83 ? C_RED : pct >= 72 ? C_AMBER : C_GREEN) : (pct >= 90 ? C_RED : pct >= 70 ? C_AMBER : C_GREEN);
    cv.fillRoundRect(x, y, W, H, 6, C_CARD);
    int bh = H / 2 - 4;                                          // график последних двух минут
    float step = (W - 4.f) / (PC_HIST - 1);
    for (int q = 0; q < W - 4; q++) {
      int a = min(PC_HIST - 1, (int)(q / step));
      int h = pcHist[i][(pcHead + a) % PC_HIST] * bh / 100;
      if (h > 0) { cv.drawFastVLine(x + 2 + q, y + H - 3 - h, h, mix(C_CARD, c, 0.35f)); cv.drawPixel(x + 2 + q, y + H - 3 - h, c); }
    }
    cv.setFont(&FONT_SM);
    cv.setTextDatum(middle_left);
    cv.setTextColor(C_DIM);
    cv.drawString((cfgRu ? RU : EN)[i], x + 7, y + 9);
    if (W > 100 && i == 2) {
      cv.setTextDatum(middle_right);
      cv.drawString(String(pcV[2], 1) + "/" + String((int)roundf(pcV[3])), x + W - 6, y + 9);
    }
    if (W > 100 && i == 4) {
      cv.setTextDatum(middle_right);
      cv.drawString(String(pcV[6], 1) + "/" + String((int)roundf(pcV[7])), x + W - 6, y + 9);
    }
    cv.setFont(H > 70 ? &fonts::FreeSansBold24pt7b : &fonts::FreeSansBold12pt7b);
    cv.setTextDatum(middle_left);
    cv.setTextColor(C_TEXT);
    String v = String(pct);
    int ny = y + (H > 70 ? 46 : 31);
    cv.drawString(v, x + 6, ny);
    int w = cv.textWidth(v);
    if (i == 1) cv.drawCircle(x + 12 + w, ny - 7, 2, C_DIM);     // знак градуса
    else { cv.setFont(&fonts::FreeSansBold9pt7b); cv.setTextColor(C_DIM); cv.drawString("%", x + 8 + w, ny + 1); }
  }
}

// ---------- CLOCK ----------
void renderClock() {
  header("CLOCK");
  tm r = localTm(nowSec());
  char b[8];
  snprintf(b, sizeof(b), "%02d:%02d", r.tm_hour, r.tm_min);
  cv.setFont(&fonts::Font7);
  cv.setTextDatum(middle_center);
  cv.setTextColor(C_TEXT);
  cv.setTextSize(1.25f);
  cv.drawString(b, 120, 55);
  cv.setTextSize(1);
  static const char* WD[] = {"SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"};
  static const char* MO[] = {"JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"};
  cv.setFont(&fonts::Font2);
  cv.setTextColor(C_ACCENT);
  cv.drawString(String(WD[r.tm_wday]) + "  " + r.tm_mday + " " + MO[r.tm_mon], 120, 99);
  if (offlineSince && cfgClock) { cv.setFont(&fonts::Font0); cv.setTextColor(C_DIM); cv.drawString("PC is off", 120, 124); return; }
  cv.fillRoundRect(8, 119, 180, 6, 3, C_TRACK);
  int w = (int)(180 * shownLeft / 100);
  if (w > 6) cv.fillRoundRect(8, 119, w, 6, 3, levelColor(shownLeft));
  cv.setTextDatum(middle_right);
  cv.setTextColor(C_TEXT);
  cv.drawString(String((int)roundf(shownLeft)) + "%", 234, 121);
}

// ---------- поверх экрана: предупреждение или сообщение с компьютера ----------
String ovTitle, ovText;
uint32_t ovColor = C_ACCENT;
unsigned long ovUntil = 0;

void overlay(const String& title, const String& text, uint32_t col, unsigned long ms) {
  ovTitle = title; ovText = text; ovColor = col; ovUntil = millis() + ms;
  wakeScreen();
}

void drawOverlay() {
  if (!ovUntil || millis() > ovUntil) { ovUntil = 0; return; }
  cv.fillScreen(C_BG);
  cv.fillRect(0, 0, 240, 5, mix(C_BG, ovColor, 0.6f + 0.4f * sinf(frame * 0.25f)));
  cv.setTextSize(1);
  cv.setTextDatum(middle_center);
  cv.setFont(&FONT_CYR);
  cv.setTextColor(ovColor);
  cv.drawString(ovTitle, 120, 28);
  cv.setTextColor(C_TEXT);
  String lines[4];
  int n = 0;
  String rest = ovText + " ";
  while (rest.length() && n < 4) {
    int sp = rest.indexOf(' ');
    String word = rest.substring(0, sp);
    rest = rest.substring(sp + 1);
    while (word.length() && cv.textWidth(word) > 226) {   // слишком длинное слово режем по целым буквам
      int cut = word.length();
      while (cut > 1 && ((word[cut] & 0xC0) == 0x80 || cv.textWidth(word.substring(0, cut)) > 226)) cut--;
      if (lines[n].length() && n < 3) n++;
      lines[n] = word.substring(0, cut);
      word = word.substring(cut);
      if (n < 3) n++; else { word = ""; rest = ""; }
    }
    String joined = lines[n].length() ? lines[n] + " " + word : word;
    if (cv.textWidth(joined) > 226) { if (++n < 4) lines[n] = word; } else lines[n] = joined;
  }
  n = min(n, 3) + 1;
  for (int i = 0; i < n; i++) cv.drawString(lines[i], 120, 84 - (n - 1) * 11 + i * 22);
}

// ---------- сигналы Claude на весь экран ----------

void drawBackground() {
  cv.fillScreen(C_BG);
  drawBattery(236, 4, C_TEXT, C_DIM, false);
  drawScene(PS_BACK, shownLeft / 100);
  cv.setTextSize(1);
  cv.setFont(&FONT_CYR);
  cv.setTextDatum(middle_left);
  cv.setTextColor(C_ACCENT);
  cv.drawString(L("Работаю", "Working"), 134, 38);
  cv.drawString(L("в фоне", "in the"), 134, 60);
  if (!cfgRu) cv.drawString("background", 134, 82);
  cv.setFont(&FONT_SM);
  cv.setTextColor(C_DIM);
  cv.drawString(L("ответ уже готов", "the reply is ready"), 134, cfgRu ? 84 : 102);
  cv.drawString(L("задач: ", "tasks: ") + String(clBg), 134, cfgRu ? 100 : 117);
}

void drawUac() {
  const uint32_t BLUE = 0x1F5FA8, LIGHT = 0xBFD9F5;
  cv.fillScreen(frame % 30 < 4 ? (uint32_t)0x3A7CC8 : BLUE);
  drawBattery(236, 4, P_WHITE, 0x7FA9D6, false);
  drawPip(62, 76, 0.86f, PIP_ALERT, shownLeft / 100);
  cv.setTextSize(1);
  cv.setFont(&FONT_CYR);
  cv.setTextDatum(middle_left);
  cv.setTextColor(P_WHITE);
  cv.drawString(L("Компьютер", "Windows"), 132, 34);
  cv.drawString(L("требует", "asks for"), 132, 56);
  cv.drawString(L("разрешения", "permission"), 132, 78);
  cv.setFont(&FONT_SM);
  cv.setTextColor(LIGHT);
  cv.drawString(L("подойдите к ПК:", "go to the PC:"), 133, 102);
  cv.drawString(L("окно Windows", "Windows prompt"), 133, 117);
}

void drawSignal(bool wait) {
  uint32_t bg = wait ? 0xEF9F27 : 0x1F3B2A, ink = wait ? P_INK : C_TEXT;
  if (wait && frame % 30 < 4) bg = 0xFFC45C;
  cv.fillScreen(bg);
  cv.setTextSize(1);
  drawBattery(236, 4, ink, wait ? (uint32_t)0x8A5A14 : C_DIM, false);
  drawPip(62, 76 - (wait ? 0 : 6 * fabsf(sinf(frame * 0.2f))), 0.86f, wait ? PIP_ALERT : PIP_PARTY, shownLeft / 100);
  cv.setFont(&FONT_CYR);
  cv.setTextDatum(middle_left);
  cv.setTextColor(ink);
  cv.drawString(!wait && doneGpt ? "ChatGPT" : "Claude", 134, 34);
  cv.drawString(wait ? L("ждёт", "needs") : L("закончил", "is done"), 134, 55);
  if (wait) cv.drawString(L("ответа!", "you!"), 134, 76);
  cv.setFont(&FONT_SM);
  cv.setTextColor(wait ? (uint32_t)0x5A3808 : C_DIM);
  cv.drawString(fitLine(wait ? clProject : doneProject, 102), 135, 100);
  if (!wait && doneSec > 0) {
    char b[16];
    snprintf(b, sizeof(b), "%ld:%02ld", doneSec / 60, doneSec % 60);
    cv.drawString(L("за ", "in ") + String(b), 135, 80);
  }
}
