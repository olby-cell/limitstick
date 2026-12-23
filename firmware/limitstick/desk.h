// Работа в фоне: Пип сидит за столом, а код на мониторе печатается сам. Три сценки сменяют друг друга
#pragma once

constexpr uint32_t D_WOOD = 0x7A5233, D_EDGE = 0x9A6B45, D_CASE = 0x4A3B30, D_SCREEN = 0x0E1A16, D_KEY = 0xCDBBA6;

// монитор с кодом: строки набираются по знаку и уезжают вверх
void drawCodeScreen(int x, int y, int w, int h) {
  cv.fillRect(x + w / 2 - 2, y + h, 5, 7, D_CASE);
  cv.fillRoundRect(x, y, w, h, 3, D_CASE);
  cv.fillRect(x + 2, y + 2, w - 4, h - 4, D_SCREEN);
  const uint32_t COL[4] = {C_GREEN, C_AMBER, C_DIM, 0x7CC8FF};
  int rows = (h - 6) / 4, typed = frame / 2, line = typed / 14;
  for (int r = 0; r < rows; r++) {
    int n = line - rows + 1 + r;
    if (n < 0) continue;
    int indent = (n * 5 % 3) * 3, len = 6 + n * 7 % (w - 18);
    if (r == rows - 1) len = min(len, (typed % 14) * 3);         // эту строку печатают прямо сейчас
    len = min(len, w - 8 - indent);
    if (len > 0) cv.fillRect(x + 4 + indent, y + 4 + r * 4, len, 2, COL[n * 3 % 4]);
    if (r == rows - 1 && frame / 8 % 2) cv.fillRect(x + 5 + indent + max(len, 0), y + 3 + r * 4, 2, 3, P_CREAM);
  }
}

// второй монитор: мультик, в котором мячик скачет по холмам
void drawMovieScreen(int x, int y, int w, int h) {
  const uint32_t SKY = 0x5FA8D8, HILL = 0x4E9A52, SUN = 0xFFD766;
  cv.fillRect(x + w / 2 - 2, y + h, 5, 7, D_CASE);
  cv.fillRoundRect(x, y, w, h, 3, D_CASE);
  cv.fillRect(x + 2, y + 2, w - 4, h - 4, SKY);
  cv.fillCircle(x + w - 9, y + 8, 3, SUN);
  for (int i = 0; i < w - 4; i++) {
    int hh = 6 + (int)(3 * sinf((i + frame * 0.8f) * 0.25f));
    cv.drawFastVLine(x + 2 + i, y + h - 4 - hh, hh, HILL);
  }
  float b = fabsf(sinf(frame * 0.16f));
  cv.fillCircle(x + 12, y + h - 13 - (int)(8 * b), 2, C_RED);
  cv.fillRect(x + 2, y + h - 4, w - 4, 2, D_CASE);
  cv.fillRect(x + 2, y + h - 4, (frame / 6) % (w - 4), 2, C_RED);
}

void drawPhone(int x, int y) {                   // лента листается рывками, как под пальцем
  const uint32_t PAPER = 0xF4F7FB;
  cv.fillRoundRect(x, y, 15, 25, 3, P_INK);
  cv.fillRect(x + 2, y + 3, 11, 19, PAPER);
  int cyc = frame % 40, off = (frame / 40) * 9 + (cyc > 28 ? (cyc - 28) * 9 / 12 : 0);
  const uint32_t PIC[4] = {C_ACCENT, 0x7CC8FF, C_GREEN, P_PINK};
  for (int i = off / 9; i < off / 9 + 4; i++) {
    int py = y + 4 + i * 9 - off, a = max(py, y + 3), z = min(py + 6, y + 22);
    if (z > a) cv.fillRect(x + 3, a, 9, z - a, PIC[i % 4]);
  }
}

void drawDesk(float cheeks) {
  int scene = (millis() / 10000) % 3;            // 0 — телефон, 1 — мультик, 2 — уснул
  const int DESK = 108;
  bool tap = frame / 4 % 2;
  cv.setTextSize(1);
  if (scene == 1) drawMovieScreen(89, 58, 37, 30);
  float px = scene == 0 ? 64 : 62, py = scene == 2 ? 88 + 0.8f * sinf(frame * 0.07f) : 70 + 0.8f * sinf(frame * 0.12f);
  if (scene != 2) cv.fillEllipse((int)px, 107, 25, 19, P_FUR);   // туловище
  if (scene != 2) cv.fillEllipse((int)px, 110, 14, 14, P_CREAM);
  pipLookX = scene == 0 ? 5 : scene == 1 ? 6 : 0;
  pipLookY = scene == 0 ? 5 : 1;
  drawPip(px, py, scene == 2 ? 0.48f : 0.5f, scene == 2 ? PIP_SLEEP : PIP_CALM, cheeks);
  pipLookX = pipLookY = 0;
  drawCodeScreen(1, 56, 38, 34);

  cv.fillRect(0, DESK, 128, 5, D_EDGE);
  cv.fillRect(0, DESK + 5, 128, 135 - DESK - 5, D_WOOD);
  cv.fillRoundRect(24, DESK - 3, 42, 5, 2, D_CASE);              // клавиатура
  for (int i = 0; i < 8; i++) cv.fillRect(27 + i * 5, DESK - 2, 3, 2, i == frame / 5 * 5 % 8 ? C_ACCENT : D_KEY);

  if (scene == 2) {                              // лапки под щекой, а клавиши нажимаются сами
    cv.fillEllipse(80, DESK - 1, 9, 5, P_DARK);
    cv.fillEllipse(94, DESK - 1, 9, 5, P_DARK);
    drawZzz(96, 58);
    return;
  }
  cv.fillEllipse(45 + (frame / 8 % 3) * 4, DESK - 6 + (tap ? 2 : 0), 7, 5, P_DARK);  // печатает одной лапой
  if (scene == 0) {
    drawPhone(95, 80);
    int cyc = frame % 40, swipe = cyc > 28 ? (cyc - 28) / 2 : 0;
    cv.fillEllipse(94, 103, 8, 6, P_DARK);
    cv.fillEllipse(102, 97 - swipe, 3, 4, P_DARK);               // палец листает
  } else {
    int c = frame % 70;                          // семечко из миски в рот
    float k = c < 20 ? c / 20.f : c < 34 ? 1 : c < 54 ? 1 - (c - 34) / 20.f : 0;
    int hx = 98 - (int)(28 * k), hy = DESK - 5 - (int)(22 * k);
    cv.fillEllipse(103, DESK - 2, 11, 5, D_KEY);
    for (int i = 0; i < 5; i++) cv.fillEllipse(96 + i * 3 + 1, DESK - 7 + i % 2, 1, 2, P_INK);
    cv.fillEllipse(hx, hy, 7, 5, P_DARK);
    if (c > 4 && c < 24) cv.fillEllipse(hx - 4, hy - 4, 1, 2, P_INK);
  }
}
