#!/bin/sh
# Обновление сервиса на этой машине: код из репозитория → ~/srv/shmd-templates.
#
# Использование:
#   sh deploy/redeploy.sh
#
# Скрипт копирует файлы, ставит зависимости и перезапускает launchd-агент,
# затем ждёт, пока /health отдаст новую метку запуска.
set -eu

SRC="$(cd "$(dirname "$0")/.." && pwd)"
DST="${DEPLOY_DIR:-$HOME/srv/shmd-templates}"
LABEL="ru.shmd-templates.app"
PORT="${PORT:-5050}"

echo "1/4 Копирование в $DST ..."
mkdir -p "$DST/instance"
rsync -a --delete \
	--exclude '.git' --exclude '.venv' --exclude 'instance' --exclude '.env' \
	--exclude '__pycache__' --exclude '.pytest_cache' \
	--exclude '1c/dist' --exclude '1c/.build' \
	"$SRC/" "$DST/"

echo "2/4 Зависимости ..."
if [ ! -x "$DST/.venv/bin/pip" ]; then
	python3 -m venv "$DST/.venv"
fi
"$DST/.venv/bin/pip" install -q -r "$DST/requirements.txt"

echo "3/4 Перезапуск агента $LABEL ..."
BEFORE=$(curl -s -m 3 "http://127.0.0.1:$PORT/health" | sed -n 's/.*"started":"\([^"]*\)".*/\1/p' || true)

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
sleep 1
# bootstrap иногда отвечает I/O error, если агент ещё не до конца выгружен
# bootstrap иногда отвечает I/O error сразу после выгрузки — пробуем ещё
for _ in 1 2 3; do
	if launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; then
		launchctl kickstart -k "gui/$(id -u)/$LABEL" 2>/dev/null || true
		break
	fi
	launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/$LABEL.plist" 2>/dev/null || true
	sleep 2
done

if ! launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; then
	echo "Не удалось загрузить агент $LABEL" >&2
	exit 1
fi

echo "4/4 Ожидание ответа ..."
for _ in $(seq 1 40); do
	BODY=$(curl -s -m 3 "http://127.0.0.1:$PORT/health" || true)
	AFTER=$(printf '%s' "$BODY" | sed -n 's/.*"started":"\([^"]*\)".*/\1/p')
	if [ -n "$AFTER" ]; then
		echo "Сервис отвечает: $AFTER"
		[ "$AFTER" = "$BEFORE" ] && echo "Внимание: метка запуска не изменилась"
		exit 0
	fi
	sleep 1
done

echo "Сервис не ответил за 40 секунд. Смотрите /tmp/shmd-templates.log" >&2
exit 1
