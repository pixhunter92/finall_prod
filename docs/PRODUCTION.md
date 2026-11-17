# Развёртывание в продакшен

Один репозиторий, два сервиса. У каждого свой порт, домен и база.

| Сервис | Порт | Домен | Каталог | База |
|---|---|---|---|---|
| Портал и ШМД | 5050 | `shmd.1-manual.ru` | `~/srv/shmd-templates` | `instance/shmd.db` |
| Патчи и расширения | 5051 | `patches.1-manual.ru` | `~/srv/patches-service` | `~/srv/1cpatches/instance/extensions_nodes.db` |

Вики занимает 8000 и домены `1-manual.ru`, `www.1-manual.ru`.

## 1. Настройки

```bash
cp deploy/env/portal.env.example  ~/srv/shmd-templates/.env
cp deploy/env/patches.env.example ~/srv/patches-service/.env
chmod 600 ~/srv/shmd-templates/.env ~/srv/patches-service/.env
```

Обязательно в обоих файлах:

- `SECRET_KEY` — **одинаковый**, иначе общий вход не работает;
- `APP_USERS` — логин, пароль и роль администратора.

## 2. Выкладка

```bash
sh deploy/redeploy.sh           # портал и ШМД, порт 5050
sh deploy/redeploy-patches.sh   # патчи и расширения, порт 5051
```

Скрипты копируют код, ставят зависимости, перезапускают launchd-агент
и ждут ответа `/health`. Данные не копируются.

## 3. Агенты launchd

| Файл | Метка | Порт |
|---|---|---|
| `ru.shmd-templates.app.plist` | портал | 5050 |
| `ru.patches-service.app.plist` | патчи | 5051 |
| `ru.1cpatches.tunnel.plist` | туннель Cloudflare | — |

```bash
launchctl kickstart -k gui/$(id -u)/ru.shmd-templates.app
```

Логи: `/tmp/shmd-templates.log`, `/tmp/patches-service.log`,
`/tmp/1cpatches-tunnel.log`.

## 4. Туннель и DNS

`~/.cloudflared/config.yml`:

```yaml
ingress:
  - hostname: patches.1-manual.ru
    service: http://127.0.0.1:5051
  - hostname: 1-manual.ru
    service: http://127.0.0.1:8000
  - hostname: www.1-manual.ru
    service: http://127.0.0.1:8000
  - hostname: shmd.1-manual.ru
    service: http://127.0.0.1:5050
  - service: http_status:404
```

## 5. Общий вход

Совпадать должны:

- `SECRET_KEY`;
- `SESSION_COOKIE_NAME=portal_session`;
- `SESSION_COOKIE_DOMAIN=.1-manual.ru`.

При проверке по `127.0.0.1` строку `SESSION_COOKIE_DOMAIN` нужно убрать.

## 6. Проверка

```bash
curl -s http://127.0.0.1:5050/health
curl -s http://127.0.0.1:5051/health
```

Ожидаемо: оба `"status":"ok"`.

## 7. Расширение 1С

Готовый файл — `artifacts/ИМЦ_ВыгрузкаРасширений.cfe` (версия 1.3.1.1).
Пересобрать при необходимости:

```bash
cd extension
PLATFORM_PATH=/opt/1cv8/8.3.27.2342 ./build.sh
```

Установка: Конфигуратор → Расширения конфигурации → добавить из файла →
F7 → перезапуск. В базе заполняются две формы настроек: для патчей
и для ШМД.
