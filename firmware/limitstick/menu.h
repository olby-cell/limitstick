// Меню: боковые кнопки — вверх и вниз, M5 — выбрать, обе боковые вместе — на уровень назад
#pragma once
#include <functional>
#include <vector>

enum MenuPage { MENU_OFF, MENU_MAIN, MENU_SCREEN, MENU_SCREENS, MENU_SOUND, MENU_EVENT, MENU_PC, MENU_WIFI, MENU_ABOUT };
struct Item { String name, value; std::function<void()> act; };

MenuPage menuPage = MENU_OFF;
int menuPos = 0, menuTop = 0, menuEvent = 0, mainPos = 0, soundPos = 0;
std::vector<Item> items;
String menuTitle;
bool menuDirty = false;

String onOff(bool v) { return v ? L("да", "on") : L("нет", "off"); }

// запоминаем в стике и отправляем в приложение, чтобы панель показывала то же самое
void saveCfg(const char* key, int value) {
  xSemaphoreTake(netMux, portMAX_DELAY);
  String k = String(key) + ":";
  int at = pendingSet.startsWith(k) ? 0 : pendingSet.indexOf("," + k);
  if (at >= 0) {                              // прежнее значение того же ключа больше не нужно
    if (pendingSet[at] == ',') at++;
    int end = pendingSet.indexOf(',', at);
    pendingSet.remove(at, end < 0 ? pendingSet.length() - at : end - at + 1);
    if (pendingSet.endsWith(",")) pendingSet.remove(pendingSet.length() - 1);
  }
  pendingSet += (pendingSet.length() ? "," : "") + k + value;
  xSemaphoreGive(netMux);
  storeConfig();
  netNow = true;
  menuDirty = true;
}

int nextOf(int cur, std::initializer_list<int> list) {   // следующее значение по кругу
  for (int v : list) if (v > cur) return v;
  return *list.begin();
}

void openMenu(MenuPage p, int pos = 0) { menuPage = p; menuPos = pos; menuTop = 0; menuDirty = true; }

void menuBack() {
  switch (menuPage) {
    case MENU_MAIN:    menuPage = MENU_OFF; break;
    case MENU_EVENT:   openMenu(MENU_SOUND, soundPos); break;
    case MENU_SCREENS: openMenu(MENU_SCREEN, 0); break;
    default:           openMenu(MENU_MAIN, mainPos);
  }
}

