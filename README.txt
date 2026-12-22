Индикатор лимита Claude на M5StickC Plus2

1. Компьютер
   - Открой start.bat в Блокноте (правый клик -> Изменить).
   - Вставь значение куки sessionKey вместо PASTE_SESSIONKEY_HERE:
     claude.ai в браузере -> F12 -> Application -> Cookies -> https://claude.ai -> sessionKey.
   - Сохрани и запусти start.bat двойным кликом. Окно не закрывай.
   - Если Windows спросит про брандмауэр — разреши доступ в частной сети.

2. Скетч
   - Открой claude_limit_m5stickc_plus2\claude_limit_m5stickc_plus2.ino в Arduino IDE.
   - Впиши WIFI_SSID и WIFI_PASS. IP компьютера не нужен: стик находит его сам.

3. Arduino IDE (один раз)
   - File -> Preferences -> Additional boards manager URLs:
     https://static-cdn.m5stack.com/resource/arduino/package_m5stack_index.json
   - Boards Manager: установить "M5Stack".
   - Library Manager: установить "M5Unified" и "ArduinoJson".
   - Tools -> Board -> M5Stack -> M5StickCPlus2, выбрать COM-порт.
   - Upload.

Кука sessionKey = доступ к аккаунту. Никому не отправляй этот start.bat после того, как вставил её.
Компьютер и Stick должны быть в одной Wi-Fi сети (2.4 ГГц).
