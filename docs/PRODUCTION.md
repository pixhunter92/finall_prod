# Развёртывание в продакшен

Три сервиса на одной машине, все из этого репозитория.

| Сервис | Порт | Домен | Каталог | База |
|---|---|---|---|---|
| Портал (Патчи, ПФ, ШМД) | 5050 | `shmd.1-manual.ru` | `~/srv/shmd-templates` | `instance/shmd.db` |
| Патчи и расширения | 5051 | `patches.1-manual.ru` | `~/srv/patches-service` | `~/srv/1cpatches/instance/extensions_nodes.db` |
| Вики (не в репозитории) | 8000 | `1-manual.ru`, `www.1-manual.ru` | `~/srv/...` | — |

Портал и сервис патчей проксируют друг друга, поэтому расширению 1С
достаточно одного адреса — любого из двух.

## 0. Что нужно на машине

- Python 3.9+ (`python3`);
- для сборки расширения — платформа 1С 8.3.27 с `ibcmd`;
- для внешнего доступа — `cloudflared` (Homebrew);
- для облачных копий — Яндекс.Диск (необязательно).

Базы SQLite создаются сами при первом старте.

## 1. Настройки

```bash
mkdir -p ~/srv/shmd-templates ~/srv/patches-service
cp deploy/env/portal.env.example  ~/srv/shmd-templates/.env
cp deploy/env/patches.env.example ~/srv/patches-service/.env
chmod 600 ~/srv/shmd-templates/.env ~/srv/patches-service/.env
```

Обязательно в обоих файлах:

- `SECRET_KEY` — **одинаковый**, иначе общий вход не работает;
- `APP_USERS` — логин, пароль и роль администратора.

Примеры содержат пути этого хоста (`/Users/pixelhunter/...`) — на другой
машине их нужно заменить.

## 2. Выкладка

```bash
sh deploy/install-agents.sh     # один раз: агенты launchd
sh deploy/redeploy.sh           # портал и ШМД
sh deploy/redeploy-patches.sh   # патчи и расширения
```

Скрипты копируют код, создают venv, ставят зависимости, перезапускают
агент и проверяют `/health`. Данные не копируются: база и файлы остаются
на месте. Если launchd отвечает ошибкой, скрипт делает несколько попыток,
затем полную перезагрузку агента, а в случае неудачи печатает команду для
ручного запуска.

## 3. Агенты launchd

| Файл | Метка | Что запускает |
|---|---|---|
| `ru.shmd-templates.app.plist` | `ru.shmd-templates.app` | портал, 5050 |
| `ru.patches-service.app.plist` | `ru.patches-service.app` | патчи, 5051 |
| `ru.shmd-templates.backup.plist` | `ru.shmd-templates.backup` | копия базы, 03:45 |
| `ru.1cpatches.tunnel.plist` | `ru.1cpatches.tunnel` | туннель Cloudflare |

Перезапуск одного сервиса:

```bash
launchctl kickstart -k gui/$(id -u)/ru.shmd-templates.app
```

Логи: `/tmp/shmd-templates.log`, `/tmp/patches-service.log`,
`/tmp/shmd-backup.log`, `/tmp/1cpatches-tunnel.log`.

## 4. Туннель и DNS

`~/.cloudflared/config.yml`:

```yaml
ingress:
  - hostname: patches.1-manual.ru
    service: http://127.0.0.1:5051
  - hostname: shmd.1-manual.ru
    service: http://127.0.0.1:5050
  - hostname: 1-manual.ru
    service: http://127.0.0.1:8000
  - hostname: www.1-manual.ru
    service: http://127.0.0.1:8000
  - service: http_status:404
```

Записи DNS создаются через `cloudflared tunnel route dns`.

## 5. Общий вход

Работает, когда на обоих сервисах совпадают:

- `SECRET_KEY`;
- `SESSION_COOKIE_NAME=portal_session`;
- `SESSION_COOKIE_DOMAIN=.1-manual.ru` — чтобы cookie уходила на оба поддомена.

При локальной проверке по `127.0.0.1` строку `SESSION_COOKIE_DOMAIN`
нужно убрать: с ней браузер не примет cookie для этого хоста.

## 6. Резервные копии

Ежедневно в 03:45 агент `ru.shmd-templates.backup` делает копию базы
и зеркалит файлы шаблонов:

```bash
sh deploy/backup.sh
```

- копии базы: `~/srv/backups/shmd_<дата>.db`, хранятся 14 штук;
- копия в Яндекс.Диске: `~/Yandex.Disk.localized/shmd-backups`;
- файлы шаблонов и обработок — в `shmd-backups/templates` без удаления.

Отдельно, перед удалением ноды, приложение снимает базу в
`instance/snapshots/shmd_node_delete_<дата>.db` (последние 20).

## 7. Проверка после выкладки

```bash
curl -s http://127.0.0.1:5050/health                    # портал
curl -s http://127.0.0.1:5051/health                    # патчи
curl -s http://127.0.0.1:5050/api/nodes | head -c 200   # прокси в патчи
curl -s http://127.0.0.1:5051/api/templates/nodes       # прокси в портал
python -m pytest tests -q                               # тесты портала
```

Ожидаемо: оба `"status":"ok"`, прокси отвечают, на главной три раздела
со счётчиками.

## 8. Расширение 1С

Исходники — в `extension/`, собранный файл — `artifacts/`,
версия **1.5.1.0**.

```bash
cd extension
PLATFORM_PATH=/opt/1cv8/8.3.27.2342 ./build.sh
```

В базе:

1. Установить `ИМЦ_ВыгрузкаРасширений.cfe`, обновить конфигурацию, перезапустить.
2. Раздел «ИМЦ:Патч» → «ИМЦ: Настройки подключения»: адрес портала
   (например `http://127.0.0.1:5050`), пользователь, пароль, имя ноды.
3. «Проверить подключение» — нода создаётся на сайте.
4. Три кнопки: «Отправить расширения», «Отправить ШМД», «Отправить обработки».

База в модели сервиса с областями обрабатывается автоматически: ШМД и
обработки собираются по каждой области, расширения — на базу целиком.
