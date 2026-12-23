// Мелодии и настраиваемые сигналы. Играют по шагам из loop(), поэтому анимация не замирает
#pragma once

struct Note { uint16_t hz, ms; };            // hz = 0 — пауза
const int SOUNDS = 8;
const char* SOUND_EN[SOUNDS] = {"Silent", "Double", "Triple", "Squeak", "Melody", "Bells", "Rise", "Drop"};
const char* SOUND_RU[SOUNDS] = {"Без звука", "Двойной", "Тройной", "Писк Пипа", "Мелодия", "Колокол", "Подъём", "Капля"};
// порядок совпадает с SOUNDS в app/config.py
const Note N_DOUBLE[]  = {{2400, 90}, {0, 70}, {2400, 90}, {0, 0}};
const Note N_TRIPLE[]  = {{2400, 70}, {0, 60}, {2400, 70}, {0, 60}, {2800, 110}, {0, 0}};
const Note N_SQUEAK[]  = {{2500, 25}, {2900, 25}, {3300, 30}, {3000, 25}, {0, 80}, {2600, 25}, {3100, 25}, {3600, 35}, {3200, 25}, {0, 0}};
const Note N_MELODY[]  = {{1319, 260}, {0, 40}, {1568, 260}, {0, 60}, {2093, 110}, {0, 40}, {2637, 170}, {0, 0}};
const Note N_BELLS[]   = {{2093, 180}, {0, 30}, {1760, 180}, {0, 30}, {1397, 320}, {0, 0}};
const Note N_RISE[]    = {{1047, 90}, {1319, 90}, {1568, 90}, {2093, 180}, {0, 0}};
const Note N_DROP[]    = {{2200, 30}, {1500, 60}, {0, 0}};
const Note* const MELODIES[SOUNDS] = {nullptr, N_DOUBLE, N_TRIPLE, N_SQUEAK, N_MELODY, N_BELLS, N_RISE, N_DROP};

enum { EV_WAIT, EV_DONE, EV_LIMIT, EV_UAC, EV_BG, EVENTS };
const char* EV_KEY[EVENTS] = {"wait", "done", "limit", "uac", "bg"};
struct Signal { int sound, vol, screen, repeat, night; };
Signal sig[EVENTS] = {{1, 100, 1, 10, 0}, {4, 100, 1, 0, 0}, {5, 100, 1, 0, 0}, {2, 100, 1, 10, 0}, {7, 100, 1, 0, 0}};

const Note* playing = nullptr;
unsigned long nextNote = 0;

void playSound(int id, int volPct) {
  playing = id > 0 && id < SOUNDS ? MELODIES[id] : nullptr;
  nextNote = 0;
  M5.Speaker.setVolume(constrain(cfgVol * volPct / 100, 0, 255));
}

void soundLoop() {
  if (!playing || (long)(millis() - nextNote) < 0) return;
  if (!playing->ms) { playing = nullptr; M5.Speaker.setVolume(cfgVol); return; }
  if (playing->hz) M5.Speaker.tone(playing->hz, playing->ms);
  nextNote = millis() + playing->ms;
  playing++;
}

// force — проверка из настроек: звучит и в тихие часы
void fireSignal(int ev, bool force = false) {
  if (sig[ev].screen) wakeScreen();
  if (cfgVol > 0 && (force || !cfgQuiet || sig[ev].night)) playSound(sig[ev].sound, sig[ev].vol);
}
