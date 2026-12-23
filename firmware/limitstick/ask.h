// Запрос разрешения: Пип спрашивает, вниз — подробности, в конце «Разрешить» и «Запретить»
// Вопрос приходит зашифрованным, ответ подписывается ключом, полученным по USB (см. app/approvals.py)
#pragma once
#include <mbedtls/md.h>
#include <vector>

uint8_t pairKey[32];
bool paired = false;

String askId, askTitle;
std::vector<String> askLines;
bool askOpen = false, askCan = false, askInfo = false;
int askPos = -1;                      // -1 — Пип, дальше прокрутка текста, затем кнопки
String answerQuery;                   // ответ, который ждёт отправки (под netMux)
volatile int answerState = 0;         // 0 нет, 1 отправляется, 2 принят, 3 не принят
String answerGiven;
unsigned long answerAt = 0, askAt = 0;
const int ASK_ROWS = 6;

bool fromHex(const String& s, uint8_t* out, size_t n) {
  if (s.length() != n * 2) return false;
  for (size_t i = 0; i < n * 2; i++) {
    char c = s[i];
    int v = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
    if (v < 0) return false;
    out[i / 2] = i % 2 ? out[i / 2] | v : v << 4;
  }
  return true;
}

void askMac(const char* kind, const uint8_t* id, const uint8_t* data, size_t n, uint8_t out[32]) {
  mbedtls_md_context_t c;
  mbedtls_md_init(&c);
  mbedtls_md_setup(&c, mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1);
  mbedtls_md_hmac_starts(&c, pairKey, 32);
  mbedtls_md_hmac_update(&c, (const uint8_t*)kind, strlen(kind));
  mbedtls_md_hmac_update(&c, id, 16);
  mbedtls_md_hmac_update(&c, data, n);
  mbedtls_md_hmac_finish(&c, out);
  mbedtls_md_free(&c);
}

void loadPair() { paired = prefs.getBytesLength("pair") == 32 && prefs.getBytes("pair", pairKey, 32) == 32; }

// ключ приходит только по кабелю: K и 64 шестнадцатеричных знака
void readPairKey() {
  Serial.setTimeout(500);
  String s = Serial.readStringUntil('\n');
  s.trim();
  uint8_t k[32];
  if (!fromHex(s, k, 32)) { Serial.println("KEY BAD"); return; }
  memcpy(pairKey, k, 32);
  prefs.putBytes("pair", pairKey, 32);
  paired = true;
  Serial.println("KEY OK");
  overlay(L("Готово!", "Done!"), L("Стик связан с компьютером", "The stick is paired"), C_GREEN, 5000);
}

void wrapAsk(const String& text) {          // 38 знаков в строке, длинные слова режем, ничего не теряем
  askLines.clear();
  String line;
  int width = 0;
  auto flush = [&]() { askLines.push_back(line); line = ""; width = 0; };
  size_t i = 0;
  while (i < text.length()) {
    if (text[i] == '\n') { flush(); i++; continue; }
    size_t j = i;
    int w = 0;
    while (j < text.length() && text[j] != '\n' && (text[j] != ' ' || j == i)) {
      if ((text[j] & 0xC0) != 0x80) { if (w == 38) break; w++; }
      j++;
    }
    if (width && width + w > 38) {          // перенос: пробел на стыке строк не нужен
      flush();
      if (text[i] == ' ') i++;
      continue;
    }
    line += text.substring(i, j);
    width += w;
    i = j;
  }
  if (line.length()) flush();
}

void closeAsk() { askOpen = false; askId = ""; askLines.clear(); }

// true — появился новый вопрос
bool applyAsk(JsonObject a) {
  if (a.isNull() || !paired) { if (askOpen && !answerState) closeAsk(); return false; }
  String id = a["id"] | "";
  if (id == askId) return false;            // уже показали, закрыли или ответили
  String box = a["box"] | "", sign = a["mac"] | "";
  uint8_t rid[16], want[32], got[32];
  size_t n = box.length() / 2;
  std::vector<uint8_t> d(n + 1);
  if (!n || n > 6000 || !fromHex(id, rid, 16) || !fromHex(sign, got, 32) || !fromHex(box, d.data(), n)) return false;
  askMac("ask", rid, d.data(), n, want);
  if (memcmp(want, got, 32)) return false;  // не от нашего компьютера
  for (size_t i = 0; i < n; i += 32) {
    uint8_t ctr[4] = {0, 0, (uint8_t)(i / 32 >> 8), (uint8_t)(i / 32)}, ks[32];
    askMac("enc", rid, ctr, 4, ks);
    for (size_t k = 0; k < 32 && i + k < n; k++) d[i + k] ^= ks[k];
  }
  JsonDocument q;
  if (deserializeJson(q, d.data(), n)) return false;
  askTitle = q["t"] | "";
  wrapAsk(q["x"] | "");
  askCan = q["ok"] | false;
  askInfo = q["info"] | false;
  askId = id;
  askPos = -1;
  askAt = millis();
  askOpen = true;
  answerState = 0;
  return true;
}

