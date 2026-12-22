// Новые экраны: FORECAST, GRAPH, PET, CLOCK, а также предупреждения и сообщения поверх экрана
#pragma once
#include <time.h>

static const lgfx::U8g2font FONT_CYR(u8g2_font_10x20_t_cyrillic);

tm localTm(long epoch) { time_t t = (time_t)epoch + tzOff; tm r; gmtime_r(&t, &r); return r; }
String clockStr(long epoch) { tm r = localTm(epoch); char b[8]; snprintf(b, sizeof(b), "%02d:%02d", r.tm_hour, r.tm_min); return b; }

void header(const char* title) {
  cv.fillScreen(C_BG);
  cv.setFont(&fonts::Font0);
  cv.setTextSize(1);
  cv.setTextDatum(middle_left);
  cv.setTextColor(C_ACCENT);
  cv.drawString(title, 8, 10);
  drawStatusDot(16 + cv.textWidth(title), 10);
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
  String big = !left ? "READY" : empty ? "EMPTY" : out ? clockStr(etaAt) : rate < 0 ? "LEARNING" : "ENOUGH";
  String sub = !left ? "full limit, start any time" : empty ? "back at " + clockStr(sessionReset)
             : out ? "limit runs out at this time" : rate < 0 ? "need ~10 min of data"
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
  if (left) cv.drawString("reset " + clockStr(sessionReset), X + W, Y + 14);

  float safe = left ? (100 - sessionUsed) * 3600.f / max(left, 60L) : 0;
  footer(rate < 0 || !left ? "week reset " + weekStr(weekLeftSec())
                          : "pace " + String(rate, 1) + "%/h   safe " + String(min(safe, 100.f), 1) + "%/h", C_TEXT);
}

// ---------- GRAPH: текущее окно и продолжение линии ----------
void renderGraph() {
  header("THIS WINDOW");
  const int X = 26, Y = 24, W = 206, H = 82;
  cv.setFont(&fonts::Font0);
  cv.setTextColor(C_DIM);
  cv.setTextDatum(middle_right);
  for (int v = 0; v <= 100; v += 50) {
    int y = Y + H - H * v / 100;
    cv.drawFastHLine(X, y, W, C_TRACK);
    cv.drawString(String(v), X - 4, y);
  }
  auto px = [&](float i) { return X + (int)(W * i / 60.f); };
  auto py = [&](float left) { return Y + H - (int)(H * constrain(left, 0.f, 100.f) / 100.f); };
  uint32_t col = levelColor(100 - sessionUsed);
  int pi = -1;
  for (int i = 0; i < sparkN; i++) {
    if (sparkV[i] < 0) continue;
    if (pi >= 0) {
      int x0 = px(pi), x1 = px(i), y0 = py(100 - sparkV[pi]), y1 = py(100 - sparkV[i]);
      for (int x = x0; x <= x1; x++) {
        int y = x1 > x0 ? y0 + (y1 - y0) * (x - x0) / (x1 - x0) : y1;
        cv.drawFastVLine(x, y, Y + H - y, mix(C_BG, col, 0.22f));
      }
      cv.drawWideLine(x0, y0, x1, y1, 1.2f, col);
    }
    pi = i;
  }
  long left = sessLeftSec();
  if (left) {
    float cur = 60.f * (1 - left / 18000.f);
    int cx = px(cur), cy = py(100 - sessionUsed);
    if (rate >= 0) {
      float ei = etaAt > nowSec() ? 60.f * (1 - (sessionReset - etaAt) / 18000.f) : 60.f;
      float el = etaAt > nowSec() ? 0 : 100 - proj;
      int ex = px(ei), ey = py(el);
      for (int k = 0; k < 40; k++) {              // бегущий пунктир
        if ((k + frame / 6) % 3) continue;
        float t = k / 40.f;
        cv.fillCircle(cx + (ex - cx) * t, cy + (ey - cy) * t, 1, C_TEXT);
      }
    }
    cv.fillCircle(cx, cy, 4, C_BG);
    cv.fillCircle(cx, cy, 3, col);
    cv.setTextColor(C_DIM);
    cv.setTextDatum(middle_left);
    cv.drawString(clockStr(sessionReset - 18000), X, Y + H + 7);
    cv.setTextDatum(middle_right);
    cv.drawString(clockStr(sessionReset), X + W, Y + H + 7);
  }
  footer(String(100 - sessionUsed) + "% left, reset in " + (left ? hm(left) : String("--:--")), C_TEXT);
}

