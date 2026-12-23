// Хомяк Пип: щёки — остаток лимита, колесо — работа, столбиком — нужен ответ, сон — лимит кончился
#pragma once

enum PipMood { PIP_CALM, PIP_RUN, PIP_ALERT, PIP_TIRED, PIP_SLEEP, PIP_LOST, PIP_PARTY, PIP_JOY };

constexpr uint32_t P_FUR = 0xEBA45A, P_DARK = 0xC97A38, P_CREAM = 0xFCE6C6, P_INK = 0x23150D, P_PINK = 0xF0A0A0, P_NOSE = 0xC9566B;
constexpr uint32_t P_WHITE = 0xFFFFFF, P_WHEEL = 0x6B4A30;

float pipLookX = 0, pipLookY = 0;       // куда смотрит
float pipChew = 0, pipEar = 0, pipRot = 0;   // жуёт, опустил уши, наклонил голову

// cx, cy — центр мордочки, s — размер (1 = 104x96 точек), cheeks — 0..1
void drawPip(float cx, float cy, float s, PipMood mood, float cheeks) {
  float t = frame * 0.12f;
  if (mood == PIP_ALERT) cx += 1.5f * sinf(frame * 1.1f);
  auto el = [&](float x, float y, float rx, float ry, uint32_t c) {
    if (pipRot) {                                 // повёрнутый эллипс собираем из треугольников
      float ca = cosf(pipRot), sa = sinf(pipRot);
      auto px = [&](float u, float v) { return (int)roundf(cx + (u * ca - v * sa) * s); };
      auto py = [&](float u, float v) { return (int)roundf(cy + (u * sa + v * ca) * s); };
      int ox = px(x, y), oy = py(x, y), lx = px(x + rx, y), ly = py(x + rx, y);
      for (int i = 1; i <= 20; i++) {
        float u = x + rx * cosf(i * PI / 10), v = y + ry * sinf(i * PI / 10);
        int nx = px(u, v), ny = py(u, v);
        cv.fillTriangle(ox, oy, lx, ly, nx, ny, c);
        lx = nx; ly = ny;
      }
      return;
    }
    cv.fillEllipse((int)roundf(cx + x * s), (int)roundf(cy + y * s), max(1, (int)roundf(rx * s)), max(1, (int)roundf(ry * s)), c);
  };
  auto bar = [&](float x, float y, float w, float h, uint32_t c) {
    if (pipRot) {
      float ca = cosf(pipRot), sa = sinf(pipRot);
      auto px = [&](float u, float v) { return (int)roundf(cx + (u * ca - v * sa) * s); };
      auto py = [&](float u, float v) { return (int)roundf(cy + (u * sa + v * ca) * s); };
      cv.fillTriangle(px(x, y), py(x, y), px(x + w, y), py(x + w, y), px(x + w, y + h), py(x + w, y + h), c);
      cv.fillTriangle(px(x, y), py(x, y), px(x, y + h), py(x, y + h), px(x + w, y + h), py(x + w, y + h), c);
      return;
    }
    cv.fillRect((int)roundf(cx + x * s), (int)roundf(cy + y * s), max(1, (int)roundf(w * s)), max(1, (int)roundf(h * s)), c);
  };
  float ear = (mood == PIP_ALERT ? -5 : mood == PIP_SLEEP ? 4 : 0) + (frame % 130 < 6 ? 2 : 0) + pipEar;
  for (int k = -1; k <= 1; k += 2) {
    el(k * 33, -42 + ear, 16, 16, P_DARK);
    el(k * 33, -41 + ear, 8, 8, P_PINK);
  }
  if (mood == PIP_ALERT || mood == PIP_PARTY) {                 // лапки вверх
    float w = mood == PIP_PARTY ? 5 * sinf(t * 2) : 0;
    for (int k = -1; k <= 1; k += 2) el(k * 51, -14 + k * w, 9, 11, P_DARK);
  }
  el(0, 0, 52, 47, P_FUR);
  el(0, -36, 9, 10, P_DARK);                                    // полоска на лбу
  el(0, -26, 5, 9, P_DARK);
  cheeks = constrain(cheeks, 0.f, 1.f);
  float chew = mood == PIP_CALM && frame % 200 < 60 ? 1.5f * sinf(frame * 0.6f) : 0;
  chew += pipChew;
  float crx = 10 + 19 * cheeks, cry = 8 + 16 * cheeks;
  for (int k = -1; k <= 1; k += 2) el(k * (24 + 15 * cheeks), 15 + chew * k, crx, cry, P_CREAM);
  bar(-5, 19, 4, 11, P_WHITE);                                  // зубы
  bar(1, 19, 4, 11, P_WHITE);
  if (mood == PIP_ALERT || mood == PIP_PARTY) el(0, 26, 7, 6, P_INK);
  el(-8, 14, 11, 9, 0xFFF3DF);
  el(8, 14, 11, 9, 0xFFF3DF);
  el(0, 7, 6, 4, P_NOSE);

  bool blink = frame % 120 < 4;
  for (int k = -1; k <= 1; k += 2) {
    float x = k * 21 + pipLookX, y = -9 + pipLookY;
    if (mood == PIP_SLEEP || (blink && mood != PIP_ALERT)) { bar(x - 8, y, 16, 3, P_INK); continue; }
    if (mood == PIP_PARTY || mood == PIP_JOY) {                 // глаза-дуги
      for (int i = -7; i <= 7; i++) bar(x + i, y - 5 + i * i * 0.13f, 1.5f, 3.5f, P_INK);
      continue;
    }
    if (mood == PIP_ALERT) el(x, y, 11, 11, P_WHITE);
    el(x, y, 7, 7, P_INK);
    if (mood != PIP_ALERT) el(x + 2 + sinf(t * 0.2f), y - 3, 2.6f, 2.6f, P_WHITE);
    if (mood == PIP_TIRED || mood == PIP_LOST) bar(x - 9, y - 9, 18, 8, P_FUR);
  }
}

void drawWheel(int cx, int cy, int r, float speed) {
  static float a = 0;
  a += speed;
  cv.drawWideLine(cx, cy, cx - r * 0.7f, cy + r + 8, 2, P_WHEEL);
  cv.drawWideLine(cx, cy, cx + r * 0.7f, cy + r + 8, 2, P_WHEEL);
  cv.fillArc(cx, cy, r - 4, r, 0, 360, P_WHEEL);
  for (int i = 0; i < 6; i++) {
    float b = a + i * PI / 3;
    cv.drawWideLine(cx, cy, cx + cosf(b) * (r - 3), cy + sinf(b) * (r - 3), 0.8f, P_WHEEL);
  }
}

void drawZzz(int x, int y) {
  cv.setFont(&fonts::Font2);
  cv.setTextSize(1);
  cv.setTextDatum(middle_center);
  for (int i = 0; i < 3; i++) {
    int k = (frame + i * 25) % 75;
    cv.setTextColor(mix(C_TEXT, C_BG, k / 75.f));
    cv.drawString("z", x + k / 6, y - k / 3);
  }
}

#include "scenes.h"
