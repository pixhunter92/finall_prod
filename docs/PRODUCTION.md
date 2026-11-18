# Развёртывание в продакшен

Два сервиса из одного репозитория, у каждого свой порт, домен и база.

| Сервис | Порт | Домен | Каталог | База |
|---|---|---|---|---|
| Портал и ШМД | 5050 | `shmd.1-manual.ru` | `~/srv/shmd-templates` | `instance/shmd.db` |
| Патчи и расширения | 5051 | `patches.1-manual.ru` | `~/srv/patches-service` | `~/srv/1cpatches/instance/extensions_nodes.db` |

Вики занимает 8000 и домены `1-manual.ru`, `www.1-manual.ru` — её не трогаем.

## 1. Настройки

Скопировать примеры и заполнить:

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
sh deploy/redeploy.sh           # портал и ШМД
sh deploy/redeploy-patches.sh   # патчи и расширения
```

Скрипты копируют код, ставят зависимости, перезапускают launchd-агент и
проверяют `/health`. Данные не копируются: база и файлы патчей остаются
на месте.

## 3. Агенты launchd

| Файл | Метка | Порт |
|---|---|---|
| `ru.shmd-templates.app.plist` | портал | 5050 |
| `ru.patches-service.app.plist` | патчи | 5051 |
| `ru.1cpatches.tunnel.plist` | туннель Cloudflare | — |

Перезапуск одного сервиса:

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

Записи DNS уже созданы через `cloudflared tunnel route dns`.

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
Удаление ноды уносит её файлы, поэтому снимок — единственный способ
откатить случайное удаление.

Готовые plist лежат в `deploy/launchd/`.

## 7. Проверка после выкладки

```bash
curl -s http://127.0.0.1:5050/health    # портал
curl -s http://127.0.0.1:5051/health    # патчи
curl -s http://127.0.0.1:5050/patches | head -1
```

Ожидаемо: оба `"status":"ok"`, на портале видны два раздела со счётчиками.

## 7. Расширение 1С

Отдельный репозиторий `1cpatches-extension`, версия **1.3.1.1**:

```
ИМЦ_ВыгрузкаРасширений_1.3.1.1.cfe
```

Содержит оба обмена в одном разделе «ИМЦ:Патч»: расширения и шаблоны ШМД.
В базе заполняются две формы настроек — для патчей и для ШМД.
