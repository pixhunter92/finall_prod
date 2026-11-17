# -*- coding: utf-8 -*-
"""Проверки модулей, которые не делает сборка ibcmd.

1. Пропавшие процедуры и функции — сравниваем с версией файла в git:
   случайное удаление куска кода иначе всплывёт только в базе.
2. Непарные кавычки — незакрытая строка ломает компиляцию модуля.
"""
import re
import subprocess
import sys
from pathlib import Path

DECL = re.compile(r'^\s*(?:Процедура|Функция)\s+([А-ЯЁA-Za-z_][\w]*)', re.M)


def names(text):
    return set(DECL.findall(text))


def head_version(path):
    try:
        result = subprocess.run(
            ['git', 'show', f'HEAD:{path}'],
            capture_output=True, text=True, check=True,
        )
        return result.stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def quote_problems(path, text):
    """Строки с нечётным числом кавычек, кроме многострочных."""
    problems = []
    lines = text.splitlines()

    for index, line in enumerate(lines):
        code = line.split('//')[0]
        if code.count('"') % 2 == 0:
            continue

        following = lines[index + 1].lstrip() if index + 1 < len(lines) else ''
        if following.startswith('|'):
            continue

        problems.append(index + 1)

    return problems


def main():
    lost_found = []
    quote_found = []

    for path in sorted(Path('src').rglob('*.bsl')):
        current = path.read_text(encoding='utf-8-sig')

        previous = head_version(path.as_posix())
        if previous is not None:
            lost = names(previous) - names(current)
            if lost:
                lost_found.append((path.as_posix(), sorted(lost)))

        for line in quote_problems(path, current):
            quote_found.append(f'{path.as_posix()}:{line}')

    if not lost_found and not quote_found:
        print('Проверка модулей: замечаний нет')
        return 0

    print('Проверка модулей: есть замечания')

    for path, lost in lost_found:
        print(f'  {path}: пропали процедуры')
        for name in lost:
            print(f'    - {name}')

    for place in quote_found:
        print(f'  {place}: непарная кавычка')

    return 1


if __name__ == '__main__':
    sys.exit(main())
