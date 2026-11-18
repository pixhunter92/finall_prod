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
LOG="${LOG:-/tmp/shmd-templates.log}"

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
sleep 2

# launchd периодически отвечает "Input/output error" сразу после выгрузки:
# пробуем несколько раз с растущими паузами, затем перезагружаем полностью.
load_agent() {
	for delay in 1 2 3 5 8; do
		if launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; then
			launchctl kickstart -k "gui/$(id -u)/$LABEL" 2>/dev/null || true
			return 0
		fi
		launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/$LABEL.plist" 2>/dev/null || true
		sleep "$delay"
	done

	echo "  агент не встал с первых попыток — полная перезагрузка" >&2
	launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
	sleep 3
	launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/$LABEL.plist" 2>/dev/null || true
	sleep 3

	launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1
}

if ! load_agent; then
	echo "Не удалось загрузить агент $LABEL. Запустите вручную:" >&2
	echo "  launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/$LABEL.plist" >&2
	echo "Лог: $LOG" >&2
	exit 1
fi

echo "4/4 Ожидание ответа ..."
for _ in $(seq 1 60); do
	BODY=$(curl -s -m 3 "http://127.0.0.1:$PORT/health" || true)
	AFTER=$(printf '%s' "$BODY" | sed -n 's/.*"started":"\([^"]*\)".*/\1/p')
	if [ -n "$AFTER" ]; then
		echo "Сервис отвечает: $AFTER"
		[ "$AFTER" = "$BEFORE" ] && echo "Внимание: метка запуска не изменилась"

		# агент мог не загрузиться, хотя порт отвечает старым процессом
		if ! launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; then
			echo "Внимание: порт $PORT отвечает, но агент $LABEL не загружен" >&2
			exit 1
		fi
		exit 0
	fi
	sleep 1
done

echo "Сервис не ответил за 60 секунд. Смотрите $LOG" >&2
exit 1