void buildMenu() {
  items.clear();
  auto add = [](const String& n, const String& v, std::function<void()> f) { items.push_back({n, v, f}); };
  auto toggle = [&](const char* name, bool& var, const char* key) {
    add(name, onOff(var), [&var, key]() { var = !var; saveCfg(key, var); });
  };
  switch (menuPage) {
    case MENU_MAIN:
      menuTitle = L("Меню", "Menu");
      add(L("Экран", "Screen"), ">", []() { mainPos = 0; openMenu(MENU_SCREEN); });
      add(L("Звук и сигналы", "Sound, signals"), ">", []() { mainPos = 1; openMenu(MENU_SOUND); });
      add(L("Нагрузка ПК", "PC load"), ">", []() { mainPos = 2; openMenu(MENU_PC); });
      add("Wi-Fi", ">", []() { mainPos = 3; openMenu(MENU_WIFI); });
      add(L("О стике", "About"), ">", []() { mainPos = 4; openMenu(MENU_ABOUT); });
      add(L("В главное меню", "Back to main menu"), "", []() { menuPage = MENU_OFF; });
      return;
    case MENU_SCREEN:
      menuTitle = L("Экран", "Screen");
      add(L("Какие экраны", "Screens"), ">", []() { openMenu(MENU_SCREENS); });
      add(L("Лимиты", "Limits"), (const char*[]){"Claude", "ChatGPT", L("оба", "both")}[cfgShow], []() { cfgShow = (cfgShow + 1) % 3; saveCfg("show", cfgShow); });
      if (cfgShow == 2) {                        // чей лимит у Пипа и на графике, когда показываем оба
        static const auto who = [](int v) { return String((const char*[]){"Claude", "ChatGPT", L("оба", "both")}[v]); };
        add(L("Работа", "Work"), who(cfgWorkSvc), []() { cfgWorkSvc = (cfgWorkSvc + 1) % 3; saveCfg("work_svc", cfgWorkSvc); });
        add(L("У Пипа", "Pip shows"), who(cfgPipSvc), []() { cfgPipSvc = (cfgPipSvc + 1) % 3; saveCfg("pip_svc", cfgPipSvc); });
        add(L("На графике", "Graph shows"), who(cfgGraphSvc), []() { cfgGraphSvc = (cfgGraphSvc + 1) % 3; saveCfg("graph_svc", cfgGraphSvc); });
      }
      add(L("Пип", "Pip"), (const char*[]){L("Классика", "Classic"), L("Семечка", "Seed"), L("Колесо", "Wheel"), L("Банка", "Jar")}[cfgPip], []() {
        cfgPip = (cfgPip + 1) % 4; saveCfg("pip_set", cfgPip); });
      add(L("Яркость", "Brightness"), String(cfgBri * 100 / 255) + "%", []() {
        cfgBri = nextOf(cfgBri, {26, 64, 90, 128, 191, 255}); M5.Display.setBrightness(cfgBri); saveCfg("bright", cfgBri); });
      add(L("Притухает", "Dims after"), cfgDim ? String(cfgDim) + L(" с", " s") : String(L("никогда", "never")), []() {
        cfgDim = nextOf(cfgDim, {0, 15, 45, 120, 600}); saveCfg("dim_after", cfgDim); });
      toggle(L("ПК не гаснет", "PC never dims"), cfgAwake, "pc_awake");
      toggle(L("Взяли в руки", "Wake on lift"), cfgMotion, "motion_wake");
      add(L("Перевернуть", "Flip"), "", []() {
        flipped = !flipped; prefs.putBool("flip", flipped); M5.Display.setRotation(flipped ? 3 : 1); });
      add(L("Кнопки наоборот", "Swap buttons"), onOff(swapSides), []() { swapSides = !swapSides; prefs.putBool("swap", swapSides); menuDirty = true; });
      add(L("Без компьютера", "PC is off"), cfgClock ? L("часы", "clock") : L("выкл", "off"), []() {
        cfgClock = !cfgClock; saveCfg("offline", cfgClock); });
      add(L("Язык", "Language"), cfgRu ? "RU" : "EN", []() { cfgRu = !cfgRu; saveCfg("lang", !cfgRu); });
      break;
    case MENU_SCREENS:
      menuTitle = L("Экраны", "Screens");
      for (int i = 0; i < STYLES; i++)
        add(STYLE_NAMES[i], onOff(cfgScreens >> i & 1), [i]() {
          if (cfgScreens ^ (1 << i)) { cfgScreens ^= 1 << i; saveCfg("screens", cfgScreens); } });   // хотя бы один остаётся
      break;
    case MENU_SOUND:
      menuTitle = L("Звук и сигналы", "Sound, signals");
      add(L("Нужен ответ", "Answer needed"), ">", []() { soundPos = 0; menuEvent = EV_WAIT; openMenu(MENU_EVENT); });
      add(L("Claude закончил", "Claude is done"), ">", []() { soundPos = 1; menuEvent = EV_DONE; openMenu(MENU_EVENT); });
      add(L("Работа в фоне", "Background"), ">", []() { soundPos = 2; menuEvent = EV_BG; openMenu(MENU_EVENT); });
      add(L("Лимит", "Limit"), ">", []() { soundPos = 3; menuEvent = EV_LIMIT; openMenu(MENU_EVENT); });
      add(L("Окно Windows", "Windows prompt"), ">", []() { soundPos = 4; menuEvent = EV_UAC; openMenu(MENU_EVENT); });
      add(L("Громкость", "Volume"), cfgVol ? String(cfgVol * 100 / 255) + "%" : String(L("без звука", "mute")), []() {
        int v = nextOf(cfgVol, {0, 40, 80, 130, 190, 255});
        cfgVol = v;
        if (v) saveCfg("volume", v);          // «без звука» — отдельный выключатель, громкость при нём не теряется
        saveCfg("sound", v > 0);
        playSound(1, 60); });
      toggle(L("Я у компьютера", "I'm at the PC"), cfgHere, "stop_when_here");
      break;
    case MENU_EVENT: {
      Signal& s = sig[menuEvent];
      static String key;
      auto set = [](const char* field, int v) { key = String(EV_KEY[menuEvent]) + "_" + field; saveCfg(key.c_str(), v); };
      menuTitle = menuEvent == EV_WAIT ? L("Нужен ответ", "Answer needed") : menuEvent == EV_DONE ? L("Claude закончил", "Claude is done") : menuEvent == EV_BG ? L("Работа в фоне", "Background") : menuEvent == EV_UAC ? L("Окно Windows", "Windows prompt") : L("Лимит", "Limit");
      add(L("Звук", "Sound"), cfgRu ? SOUND_RU[s.sound] : SOUND_EN[s.sound], [&s, set]() {
        s.sound = (s.sound + 1) % SOUNDS; set("sound", s.sound); playSound(s.sound, s.vol); });
      add(L("Громкость", "Volume"), String(s.vol) + "%", [&s, set]() {
        s.vol = nextOf(s.vol, {20, 40, 60, 80, 100}); set("vol", s.vol); playSound(s.sound, s.vol); });
      add(L("Повтор", "Repeat"), s.repeat ? String(s.repeat) + L(" с", " s") : String(L("нет", "off")), [&s, set]() {
        s.repeat = nextOf(s.repeat, {0, 5, 10, 20, 30, 60}); set("repeat", s.repeat); });
      add(L("Включать экран", "Wake screen"), onOff(s.screen), [&s, set]() { s.screen = !s.screen; set("screen", s.screen); });
      add(L("Тихие часы", "Quiet hours"), s.night ? L("звучит", "sound") : L("молчит", "silent"), [&s, set]() { s.night = !s.night; set("night", s.night); });
      if (menuEvent == EV_DONE) add(L("Радуется", "Celebrates"), String(cfgParty) + L(" с", " s"), []() {
        cfgParty = nextOf(cfgParty, {5, 10, 20, 30, 60}); saveCfg("party_sec", cfgParty); });
      add(L("Проверить", "Test"), "", []() { fireSignal(menuEvent, true); });
      break;
    }
    case MENU_PC: {
      menuTitle = L("Нагрузка ПК", "PC load");
      const char* ru[] = {"Видеокарта", "Температура", "Видеопамять", "Процессор", "Память"};
      const char* en[] = {"GPU", "GPU temp", "GPU memory", "CPU", "Memory"};
      for (int i = 0; i < 5; i++)
        add(cfgRu ? ru[i] : en[i], onOff(cfgPc >> i & 1), [i]() {
          if (cfgPc ^ (1 << i)) { cfgPc ^= 1 << i; saveCfg("pc_items", cfgPc); } });
      break;
    }
    case MENU_WIFI:
      menuTitle = "Wi-Fi";
      add(WiFi.status() == WL_CONNECTED ? WiFi.SSID().substring(0, 20) : String(L("нет связи", "offline")), "", []() {});
      add(L("Сменить сеть", "Change network"), "", []() { menuPage = MENU_OFF; setupPortal(); });
      break;
    case MENU_ABOUT:
      menuTitle = L("О стике", "About");
      add("LimitStick", FW, []() {});
      add(L("Заряд", "Battery"), String(batLvl) + "%", []() {});
      add(L("Ответы с кнопок", "Approvals"), onOff(paired), []() {});
      add("IP", WiFi.localIP().toString(), []() {});
      add(L("Выключить", "Power off"), "", []() { shutdown(L("Пока!", "Bye!")); });
      break;
    default: return;
  }
  add(L("Назад", "Back"), "", menuBack);
}

