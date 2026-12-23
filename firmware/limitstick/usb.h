// Настройка по кабелю из установщика: ? — кто ты, I — знает ли стик сеть, N — какие сети видно, C{"s":"сеть","p":"пароль"} — подключиться
#pragma once

#if defined(ARDUINO_M5STACK_STICKC_PLUS)
const char* MODEL = "plus";
#else
const char* MODEL = "plus2";
#endif

bool wifiSaved();                            // portal.h

void usbText(const char* ru, const char* en) {
  cv.fillScreen(C_BG);
  drawPip(120, 48, 0.68f, PIP_CALM, 1);
  centerText(L(ru, en), 104, C_TEXT);
  cv.pushSprite(0, 0);
}

void usbNetworks() {
  usbText("Ищу сети Wi-Fi", "Looking for Wi-Fi");
  WiFi.disconnect();
  int n = WiFi.scanNetworks();
  JsonDocument d;
  JsonArray a = d.to<JsonArray>();
  for (int i = 0; i < n && a.size() < 25; i++) {
    String s = WiFi.SSID(i);
    bool dup = !s.length();
    for (JsonVariant v : a) dup |= v["s"].as<String>() == s;
    if (dup) continue;
    JsonObject o = a.add<JsonObject>();
    o["s"] = s;
    o["r"] = WiFi.RSSI(i);
    o["open"] = WiFi.encryptionType(i) == WIFI_AUTH_OPEN;
  }
  WiFi.scanDelete();
  Serial.print("\nNETS ");
  serializeJson(d, Serial);
  Serial.println();
}

bool usbConnect() {
  Serial.setTimeout(1500);
  String line = Serial.readStringUntil('\n');
  JsonDocument d;
  String s, p;
  if (!deserializeJson(d, line)) { s = d["s"] | ""; p = d["p"] | ""; }
  if (!s.length() || s.length() > 32 || p.length() > 63) { Serial.println("\nWIFI BAD"); return false; }
  usbText("Подключаюсь к Wi-Fi", "Joining Wi-Fi");
  WiFi.disconnect();
  delay(100);
  WiFi.begin(s.c_str(), p.c_str());
  unsigned long t = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t < 20000) delay(100);
  if (WiFi.status() != WL_CONNECTED) {
    WiFi.disconnect(false, true);           // неверный пароль не запоминаем
    Serial.println("\nWIFI FAIL");
    return false;
  }
  Serial.println("\nWIFI OK " + WiFi.localIP().toString());
  return true;
}

// true — команда была для установщика
bool handleUsb(char k, bool inPortal) {
  if (k == '?') { Serial.printf("\nLIMITSTICK %s %s\n", FW, MODEL); return true; }
  if (k == 'I') { Serial.println(wifiSaved() ? "\nINFO wifi" : "\nINFO none"); return true; }
  if (k != 'N' && k != 'C') return false;
  bool was = portalActive;
  portalActive = true;                       // сетевая задача ждёт
  while (netBusy) delay(20);
  bool ok = false;
  if (k == 'N') usbNetworks(); else ok = usbConnect();
  if (!inPortal && k == 'N') WiFi.begin();   // вернулись в прежнюю сеть
  portalActive = was;
  offlineSince = 0;
  lastInput = millis();
  if (ok && inPortal) { Serial.flush(); delay(300); ESP.restart(); }
  netNow = true;
  return true;
}
