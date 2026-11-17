# ИМЦ: БД ЯО — продакшен

Всё в одном репозитории: два веб-приложения и расширение 1С.

| Каталог | Что это | Порт / версия |
|---|---|---|
| `app/` | портал с разделами «Патчи и расширения» и «ШМД» | 5050, `shmd.1-manual.ru` |
| `patches-service/` | учёт расширений: ноды, поиск, архив, установка | 5051, `patches.1-manual.ru` |
| `extension/` | расширение 1С `ИМЦ_ВыгрузкаРасширений` | 1.3.1.1 |
| `artifacts/` | собранный `.cfe` для установки | `ИМЦ_ВыгрузкаРасширений.cfe` |
| `deploy/` | выкладка обоих сервисов, примеры настроек | — |
| `docs/PRODUCTION.md` | пошаговое развёртывание | — |
| `tests/` | тесты портала | 11 тестов |

## Быстрый старт

```bash
# портал
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
APP_USERS='admin:admin:admin' python run_local.py      # http://127.0.0.1:5060

# патчи
cd patches-service
pip install -r requirements.txt
APP_USERS='admin:admin:admin' DATABASE_URL=sqlite:///patches.db \
  python -m flask --app app run --port 5051
```

## Сборка расширения

```bash
cd extension
./build.sh          # dist/ИМЦ_ВыгрузкаРасширений.cfe + проверка модулей
```

Нужен `ibcmd` от платформы 8.3.27:
`PLATFORM_PATH=/opt/1cv8/8.3.27.2342 ./build.sh`.

## Развёртывание в продакшен

Пошагово — [docs/PRODUCTION.md](docs/PRODUCTION.md).
Состав релиза и версии — [RELEASE.md](RELEASE.md).

```bash
sh deploy/redeploy.sh          # портал, 5050
sh deploy/redeploy-patches.sh  # патчи, 5051
```

## Как устроены два сервиса

Общая шара данных отсутствует: у каждого приложения свой порт, домен и база.
Портал читает открытые `/api/overview` и `/api/nodes` сервиса патчей, а вход
общий — за счёт одинакового `SECRET_KEY`, имени cookie и домена
`.1-manual.ru`.
