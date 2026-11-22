#!/bin/sh
# Ставит launchd-агенты из deploy/launchd в ~/Library/LaunchAgents.
#
# Нужен один раз на новой машине: дальше выкладка сама перезапускает
# агенты через deploy/redeploy.sh и deploy/redeploy-patches.sh.
set -eu

SRC="$(cd "$(dirname "$0")" && pwd)/launchd"
DST="$HOME/Library/LaunchAgents"
GUI="gui/$(id -u)"

mkdir -p "$DST"

install_agent() {
	label="$1"
	plist="$SRC/$label.plist"

	if [ ! -f "$plist" ]; then
		echo "Нет файла $plist" >&2
		return 1
	fi

	cp -p "$plist" "$DST/$label.plist"
	launchctl bootout "$GUI/$label" 2>/dev/null || true
	sleep 1

	for delay in 1 2 3 5; do
		if launchctl print "$GUI/$label" >/dev/null 2>&1; then
			break
		fi
		launchctl bootstrap "$GUI" "$DST/$label.plist" 2>/dev/null || true
		sleep "$delay"
	done

	if launchctl print "$GUI/$label" >/dev/null 2>&1; then
		echo "Агент $label установлен"
	else
		echo "Агент $label не встал: launchctl bootstrap $GUI $DST/$label.plist" >&2
		return 1
	fi
}

install_agent ru.shmd-templates.app
install_agent ru.patches-service.app
install_agent ru.shmd-templates.backup

# туннель ставим, только если установлен cloudflared
if [ -x /opt/homebrew/bin/cloudflared ] || [ -x /usr/local/bin/cloudflared ]; then
	install_agent ru.1cpatches.tunnel
else
	echo "cloudflared не найден — агент туннеля пропущен"
fi

echo "Готово. Проверка: launchctl list | grep -E 'shmd-templates|patches-service'"