int askScrolls() { return max(0, (int)askLines.size() - ASK_ROWS); }          // последняя позиция прокрутки
int askButtons() { return askInfo ? 1 : askCan ? 2 : 1; }                     // «Понятно»; обе; только «Запретить»
int askChosen() { return askPos - askScrolls() - 1; }                         // 0 и дальше — выбранная кнопка
String askButton(int i) {
  if (askInfo) return L("Отвечу на ПК", "Answer on the PC");
  return askCan && i == 0 ? L("Разрешить", "Allow") : L("Запретить", "Deny");
}

bool askQuick() { return cfgQuick && askCan; }     // разрешить можно, не открывая текст

void askMove(int d) {
  tone(2600, 12);
  int step = askPos >= 0 && askPos < askScrolls() ? 3 : 1, last = askScrolls() + askButtons();
  if (d > 0) askPos = askPos < 0 ? 0 : askPos < askScrolls() ? min(askPos + step, askScrolls()) : min(askPos + 1, last);
  else askPos = askPos > askScrolls() ? askPos - 1 : askPos > 0 ? max(askPos - 3, 0) : -1;
}

void askSelect() {
  int b = askChosen();
  if (askPos < 0 && askQuick()) {           // быстрый ответ с первого экрана
    if (millis() - askAt < 900) return;     // нажали раньше, чем увидели вопрос
    b = 0;
  }
  if (b < 0) { askMove(1); return; }        // M5 до конца текста просто листает дальше
  tone(3200, 18);
  if (askInfo) { askOpen = false; return; }
  const char* d = askCan && b == 0 ? "allow" : "deny";
  uint8_t rid[16], m[32];
  fromHex(askId, rid, 16);
  askMac("ans", rid, (const uint8_t*)d, strlen(d), m);
  String q = "?id=" + askId + "&d=" + d + "&mac=";
  char h[3];
  for (uint8_t x : m) { snprintf(h, sizeof(h), "%02x", x); q += h; }
  answerGiven = d;
  answerAt = millis();
  answerState = 1;
  xSemaphoreTake(netMux, portMAX_DELAY);
  answerQuery = q;
  xSemaphoreGive(netMux);
}

// сетевая задача: отправить ответ, если он есть
void sendAnswer() {
  xSemaphoreTake(netMux, portMAX_DELAY);
  String q = answerQuery;
  xSemaphoreGive(netMux);
  if (!q.length()) return;
  String url = serverUrl;
  url.replace("/usage", "/answer");
  int code = -1;
  for (int i = 0; i < 3 && code <= 0; i++) {
    HTTPClient http;
    http.setConnectTimeout(1500);
    http.setTimeout(3000);
    if (http.begin(url + q)) code = http.GET();
    http.end();
  }
  xSemaphoreTake(netMux, portMAX_DELAY);
  answerQuery = "";
  xSemaphoreGive(netMux);
  answerState = code == 200 ? 2 : 3;
  netNow = true;
}

void askLoop() {                            // результат показываем полторы секунды
  static int shown = 0;
  if (answerState < 2) { shown = 0; return; }
  if (!shown) { shown = 1; answerAt = millis(); playSound(answerState == 2 ? 7 : 0, 60); }
  if (millis() - answerAt > (answerState == 2 ? 1500 : 4000)) { answerState = 0; askOpen = false; }
}

