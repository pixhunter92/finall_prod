# -*- coding: utf-8 -*-
"""Конфигурация приложения.

Все значения берутся из переменных окружения. Секреты в коде не хранятся.
Если ни один пользователь не задан и авторизация не отключена явно —
приложение отказывается стартовать (fail closed), чтобы случайно не
опубликовать API без защиты.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_bool(name, default=False):
    return os.environ.get(name, str(default)).lower() in ('1', 'true', 'yes', 'on')


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def parse_users(raw):
    """Разбирает строку вида `admin:пароль:admin;viewer:пароль:viewer`."""
    users = {}
    for chunk in (raw or '').replace('\n', ';').split(';'):
        chunk = chunk.strip()
        if not chunk:
            continue
        name, _, rest = chunk.partition(':')
        password, _, role = rest.partition(':')
        name, password = name.strip(), password.strip()
        if not name or not password:
            continue
        users[name] = {
            'password': password,
            'role': (role or 'admin').strip().lower() or 'admin',
        }
    return users


def configured_users():
    """Пользователи из APP_USERS, либо одиночный APP_USER/APP_PASSWORD."""
    users = parse_users(os.environ.get('APP_USERS', ''))
    if users:
        return users
    password = os.environ.get('APP_PASSWORD', '')
    if not password:
        return {}
    return {
        os.environ.get('APP_USER', 'admin'): {'password': password, 'role': 'admin'},
    }


class Config:
    # --- Flask ---
    SECRET_KEY = os.environ.get('SECRET_KEY') or os.urandom(32).hex()

    # Общая сессия: одинаковое имя cookie и домен на обоих сервисах,
    # тогда вход на портале действует и в учёте расширений.
    SESSION_COOKIE_NAME = os.environ.get('SESSION_COOKIE_NAME', 'portal_session')
    SESSION_COOKIE_DOMAIN = os.environ.get('SESSION_COOKIE_DOMAIN') or None
    JSON_AS_ASCII = False
    MAX_CONTENT_LENGTH = _env_int('MAX_UPLOAD_BYTES', 128 * 1024 * 1024)

    # --- База ---
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', 'sqlite:///extensions_nodes.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True}

    # --- Авторизация ---
    AUTH_DISABLED = _env_bool('APP_AUTH_DISABLED', False)
    USERS = None  # заполняется в create_app, чтобы видеть актуальное окружение

    # --- Сессия (вход через форму) ---
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = _env_bool('SESSION_COOKIE_SECURE', False)
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 12

    # --- Обзор: пороги свежести данных ---
    FRESH_HOURS = _env_int('FRESH_HOURS', 36)
    STALE_DAYS = _env_int('STALE_DAYS', 7)

    # --- Ограничение попыток входа ---
    LOGIN_MAX_FAILURES = _env_int('LOGIN_MAX_FAILURES', 10)
    LOGIN_WINDOW_SECONDS = _env_int('LOGIN_WINDOW_SECONDS', 900)

    # --- Файлы патчей ---
    PATCHES_DIR = os.environ.get('PATCHES_DIR') or str(BASE_DIR / 'instance' / 'patches')

    # адрес портала — для кнопки возврата в шапке
    PORTAL_URL = os.environ.get('PORTAL_URL', 'http://127.0.0.1:5050')
    # внутренний адрес портала для проксирования /api/templates*
    PORTAL_INTERNAL_URL = os.environ.get('PORTAL_INTERNAL_URL') or PORTAL_URL
    PATCH_MAX_BYTES = _env_int('PATCH_MAX_BYTES', 64 * 1024 * 1024)
    PATCH_ALLOWED_EXT = {'cfe', 'cfu', 'epf', 'erf', 'zip'}

    # --- Прикладные настройки ---
    RETENTION_DAYS = _env_int('RETENTION_DAYS', 365)
    # replace — перезаписывать сессию за текущий день, append — добавлять новую
    IMPORT_SESSION_MODE = os.environ.get('IMPORT_SESSION_MODE', 'replace').lower()
    LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO').upper()
