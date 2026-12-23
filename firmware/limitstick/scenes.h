// Сценки Пипа: семечка, колесо, банка. В каждой три состояния: работает, в фоне, отдыхает
// Сцена занимает левую часть экрана, x 0..125. t идёт от 0 до 1 за 3,84 с, движение замкнуто
#pragma once

constexpr uint32_t S_SHELL = 0x8A6242, S_SHELL2 = 0xA77B50, S_GLASS = 0x8FA3A0, S_JAR = 0x1E1712;
constexpr uint32_t S_NUT = 0xB5733C, S_CAP = 0xE3BE86, S_NUTLIGHT = 0xE09A5C, S_SWEAT = 0x7CC8FF;
enum PipState { PS_WORK, PS_BACK, PS_REST };

void sEl(float x, float y, float rx, float ry, uint32_t c) {
  cv.fillEllipse((int)roundf(x), (int)roundf(y), max(1, (int)roundf(rx)), max(1, (int)roundf(ry)), c);
}
void sBar(float x, float y, float w, float h, uint32_t c) {
  cv.fillRect((int)roundf(x), (int)roundf(y), max(1, (int)roundf(w)), max(1, (int)roundf(h)), c);
}
float ease(float v) { v = constrain(v, 0.f, 1.f); return v * v * (3 - 2 * v); }

// семечка: острый верх, круглый низ, светлые полоски
void drawSeed(LovyanGFX& g, float x, float y, float r, float a, uint32_t col) {
  float ca = cosf(a), sa = sinf(a);
  auto tx = [&](float u, float v) { return (int)roundf(x + u * ca - v * sa); };
  auto ty = [&](float u, float v) { return (int)roundf(y + u * sa + v * ca); };
  int n = r > 9 ? 12 : 5;
  float pu = 0, pv = -r * 1.35f;
  for (int i = 1; i <= n; i++) {
    float k = (float)i / n, u = r * 0.72f * sinf(PI * powf(k, 1.45f)), v = -r * 1.35f + r * 2.35f * k;
    g.fillTriangle(tx(-pu, pv), ty(-pu, pv), tx(pu, pv), ty(pu, pv), tx(u, v), ty(u, v), col);
    g.fillTriangle(tx(-pu, pv), ty(-pu, pv), tx(-u, v), ty(-u, v), tx(u, v), ty(u, v), col);
    pu = u; pv = v;
  }
  if (r < 5) return;
  for (int q = r > 9 ? -1 : 0; q <= (r > 9 ? 1 : 0); q++) {
    int x0 = tx(q * r * 0.2f, -r * 0.75f), y0 = ty(q * r * 0.2f, -r * 0.75f), x1 = tx(q * r * 0.42f, r * 0.1f), y1 = ty(q * r * 0.42f, r * 0.1f);
    int x2 = tx(q * r * 0.34f, r * 0.6f), y2 = ty(q * r * 0.34f, r * 0.6f);
    for (int w = 0; w < (r > 9 ? 2 : 1); w++) { g.drawLine(x0 + w, y0, x1 + w, y1, P_CREAM); g.drawLine(x1 + w, y1, x2 + w, y2, P_CREAM); }
  }
}

// банка с семечками рисуется один раз в спрайт: семечек много, и они не должны мерцать
M5Canvas jarCv(&M5.Display);
uint32_t jarKey = 0;

void drawJar(int x, int y, int w, int h, float fill, bool lid) {
  int level = (int)(constrain(fill, 0.f, 1.f) * 25);              // перерисовываем, когда уровень заметно изменился
  uint32_t key = (uint32_t)w << 16 | h << 8 | level | 0x80000000u;
  if (key != jarKey) {
    jarCv.deleteSprite();
    jarCv.setColorDepth(16);
    if (!jarCv.createSprite(w, h)) { jarKey = 0; return; }
    jarKey = key;
    jarCv.fillScreen(C_BG);
    jarCv.fillRoundRect(0, 0, w, h, 9, S_JAR);
    uint32_t rnd = 7;
    auto next = [&](int n) { rnd = rnd * 1103515245u + 12345u; return (int)(rnd >> 16) % n; };
    const uint32_t COL[4] = {S_SHELL, S_SHELL2, P_WHEEL, P_CREAM};
    int top = h - 4 - (int)((h - 8) * level / 25.f);
    for (int yy = h - 6, row = 0; yy > top; yy -= 6, row++)
      for (int xx = 8; xx < w - 8; xx += 7)
        drawSeed(jarCv, xx + (row % 2) * 3 - 1, yy + next(3) - 1, 4, (next(240) - 120) / 100.f, COL[next(4)]);
  }
  jarCv.pushSprite(&cv, x, y);
}