// ---------- PET: дух батарейки, настроение зависит от лимита ----------
void renderPet() {
  header("LUMI");
  float left = shownLeft, t = frame * 0.1f;
  bool sleep = sessionUsed >= 100, lost = err.length() > 0, panic = !sleep && left <= 10, tired = !sleep && left <= 30;
  uint32_t col = lost ? C_DIM : sleep ? 0x6E7FB8 : levelColor(left);
  int cx = 62 + (panic ? (int)(2 * sinf(frame * 1.7f)) : 0);
  float hop = sleep ? 0 : tired ? sinf(t * 0.6f) : fabsf(sinf(t)) * (left > 60 ? 9 : 4);
  int cy = 74 - (int)hop;
  int rx = 31, ry = (sleep ? 24 : 30) + (int)(1.5f * sinf(t * 0.7f));

  cv.fillEllipse(62, 113, 26 - (int)hop, 4, C_TRACK);                      // тень
  cv.fillEllipse(cx, cy, rx + 5, ry + 5, mix(C_BG, col, 0.15f + 0.05f * sinf(t)));
  cv.fillTriangle(cx - 7, cy - ry + 3, cx + 7, cy - ry + 3, cx + (int)(5 * sinf(t)), cy - ry - 11, col);  // огонёк
  cv.fillEllipse(cx, cy, rx, ry, col);
  cv.fillEllipse(cx - 11, cy - 14, 6, 4, mix(col, 0xFFFFFF, 0.5f));
  cv.fillEllipse(cx - 13, cy + ry, 8, 4, mix(col, C_BG, 0.25f));
  cv.fillEllipse(cx + 13, cy + ry, 8, 4, mix(col, C_BG, 0.25f));

  const uint32_t INK = 0x15181F;
  bool blink = frame % 110 < 4;
  for (int s = -1; s <= 1; s += 2) {
    int ex = cx + s * 11, ey = cy - 3;
    if (sleep || blink) cv.fillRect(ex - 5, ey, 10, 2, INK);
    else {
      cv.fillEllipse(ex, ey, 5, panic ? 8 : 6, INK);
      cv.fillCircle(ex + 1 + (int)(1.5f * sinf(t * 0.3f)), ey - 2, 2, (uint32_t)0xFFFFFF);
      if (tired && !panic) cv.fillRect(ex - 6, ey - 7, 12, 6, col);        // тяжёлые веки
    }
  }
  if (sleep) cv.fillCircle(cx, cy + 11, 2, INK);
  else if (panic) cv.fillEllipse(cx, cy + 13, 5, 4, INK);
  else if (tired || lost) cv.fillRect(cx - 5, cy + 12, 10, 2, INK);
  else { cv.fillEllipse(cx, cy + 10, 7, 5, INK); cv.fillRect(cx - 8, cy + 4, 17, 6, col); }  // улыбка
  if (tired && !sleep) cv.fillEllipse(cx + 24, cy - 14 + (frame / 3) % 12, 2, 4, (uint32_t)0x7CC8FF);  // капля пота
  if (sleep) {
    cv.setFont(&fonts::Font2);
    cv.setTextDatum(middle_center);
    for (int i = 0; i < 3; i++) {
      int k = (frame + i * 25) % 75;
      cv.setTextColor(mix(C_TEXT, C_BG, k / 75.f));
      cv.drawString("z", cx + 32 + k / 6, cy - 14 - k / 3);
    }
  }

  static const char* SAY[5][3] = {
    {"Let's build!", "So much energy", "What's next?"},
    {"Going steady", "Nice pace", "Doing fine"},
    {"Getting tired", "Shorter prompts?", "Let's slow down"},
    {"Almost empty!", "Save it!", "Last drops!"},
    {"Zzz...", "Recharging", "Back soon"}};
  int mood = sleep ? 4 : panic ? 3 : tired ? 2 : left <= 60 ? 1 : 0;
  String line = lost ? "Where's my PC?" : SAY[mood][(frame / 240) % 3];
  cv.fillRoundRect(118, 28, 116, 26, 8, C_TRACK);
  cv.fillTriangle(118, 38, 118, 46, 109, 47, C_TRACK);
  cv.setFont(&fonts::Font2);
  cv.setTextDatum(middle_center);
  cv.setTextColor(C_TEXT);
  cv.drawString(line, 176, 41);

  cv.setFont(&fonts::FreeSansBold18pt7b);
  cv.setTextDatum(middle_left);
  cv.setTextColor(lost ? C_DIM : levelColor(left));
  cv.drawString(String((int)roundf(left)) + "%", 124, 79);
  cv.setFont(&fonts::Font0);
  cv.setTextColor(C_DIM);
  cv.drawString("reset in " + (sessLeftSec() ? hm(sessLeftSec()) : String("--:--")), 125, 103);
  cv.drawString("week " + String((int)roundf(shownWeek)) + "%", 125, 116);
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
  cv.setFont(&fonts::FreeSansBold12pt7b);
  cv.setTextColor(ovColor);
  cv.drawString(ovTitle, 120, 28);
  cv.setFont(&FONT_CYR);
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
