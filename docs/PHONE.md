# Phone page

[Русская версия](#страница-для-телефона)

The page shows the 5-hour and weekly limits, the time to reset and what Claude Code is doing. It is view only and off by default.

## Turn it on

1. On the computer open the LimitStick dashboard, then **Settings → Phone**, and tick **Page for your phone**. A QR code and a link appear.
2. Connect the phone to the same Wi-Fi network as the computer.
3. Point the phone camera at the code and open the link.

The link works like a password: do not share it or the QR code. **New link** replaces it, and the old one stops working at once. The page uses plain HTTP, so the browser may mark it as not secure. Use it only on networks you trust.

## Add it to the home screen

- **iPhone, Safari:** open the page, tap **Share** (it may be inside the **•••** menu), then **Add to Home Screen → Add**.
- **Android, Chrome:** open the page, tap **⋮**, then **Add to home screen** and confirm.

After you use **New link**, or if the computer's address changes, delete the old icon, scan the code and add the page again.

## What the messages mean

| Message | Meaning and what to do |
|---|---|
| Loading data… | The page is asking the computer for data. |
| Can't reach the computer | The computer does not answer. See the next section. |
| LimitStick returned an error | If it stays for more than a minute, restart LimitStick. |
| This link is no longer valid | The link was replaced. Scan the new code. |
| The address has no access key | The address was opened without its last part, after `#`. Scan the code. |
| The phone page is turned off | Tick **Page for your phone** again. The same link will work. |
| Available on the home network only | LimitStick refused the request as coming from outside the home network. Check the Wi-Fi, then scan the code again. |
| No limit data yet | LimitStick has not received the limits. If a reason is shown, start with it. |
| Couldn't update the limits | The last known numbers are shown, with the reason, for example an expired session key. |
| Limits haven't been updated for a while | The data is more than 15 minutes old. It updates when you use Claude Code on the computer. |

**Check now** repeats the request at once. **DEMO** means LimitStick is running with sample data.

## If the page does not open

1. **Same network.** Turn off mobile data on the phone for the test. Do not use a guest Wi-Fi network: it is usually separated from the main one.
2. **Computer awake.** It must be on and not asleep, with LimitStick running.
3. **Address changed.** Reload the dashboard and scan the code again. If this happens often, reserve an address for the computer in the router's DHCP settings.
4. **Windows Firewall.** On Windows 11:
   1. Open **Settings → Network & internet → Wi-Fi → (your network) properties**, or **Ethernet** for a cable. Look at **Network profile type**. For your home network choose **Private network**.
   2. Open **Windows Security → Firewall & network protection → Allow an app through firewall**.
   3. Press **Change settings**. Find LimitStick, tick the box on the left of its name and the box in the column for your network type: **Private** or **Public**.
   4. If it is not listed, press **Allow another app → Browse** and choose `%LOCALAPPDATA%\Programs\LimitStick\LimitStick.exe`. If you run LimitStick from source, allow the Python that runs it.
   5. Press **OK** and reload the page on the phone.
5. **VPN.** Turn it off on the phone and the computer, reload the dashboard and scan the code again. If that helps, look for a setting that allows local network access in the VPN app.
6. **Router.** Devices may be blocked from seeing each other. Look for **AP isolation**, **client isolation** or **wireless isolation** in the router settings and turn it off for your home network.

If the dashboard says that the computer isn't connected to a home network, connect it by Wi-Fi or cable and press **Try again**.

---

# Страница для телефона

Страница показывает пятичасовой и недельный лимиты, время до сброса и чем занят Claude Code. Она только для просмотра и по умолчанию выключена.

## Как включить

1. На компьютере откройте панель LimitStick, затем **«Настройки» → «Телефон»** и поставьте галочку **«Страница для телефона»**. Появятся QR-код и ссылка.
2. Подключите телефон к той же сети Wi-Fi, что и компьютер.
3. Наведите камеру телефона на код и откройте ссылку.

Ссылка работает как пароль: никому не передавайте ни её, ни QR-код. Кнопка **«Сменить ссылку»** создаёт новую, а старая сразу перестаёт работать. Страница открывается по обычному HTTP, поэтому браузер может назвать её небезопасной. Пользуйтесь ею только в сетях, которым доверяете.

## Как добавить на главный экран

- **iPhone, Safari:** откройте страницу, нажмите **«Поделиться»** (кнопка может быть в меню **•••**), затем **«На экран „Домой“» → «Добавить»**.
- **Android, Chrome:** откройте страницу, нажмите **⋮**, затем **«Добавить на главный экран»** и подтвердите.

Если вы сменили ссылку или у компьютера изменился адрес, удалите старый значок, отсканируйте код и добавьте страницу заново.

## Что означают сообщения

| Сообщение | Что это значит и что делать |
|---|---|
| Загружаю данные… | Страница запрашивает данные у компьютера. |
| Нет связи с компьютером | Компьютер не отвечает. Смотрите следующий раздел. |
| LimitStick ответил ошибкой | Если сообщение не исчезло за минуту, перезапустите LimitStick. |
| Ссылка больше не действует | Ссылку сменили. Отсканируйте новый код. |
| В адресе нет ключа доступа | Адрес открыт без последней части, после `#`. Отсканируйте код. |
| Страница для телефона выключена | Снова поставьте галочку «Страница для телефона». Ссылка останется прежней. |
| Доступ только из домашней сети | LimitStick отклонил запрос: он пришёл не из домашней сети. Проверьте Wi-Fi, затем отсканируйте код заново. |
| Данных о лимитах пока нет | LimitStick ещё не получил лимиты. Если указана причина, начните с неё. |
| Не удалось обновить лимиты | Показаны последние известные числа и причина, например устаревший session key. |
| Лимиты давно не обновлялись | Данным больше 15 минут. Они обновятся, когда вы поработаете в Claude Code на компьютере. |

Кнопка **«Проверить сейчас»** сразу повторяет запрос. Метка **DEMO** означает, что LimitStick запущен с примером данных.

## Если страница не открывается

1. **Одна сеть.** На время проверки отключите на телефоне мобильный интернет. Не используйте гостевую сеть Wi-Fi: обычно она отделена от основной.
2. **Компьютер не спит.** Он должен быть включён, а LimitStick запущен.
3. **Изменился адрес.** Обновите панель и отсканируйте код заново. Если это повторяется часто, закрепите за компьютером адрес в настройках DHCP роутера.
4. **Брандмауэр Windows.** В Windows 11:
   1. Откройте **«Параметры» → «Сеть и Интернет» → «Wi-Fi» → свойства вашей сети**, а для кабеля **«Ethernet»**. Посмотрите **«Тип сетевого профиля»**. Для домашней сети выберите **«Частная сеть»**.
   2. Откройте **«Безопасность Windows» → «Брандмауэр и защита сети» → «Разрешить работу с приложением через брандмауэр»**.
   3. Нажмите **«Изменить параметры»**. Найдите LimitStick, поставьте галочку слева от названия и в столбце своего типа сети: **«Частная»** или **«Публичная»** (общедоступная).
   4. Если его нет в списке, нажмите **«Разрешить другое приложение» → «Обзор»** и выберите `%LOCALAPPDATA%\Programs\LimitStick\LimitStick.exe`. Если вы запускаете LimitStick из исходного кода, разрешите Python, который его выполняет.
   5. Нажмите **«ОК»** и обновите страницу на телефоне.
5. **VPN.** Отключите его на телефоне и компьютере, обновите панель и отсканируйте код заново. Если помогло, поищите в приложении VPN разрешение на доступ к локальной сети.
6. **Роутер.** Он может не давать устройствам видеть друг друга. Найдите в его настройках **«Изоляция клиентов»**, **«Изоляция точки доступа»** или **AP isolation** и отключите для домашней сети.

Если панель пишет, что компьютер не подключён к домашней сети, подключите его к Wi-Fi или кабелем и нажмите **«Повторить»**.
