# -*- coding: utf-8 -*-
"""Настройки сервиса шаблонов медицинских документов (ШМД)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _users(raw):
    """Разбирает APP_USERS вида «логин:пароль:роль,логин2:пароль2:admin»."""
    result = {}
    for chunk in (raw or '').split(','):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = chunk.split(':')
        if len(parts) < 2:
            continue
        login, password = parts[0].strip(), parts[1]
        role = (parts[2].strip() if len(parts) > 2 else 'admin') or 'admin'
        result[login] = {'password': password, 'role': role}
    return result


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'shmd-templates-dev-key')

    # Общая сессия: одинаковое имя cookie и домен на обоих сервисах,
    # тогда вход на портале действует и в учёте расширений.
    SESSION_COOKIE_NAME = os.environ.get('SESSION_COOKIE_NAME', 'portal_session')
    SESSION_COOKIE_DOMAIN = os.environ.get('SESSION_COOKIE_DOMAIN') or None

    DATABASE_URL = os.environ.get('DATABASE_URL', 'sqlite:///shmd.db')
    SQLALCHEMY_DATABASE_URI = DATABASE_URL
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True}

    # куда складывать сами файлы шаблонов
    STORAGE_DIR = os.environ.get('STORAGE_DIR', str(BASE_DIR / 'instance' / 'templates'))

    MAX_CONTENT_LENGTH = int(os.environ.get('MAX_REQUEST_BYTES', str(256 * 1024 * 1024)))
    TEMPLATE_MAX_BYTES = int(os.environ.get('TEMPLATE_MAX_BYTES', str(64 * 1024 * 1024)))
    TEMPLATE_ALLOWED_EXT = {'epf', 'erf', 'html', 'htm', 'xhtml', 'zip'}

    AUTH_DISABLED = os.environ.get('APP_AUTH_DISABLED') == '1'
    USERS = _users(os.environ.get('APP_USERS', 'admin:admin:admin'))
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE') == '1'
    LOGIN_MAX_FAILURES = int(os.environ.get('LOGIN_MAX_FAILURES', '10'))
    LOGIN_WINDOW_SECONDS = int(os.environ.get('LOGIN_WINDOW_SECONDS', '900'))

    # сколько дней хранить старые версии файлов (0 — хранить всегда)
    KEEP_DAYS = int(os.environ.get('KEEP_DAYS', '0'))

    # где живёт сервис патчей и расширений (старый проект)
    PATCHES_URL = os.environ.get('PATCHES_URL', 'http://127.0.0.1:5051')
    # адрес полного интерфейса патчей (кнопка в разделе).
    # По умолчанию — локальный порт сервиса патчей: внешний домен может быть
    # недоступен, а кнопка не должна вести в никуда.
    PATCHES_UI_URL = os.environ.get('PATCHES_UI_URL', 'http://127.0.0.1:5051')
    PATCHES_TIMEOUT = float(os.environ.get('PATCHES_TIMEOUT', '2'))