void drawGlass(int x, int y, int w, int h, bool lid) {
  cv.drawRoundRect(x, y, w, h, 9, S_GLASS);
  cv.drawRoundRect(x + 1, y + 1, w - 2, h - 2, 8, S_GLASS);
  cv.fillRect(x + 6, y + 14, 2, 20, C_TEXT);
  if (!lid) return;
  cv.fillRoundRect(x + 3, y - 7, w - 6, 9, 3, P_DARK);
  cv.fillRect(x + 6, y - 5, w - 12, 2, P_FUR);
}

void drawLimb(float x0, float y0, float x1, float y1, float w, int r) {
  cv.drawWideLine(x0, y0, x1, y1, w / 2, P_FUR);
  sEl(x1, y1, r + 1, r, P_DARK);
}

void drawNuts() {
  static const uint8_t AT[3][2] = {{108, 122}, {121, 122}, {115, 111}};
  for (auto& n : AT) {
    int x = n[0], y = n[1], r = 6;
    cv.fillCircle(x, y, r, S_NUT);
    for (int d = -r; d <= -3; d++) { int w = (int)sqrtf(r * r - d * d); cv.drawFastHLine(x - w, y + d, w * 2 + 1, S_CAP); }
    cv.fillRect(x - 1, y - r - 2, 2, 2, S_CAP);
    cv.fillRect(x - r + 3, y + 1, 2, 2, S_NUTLIGHT);
  }
}

void drawBelly(float x, float y, float g) {
  sEl(x, y - g / 2, 37, 27 + g / 2, P_FUR);
  sEl(x, y + 2 - g / 2, 28, 22 + g / 2, P_CREAM);
  sBar(x - 1, y + 9, 3, 2, P_DARK);
  sEl(x - 23, 126, 10, 5, P_DARK);
  sEl(x + 23, 126, 10, 5, P_DARK);
}

void drawSitting(float x) {
  sEl(x, 114, 25, 15, P_FUR);
  sEl(x, 117, 14, 11, P_CREAM);
  sEl(x - 13, 127, 8, 4, P_DARK);
  sEl(x + 13, 127, 8, 4, P_DARK);
}

void drawStandingWheel(int cx, int cy, int r, float a, int foot) {
  for (int q = -1; q <= 1; q += 2) cv.drawWideLine(cx, cy, cx + q * r * 0.7f, cy + r + foot, 2, P_WHEEL);
  for (int i = 0; i < 6; i++) {
    float b = a + i * PI / 3;
    cv.drawWideLine(cx, cy, cx + cosf(b) * (r - 3), cy + sinf(b) * (r - 3), 0.8f, P_WHEEL);
  }
  cv.fillArc(cx, cy, r - 3, r, 0, 360, P_WHEEL);
}

void crumbs(float t, int n, float x, float from, float step, float spread, uint32_t c) {
  for (int i = 0; i < n; i++) {
    float k = fmodf(t * 4 + i * 0.37f, 1);
    sBar(x + (i % 2 ? -1 : 1) * (from + i * step + spread * k), 108 + 14 * k * k, 2, 2, c);
  }
}

void setPip(float lookX, float lookY, float chew, float ear = 0, float rot = 0) {
  pipLookX = lookX; pipLookY = lookY; pipChew = chew; pipEar = ear; pipRot = rot;
}

// ---------- A: семечка ----------
void sceneSeedWork(float t, float ch) {
  float n = sinf(t * 24 * PI);
  sEl(62, 125, 40, 4, C_TRACK);
  setPip(0, 4, 1.6f * n);
  drawPip(62, 66, 0.88f, PIP_CALM, ch);
  drawSeed(cv, 62, 100 + roundf(n), 15, 0, S_SHELL);
  sEl(48, 104 + roundf(n), 8, 7, P_DARK);
  sEl(76, 104 + roundf(n), 8, 7, P_DARK);
  crumbs(t, 6, 62, 12, 3, 14, P_CREAM);
}