void menuMove(int d) {
  if (items.empty()) return;
  menuPos = (menuPos + d + items.size()) % items.size();
  tone(2600, 12);
}

void menuSelect() {
  tone(3200, 18);
  auto act = items[menuPos].act;              // действие может перестроить список, поэтому копия
  act();
}

void renderMenu() {
  if (menuDirty || items.empty()) {
    menuDirty = false;
    buildMenu();
    menuPos = min(menuPos, (int)items.size() - 1);
  }
  const int ROW = 26, TOP = 29, ROWS = 4;
  menuTop = constrain(menuTop, max(0, menuPos - ROWS + 1), menuPos);
  cv.fillScreen(C_BG);
  cv.setTextSize(1);
  drawPip(20, 15, 0.23f, PIP_CALM, 1);
  drawBattery(236, 4, C_TEXT, C_DIM, false);
  cv.setFont(&FONT_CYR);
  cv.setTextDatum(middle_left);
  cv.setTextColor(C_ACCENT);
  cv.drawString(menuTitle, 40, 14);
  for (int i = 0; i < ROWS && menuTop + i < (int)items.size(); i++) {
    const Item& it = items[menuTop + i];
    bool on = menuTop + i == menuPos;
    int y = TOP + i * ROW;
    if (on) cv.fillRoundRect(4, y, 226, ROW - 1, 7, C_ACCENT);
    cv.setTextDatum(middle_left);
    cv.setTextColor(on ? P_INK : C_TEXT);
    cv.drawString(it.name, 12, y + 12);
    cv.setTextDatum(middle_right);
    cv.setTextColor(on ? P_INK : C_DIM);
    cv.drawString(it.value, 223, y + 12);
  }
  if ((int)items.size() > ROWS) {             // полоса прокрутки
    int h = ROWS * ROW, bh = max(12, h * ROWS / (int)items.size());
    cv.fillRoundRect(234, TOP, 3, h, 1, C_TRACK);
    cv.fillRoundRect(234, TOP + (h - bh) * menuTop / ((int)items.size() - ROWS), 3, bh, 1, C_ACCENT);
  }
}
