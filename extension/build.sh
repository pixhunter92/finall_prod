#!/bin/sh
# Сборка расширения ИМЦ_ВыгрузкаРасширений в файл .cfe и проверка метаданных.
#
# Использование:
#   ./build.sh
#   PLATFORM_PATH=/opt/1cv8/8.3.27.2342 ./build.sh
#
# Сборка выполняется утилитой ibcmd и не требует запуска конфигуратора.

set -eu

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

PLATFORM="${PLATFORM_PATH:-/opt/1cv8/8.3.27.2342}"
IBCMD="$PLATFORM/ibcmd"

EXT_NAME="ИМЦ_ВыгрузкаРасширений"
EXT_PREFIX="ИМЦ_ВР_"

SRC="$SCRIPT_DIR/src"
DIST="$SCRIPT_DIR/dist"
WORK="$SCRIPT_DIR/.build"
CFE="$DIST/$EXT_NAME.cfe"

if [ ! -x "$IBCMD" ]; then
	echo "Не найден ibcmd: $IBCMD" >&2
	echo "Укажите каталог платформы: PLATFORM_PATH=<каталог> ./build.sh" >&2
	exit 1
fi

if [ ! -f "$SRC/Configuration.xml" ]; then
	echo "Не найдены исходники расширения: $SRC/Configuration.xml" >&2
	exit 1
fi

rm -rf "$WORK"
mkdir -p "$WORK" "$DIST"

echo "1/3 Создание служебной информационной базы..."
"$IBCMD" infobase create --data="$WORK/ib" >/dev/null

echo "2/3 Сборка $CFE ..."
"$IBCMD" config import --data="$WORK/ib" --out="$CFE" "$SRC"

echo "3/3 Проверка метаданных расширения..."
"$IBCMD" extension create --name="$EXT_NAME" --name-prefix="$EXT_PREFIX" --purpose=add-on --data="$WORK/ib" >/dev/null
"$IBCMD" config load --extension="$EXT_NAME" --data="$WORK/ib" "$CFE" >/dev/null
"$IBCMD" config check --extension="$EXT_NAME" --data="$WORK/ib"

echo
echo "Проверка пропавших процедур..."
python3 tools/check_modules.py || echo "ВНИМАНИЕ: проверьте список выше"

echo
echo "Готово: $CFE"
ls -l "$CFE"