void sceneSeedBack(float t, float ch) {         // тянется к орехам, не достаёт, вздыхает и пробует снова
  sEl(64, 129, 60, 3, C_TRACK);
  drawNuts();
  float a = ease((t - 0.10f) / 0.14f) - ease((t - 0.52f) / 0.10f);
  float shake = t > 0.26f && t < 0.52f ? sinf(t * 32 * PI) : 0;
  bool lost = t > 0.54f && t < 0.96f;
  drawBelly(40, 104, 0);
  sEl(11, 108, 6, 5, P_DARK);
  float hx = 68 + 21 * a + shake, hy = 116 - 7 * a;
  setPip(lost ? 0 : 6, 3, 0, lost ? 5 * (1 - a) : 0);
  drawPip(40 + 8 * a, 64 + 4 * (1 - a), 0.56f, lost ? PIP_TIRED : PIP_CALM, ch);
  drawLimb(64 + 4 * a, 98, hx, hy, 8, 5);
  if (a > 0.8f) {
    for (int d = -3; d <= 3; d += 3) sBar(hx + 5, hy + d - 1, 3, 2, P_DARK);
    for (int d = 0; d < 2; d++) sBar(15 - d * 5, 44 + d * 8 + shake, 2, 4, S_SWEAT);
  }
  if (t > 0.60f && t < 0.80f) { float k = (t - 0.60f) / 0.20f; sEl(84 + 10 * k, 82 - 4 * k, 2 + 2 * k, 1 + 2 * k, C_DIM); }
}

void sceneSeedRest(float t, float ch, bool empty) {
  sEl(64, 129, 60, 3, C_TRACK);
  if (!empty) drawNuts();
  float g = 2 + 2 * sinf(t * 2 * PI);
  drawBelly(44, 104, g);
  drawPip(44, 68 - roundf(g / 2), 0.56f, PIP_SLEEP, ch);
  sEl(15, 108 - roundf(g / 2), 6, 5, P_DARK);
  sEl(73, 108 - roundf(g / 2), 6, 5, P_DARK);
  drawZzz(82, 48);
}

// ---------- B: колесо ----------
void sceneWheelWork(float, float ch) {
  drawWheel(62, 62, 56, 0.05f + (pcV[4] > 0 ? pcV[4] : 40) * 0.002f);
  drawPip(62, 78 - 3 * fabsf(sinf(frame * 0.35f)), 0.55f, PIP_RUN, ch);
}

void sceneWheelBack(float t, float ch) {        // лениво подкручивает одной лапой
  sEl(66, 129, 58, 3, C_TRACK);
  float k = fmodf(t * 3, 1), push = k < 0.45f ? ease(k / 0.45f) : 1 - ease((k - 0.45f) / 0.55f);
  drawStandingWheel(44, 68, 42, t * 2 * PI, 16);
  sEl(97, 113, 23, 16, P_FUR);
  sEl(97, 116, 13, 12, P_CREAM);
  sEl(85, 127, 8, 4, P_DARK);
  sEl(109, 127, 8, 4, P_DARK);
  setPip(-6, 3, 1.5f * sinf(t * 12 * PI));
  drawPip(97, 83, 0.5f, PIP_CALM, ch);
  float b = 0.85f + 0.55f * push;
  drawLimb(81, 107, 44 + 42 * cosf(b), 68 + 42 * sinf(b), 7, 5);
  drawSeed(cv, 106, 110, 6, 0, S_SHELL);
  sEl(112, 113, 5, 4, P_DARK);
}

void sceneWheelRest(float t, float ch) {        // растянулся на животе перед колесом
  sEl(66, 129, 60, 3, C_TRACK);
  drawStandingWheel(46, 54, 42, PI / 6, 30);
  float g = roundf(1.5f * sinf(t * 2 * PI));
  sEl(15, 122, 4, 3, P_PINK);
  sEl(46, 113 - g / 2, 32, 14 + g / 2, P_FUR);
  sEl(26, 125, 11, 4, P_DARK);
  setPip(0, 0, 0, 0, 0.22f);
  drawPip(90, 101 - g / 2, 0.5f, PIP_SLEEP, ch);
  sEl(72, 125, 10, 4, P_DARK);
  sEl(96, 126, 10, 4, P_DARK);
  drawZzz(106, 66);
}

