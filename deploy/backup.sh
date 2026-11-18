#!/bin/sh
# Ежедневный бэкап базы портала и файлов шаблонов.
#
# sqlite3 .backup делает консистентную копию при работающем приложении.
# Копии ротируются: локально KEEP штук, в Яндекс.Диске CLOUD_KEEP штук.
# Файлы шаблонов и обработок зеркалятся без удаления: если файл убрали
# из приложения, копия останется в облаке.
set -eu

SRC="${SRC:-$HOME/srv/shmd-templates/instance/shmd.db}"
DST="${DST:-$HOME/srv/backups}"
KEEP="${KEEP:-14}"
CLOUD="${CLOUD:-$HOME/Yandex.Disk.localized/shmd-backups}"
CLOUD_KEEP="${CLOUD_KEEP:-14}"
TEMPLATES="${TEMPLATES:-$HOME/srv/shmd-templates/instance/templates}"

if [ ! -f "$SRC" ]; then
	echo "База не найдена: $SRC" >&2
	exit 1
fi

mkdir -p "$DST"
STAMP="$(date +%Y%m%d_%H%M%S)"
TARGET="$DST/shmd_$STAMP.db"

sqlite3 "$SRC" ".backup '$TARGET'"
echo "Бэкап готов: $TARGET ($(du -h "$TARGET" | cut -f1))"

# Ротация: оставляем только последние KEEP файлов
ls -1t "$DST"/shmd_*.db 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do
	rm -f "$old"
	echo "Удалён старый бэкап: $(basename "$old")"
done

if [ -d "$(dirname "$CLOUD")" ]; then
	mkdir -p "$CLOUD"
	cp -p "$TARGET" "$CLOUD/"
	echo "Копия в Яндекс.Диск: $CLOUD/$(basename "$TARGET")"

	ls -1t "$CLOUD"/shmd_*.db 2>/dev/null | tail -n +$((CLOUD_KEEP + 1)) | while read -r old; do
		rm -f "$old"
		echo "Удалён старый облачный бэкап: $(basename "$old")"
	done

	if [ -d "$TEMPLATES" ]; then
		mkdir -p "$CLOUD/templates"
		rsync -a "$TEMPLATES/" "$CLOUD/templates/"
		echo "Файлы шаблонов синхронизированы: $CLOUD/templates"
	fi
else
	echo "Каталог Яндекс.Диска не найден ($CLOUD) — копия только локальная" >&2
fi
