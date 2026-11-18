# -*- coding: utf-8 -*-
"""Хранение файлов шаблонов на диске.

Раскладка: <нода>/<ГГГГ-ММ-ДД>/<имя>_<хеш8>.<ext>. Дата в пути — дата
загрузки, а не дата изменения шаблона в базе: файл могли принести позже.
"""
import hashlib
import re
from datetime import date
from pathlib import Path

from flask import current_app

BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def slug(value, fallback='no-node'):
    text = BAD_CHARS.sub('_', str(value or '').strip())
    text = re.sub(r'\s+', '_', text).strip('._')
    return text[:80] or fallback


def storage_dir():
    path = Path(current_app.config['STORAGE_DIR'])
    path.mkdir(parents=True, exist_ok=True)
    return path


def full_path(rel_path):
    return storage_dir() / rel_path


def save_file(upload, node_name, name, ext, sha256, uploaded_on=None, category='shmd'):
    """Кладёт файл на диск, возвращает относительный путь.

    Категория — первый уровень каталога, чтобы шаблоны ШМД и печатные
    формы не смешивались в одной папке.
    """
    folder = (storage_dir() / category / slug(node_name)
              / (uploaded_on or date.today()).isoformat())
    folder.mkdir(parents=True, exist_ok=True)

    filename = f'{slug(name, "template")}_{sha256[:8]}.{ext}'
    target = folder / filename

    if not target.exists():
        upload.stream.seek(0)
        with open(target, 'wb') as handle:
            while True:
                chunk = upload.stream.read(1024 * 256)
                if not chunk:
                    break
                handle.write(chunk)

    return target.relative_to(storage_dir()).as_posix()


def read_bytes(upload):
    upload.stream.seek(0)
    data = upload.stream.read()
    upload.stream.seek(0)
    return data


def sha_of(data):
    return hashlib.sha256(data).hexdigest()