// ---------- C: банка, уровень в ней — остаток лимита ----------
void sceneJarWork(float t, float ch) {
  float n = sinf(t * 24 * PI);
  sEl(63, 128, 60, 3, C_TRACK);
  drawJar(4, 44, 50, 84, ch, false);
  drawGlass(4, 44, 50, 84, false);
  drawSitting(90);
  setPip(0, 4, 2 * n);
  drawPip(90, 80, 0.56f, PIP_CALM, ch);
  drawSeed(cv, 90, 104 + roundf(n), 11, 0, S_SHELL);
  sEl(79, 107 + roundf(n), 6, 5, P_DARK);
  sEl(101, 107 + roundf(n), 6, 5, P_DARK);
  crumbs(t, 5, 90, 10, 3, 9, C_TEXT);
}

void sceneJarBack(float t, float ch) {          // семечки сами сыплются в миску
  const uint32_t COL[3] = {P_CREAM, S_SHELL2, S_SHELL};
  sEl(63, 128, 60, 3, C_TRACK);
  drawJar(4, 20, 50, 62, ch, true);
  drawGlass(4, 20, 50, 62, true);
  cv.fillRect(9, 82, 4, 46, P_WHEEL);
  cv.fillRect(45, 82, 4, 46, P_WHEEL);
  cv.fillRect(24, 81, 10, 6, P_DARK);
  for (int i = 0; i < 3; i++) {
    float k = fmodf(t * 3 + i / 3.f, 1);
    drawSeed(cv, 28 + i, 90 + 24 * k * k, 4, i + k * 5, COL[i]);
  }
  static const uint8_t PILE[5] = {20, 25, 30, 35, 39};
  for (uint8_t x : PILE) drawSeed(cv, x, 116, 4, x, x % 2 ? P_CREAM : S_SHELL);
  for (int d = 0; d <= 13; d++) { int w = (int)(14 * sqrtf(1 - d * d / 169.f)); cv.drawFastHLine(29 - w, 117 + d, w * 2 + 1, P_FUR); }
  drawSitting(92);
  setPip(0, 0, 1.5f * sinf(t * 12 * PI));
  drawPip(92, 83, 0.56f, PIP_JOY, ch);
  sEl(72, 109, 6, 5, P_DARK);
  sEl(112, 109, 6, 5, P_DARK);
}

void sceneJarRest(float t, float ch, bool empty) {   // спит в банке на запасах; лимит кончился — банка пуста
  const uint32_t COL[3] = {S_SHELL, P_CREAM, S_SHELL2};
  const int x = 8, y = 27, w = 106, h = 102;
  sEl(63, 130, 60, 3, C_TRACK);
  drawJar(x, y, w, h, empty ? 0 : 0.38f, false);
  float g = roundf(sinf(t * 2 * PI));
  drawPip(61, (empty ? 90 : 81) - g, 0.64f, PIP_SLEEP, ch);
  sEl(47, empty ? 119 : 108, 10, 5, P_DARK);
  sEl(75, empty ? 119 : 108, 10, 5, P_DARK);
  if (!empty) for (int i = 0; i < 9; i++) drawSeed(cv, 22 + i * 10, 112 + i % 2 * 3, 4, i * 0.9f, COL[i % 3]);
  drawGlass(x, y, w, h, false);
  cv.fillRect(x + 8, y - 5, w - 16, 6, S_GLASS);
  cv.fillRoundRect(x + 3, y - 14, w - 6, 11, 3, P_DARK);
  cv.fillRect(x + 6, y - 12, w - 12, 2, P_FUR);
  for (int i = x + 9; i < x + w - 8; i += 6) cv.fillRect(i, y - 8, 2, 4, P_WHEEL);
  drawZzz(94, 58);
}

// набор из настроек: 0 — классика (колесо, орехи, банка), 1 — семечка, 2 — колесо, 3 — банка
void drawScene(PipState st, float cheeks, bool empty = false) {
  float t = (millis() % 3840) / 3840.f;
  int set = cfgPip ? cfgPip : st == PS_WORK ? 2 : st == PS_BACK ? 1 : 3;
  cv.setTextSize(1);
  if (set == 1) st == PS_WORK ? sceneSeedWork(t, cheeks) : st == PS_BACK ? sceneSeedBack(t, cheeks) : sceneSeedRest(t, cheeks, empty);
  else if (set == 2) st == PS_WORK ? sceneWheelWork(t, cheeks) : st == PS_BACK ? sceneWheelBack(t, cheeks) : sceneWheelRest(t, cheeks);
  else st == PS_WORK ? sceneJarWork(t, cheeks) : st == PS_BACK ? sceneJarBack(t, cheeks) : sceneJarRest(t, cheeks, empty);
  setPip(0, 0, 0);
}
