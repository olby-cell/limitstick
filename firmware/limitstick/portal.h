// Настройка Wi-Fi с телефона: стик создаёт свою сеть, показывает QR-код и открывает страницу выбора сети
#pragma once
#include <WebServer.h>
#include <DNSServer.h>
#include <esp_wifi.h>

bool wifiSaved() {
  wifi_config_t c = {};
  return esp_wifi_get_config(WIFI_IF_STA, &c) == ESP_OK && c.sta.ssid[0];
}

String htmlEsc(const String& s) {
  String r;
  for (char ch : s) {
    if (ch == '&') r += "&amp;"; else if (ch == '<') r += "&lt;"; else if (ch == '>') r += "&gt;";
    else if (ch == '"') r += "&quot;"; else r += ch;
  }
  return r;
}

const char PAGE_HEAD[] PROGMEM = R"(<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>LimitStick</title>
<style>body{font:17px/1.5 system-ui,sans-serif;background:#140e0a;color:#fcefdc;margin:0;padding:28px 20px;max-width:420px;margin:auto}h1{font-size:24px;margin:0 0 6px}p{color:#a08a76;margin:0 0 20px}label{display:block;margin:16px 0 5px}
input,select,button{font:inherit;width:100%;box-sizing:border-box;padding:12px;border-radius:10px;border:1px solid #43352a;background:#211812;color:inherit}button{background:#eba45a;color:#23150d;border:0;font-weight:650;margin-top:22px}</style></head><body>)";

void setupPortal() {
  portalActive = true;
  while (netBusy) delay(20);
  char ssid[24], pass[9];
  uint8_t mac[6];
  WiFi.macAddress(mac);
  snprintf(ssid, sizeof(ssid), "LimitStick-%02X%02X", mac[4], mac[5]);
  const char* abc = "abcdefghjkmnpqrstuvwxyz23456789";
  for (int i = 0; i < 8; i++) pass[i] = abc[esp_random() % 31];
  pass[8] = 0;

  cv.fillScreen(C_BG);
  cv.setFont(&fonts::Font2); cv.setTextSize(1); cv.setTextDatum(middle_center); cv.setTextColor(C_TEXT);
  cv.drawString("Looking for Wi-Fi...", 120, 67);
  cv.pushSprite(0, 0);

  WiFi.disconnect();
  WiFi.mode(WIFI_AP_STA);
  int found = WiFi.scanNetworks();
  String options;
  for (int i = 0; i < found; i++) {
    String s = WiFi.SSID(i);
    bool dup = !s.length();
    for (int k = 0; k < i && !dup; k++) dup = WiFi.SSID(k) == s;
    if (!dup) options += "<option>" + htmlEsc(s) + "</option>";
  }
  WiFi.softAP(ssid, pass);
  DNSServer dns;
  WebServer web(80);
  dns.start(53, "*", WiFi.softAPIP());
  String wantSsid, wantPass, note = "";
  bool want = false;

  auto page = [&]() {
    String h = FPSTR(PAGE_HEAD);
    h += "<h1>Wi-Fi</h1><p>Выберите сеть, в которой работает компьютер (2,4 ГГц).<br>Pick the network your computer is on (2.4 GHz).</p>"
         "<form method=\"post\" action=\"/save\"><label for=s>Сеть / Network</label><select id=s name=s>" + options +
         "</select><label for=o>Или введите имя / Or type a name</label><input id=o name=o maxlength=32 autocapitalize=off>"
         "<label for=p>Пароль / Password</label><input id=p name=p type=password maxlength=63>"
         "<button>Подключить / Connect</button></form></body></html>";
    web.send(200, "text/html; charset=utf-8", h);
  };
  web.on("/save", HTTP_POST, [&]() {
    wantSsid = web.arg("o").length() ? web.arg("o") : web.arg("s");
    wantPass = web.arg("p");
    want = wantSsid.length() > 0;
    web.send(200, "text/html; charset=utf-8", String(FPSTR(PAGE_HEAD)) +
      "<h1>Подключаюсь… / Connecting…</h1><p>Смотрите на экран стика. / Look at the stick.</p></body></html>");
  });
  web.onNotFound(page);
  web.begin();

  unsigned long started = millis();
  while (true) {
    M5.update();
    dns.processNextRequest();
    web.handleClient();
    if (M5.BtnPWR.wasClicked()) shutdown(L("Пока!", "Bye!"));
    char k = serialKey();
    if (k == 'S') screenshot();
    if (k == 'K') readPairKey();
    if (handleUsb(k, true)) started = millis();
    if (M5.BtnA.wasClicked() || k == 'X') ESP.restart();   // отмена
    bool joined = WiFi.softAPgetStationNum() > 0;
    if (joined) { if (millis() - started > 60000) started = millis() - 60000; }
    if (millis() - started > 300000) shutdown(L("Время вышло", "Timed out"));

    if (want) {
      want = false;
      delay(400);                                // даём странице уйти на телефон
      WiFi.begin(wantSsid.c_str(), wantPass.c_str());
      unsigned long t = millis();
      while (WiFi.status() != WL_CONNECTED && millis() - t < 15000) {
        cv.fillScreen(C_BG);
        starAngle += 0.1f;
        sparkle(120, 52, 18, starAngle, C_ACCENT);
        cv.setFont(&fonts::Font2); cv.setTextDatum(middle_center); cv.setTextColor(C_TEXT);
        cv.drawString("Connecting...", 120, 98);
        cv.pushSprite(0, 0);
        web.handleClient();
        delay(30);
      }
      if (WiFi.status() == WL_CONNECTED) { beepReset(); delay(300); ESP.restart(); }
      WiFi.disconnect(false, true);              // неверный пароль не запоминаем
      note = "Wrong password?";
      beepLow();
    }

    cv.fillScreen(C_BG);
    cv.fillRect(4, 4, 127, 127, (uint32_t)0xFFFFFF);
    String qr = joined ? String("http://192.168.4.1/") : String("WIFI:T:WPA;S:") + ssid + ";P:" + pass + ";;";
    cv.qrcode(qr, 9, 9, 117, joined ? 2 : 4);
    cv.setTextDatum(top_left);
    cv.setFont(&fonts::FreeSansBold9pt7b);
    cv.setTextColor(C_ACCENT);
    cv.drawString(joined ? "Step 2" : "Step 1", 139, 6);
    cv.setFont(&fonts::Font2);
    cv.setTextColor(C_TEXT);
    cv.drawString(joined ? "Page didn't" : "Scan with", 139, 28);
    cv.drawString(joined ? "open? Scan" : "your phone", 139, 44);
    cv.setFont(&fonts::Font0);
    cv.setTextColor(C_DIM);
    cv.drawString(joined ? "or go to" : ssid, 139, 70);
    cv.setTextColor(C_TEXT);
    cv.drawString(joined ? "192.168.4.1" : pass, 139, 83);
    cv.setTextColor(note.length() ? C_RED : C_DIM);
    cv.drawString(note.length() ? note : String("M5: cancel"), 139, 118);
    cv.pushSprite(0, 0);
    delay(15);
  }
}