void drawAsk() {
  const uint32_t AMBER = 0xEF9F27, BROWN = 0x5A3808;
  cv.setTextSize(1);
  if (answerState) {
    bool yes = answerGiven == "allow", bad = answerState == 3;
    cv.fillScreen(bad ? C_BG : yes ? 0x1F3B2A : 0x46201C);
    drawPip(120, 50, 0.7f, bad ? PIP_LOST : yes ? PIP_PARTY : PIP_CALM, shownLeft / 100);
    centerText(answerState == 1 ? L("Отправляю...", "Sending...") : bad ? L("Ответьте на компьютере", "Answer on the PC")
               : yes ? L("Разрешено", "Allowed") : L("Запрещено", "Denied"), 114, C_TEXT);
    return;
  }
  if (askPos < 0) {                         // Пип спрашивает
    cv.fillScreen(frame % 30 < 4 ? 0xFFC45C : AMBER);
    drawBattery(236, 4, P_INK, 0x8A5A14, false);
    drawPip(62, 66, 0.84f, PIP_ALERT, shownLeft / 100);
    cv.setFont(&FONT_CYR);
    cv.setTextDatum(middle_left);
    cv.setTextColor(P_INK);
    cv.drawString(askInfo ? L("Есть", "I have") : L("Можно,", "May I,"), 134, 33);
    cv.drawString(askInfo ? L("вопрос!", "a question") : L("хозяин?", "please?"), 134, 54);
    cv.setFont(&FONT_SM);
    cv.setTextColor(BROWN);
    cv.drawString(fitLine(askTitle, 104), 134, 74);
    cv.setTextColor(P_INK);                 // начало описания, чтобы не разрешать вслепую
    String all = askLines.empty() ? String() : askLines[0], first = fitLine(all, 102);
    cv.drawString(first, 134, 89);
    String rest = all.substring(first.length());
    rest.trim();
    cv.drawString(fitLine(rest, 102), 134, 102);
    cv.setTextDatum(middle_center);
    int y = 121 + (frame / 12) % 3;
    if (askQuick()) {
      cv.fillRoundRect(4, 113, 128, 20, 6, (uint32_t)0x1C6B45);
      cv.setTextColor(P_WHITE);
      cv.drawString(L("M5: разрешить", "M5: allow"), 68, 123);
      cv.fillRoundRect(136, 113, 100, 20, 6, P_INK);
      cv.setTextColor(P_CREAM);
      cv.drawString(L("читать", "read"), 194, 123);
      cv.fillTriangle(152, y, 162, y, 157, y + 5, C_ACCENT);
    } else {
      cv.fillRoundRect(4, 113, 232, 20, 6, P_INK);
      cv.setTextColor(P_CREAM);
      cv.drawString(L("вниз: подробнее и ответ", "down: details and answer"), 126, 123);
      cv.fillTriangle(20, y, 30, y, 25, y + 5, C_ACCENT);
    }
    return;
  }
  cv.fillScreen(C_BG);
  cv.fillRect(0, 0, 240, 17, AMBER);
  drawBattery(236, 4, P_INK, 0x8A5A14, false);
  cv.setFont(&FONT_SM);
  cv.setTextDatum(middle_left);
  cv.setTextColor(P_INK);
  cv.drawString(fitLine(askTitle, 172), 6, 8);
  int top = min(askPos, askScrolls());
  cv.setTextColor(C_TEXT);
  for (int i = 0; i < ASK_ROWS && top + i < (int)askLines.size(); i++) cv.drawString(askLines[top + i], 5, 26 + i * 14);
  if (askScrolls()) {
    int h = ASK_ROWS * 14, bh = max(10, h * ASK_ROWS / (int)askLines.size());
    cv.fillRoundRect(236, 20, 3, h, 1, C_TRACK);
    cv.fillRoundRect(236, 20 + (h - bh) * top / askScrolls(), 3, bh, 1, C_ACCENT);
  }
  int n = askButtons(), w = (232 - 4 * (n - 1)) / n, sel = askChosen();
  cv.setFont(&FONT_CYR);
  cv.setTextDatum(middle_center);
  for (int i = 0; i < n; i++) {
    int x = 4 + i * (w + 4);
    bool deny = !askInfo && !(askCan && i == 0);
    uint32_t c = deny ? C_RED : askInfo ? C_ACCENT : C_GREEN;
    if (i == sel) cv.fillRoundRect(x, 109, w, 24, 7, c);
    else cv.drawRoundRect(x, 109, w, 24, 7, mix(C_BG, c, 0.55f));
    cv.setTextColor(i == sel ? P_INK : mix(C_BG, c, 0.8f));
    cv.drawString(askButton(i), x + w / 2, 121);
  }
}
