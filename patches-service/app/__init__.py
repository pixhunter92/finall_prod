# -*- coding: utf-8 -*-
"""Фабрика приложения.

Структура:
    app/config.py    — конфигурация из окружения
    app/models.py    — модели (имена таблиц совместимы со старым app.py)
    app/auth.py      — HTTP Basic + роли
    app/services.py  — бизнес-логика (импорт, сравнение, ретеншен)
    app/schema.py    — идемпотентное обновление схемы SQLite
    app/export.py    — Excel-отчёты
    app/api/         — blueprints, регистрируются на /api и /api/v1
"""
import logging
import sys
from datetime import datetime

from dotenv import load_dotenv
from flask import Flask

from .api import register_api
from .auth import init_auth
from .cli import register_cli
from .config import BASE_DIR, Config, configured_users
from .db import db
from .errors import init_errors
from .login import bp as login_bp
from .schema import ensure_schema
from .views import bp as views_bp

__all__ = ['create_app']


def _configure_logging(level_name):
    level = getattr(logging, str(level_name).upper(), logging.INFO)
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter(
            '%(asctime)s %(levelname)-7s %(name)s: %(message)s'
        ))
        root.addHandler(handler)
    root.setLevel(level)


APP_STARTED = datetime.utcnow().isoformat() + 'Z'


def _asset_version():
    """Короткая метка версии CSS/JS: меняется при каждом деплое.

    Без неё браузер держит старые app.js и app.css до истечения
    max-age, и новые кнопки просто не появляются.
    """
    import hashlib
    from pathlib import Path as _Path

    digest = hashlib.md5()
    static_dir = _Path(__file__).resolve().parent.parent / 'static'
    for name in ('app.css', 'app.js', 'shared.js', 'checks.js', 'users.js', 'install.js'):
        path = static_dir / name
        if path.exists():
            digest.update(f'{name}:{path.stat().st_mtime_ns}'.encode())
    return digest.hexdigest()[:10]


def create_app(overrides=None):
    """Создаёт приложение.

    overrides — словарь поверх Config (используется в тестах).
    """
    load_dotenv()

    instance_path = BASE_DIR / 'instance'
    instance_path.mkdir(parents=True, exist_ok=True)

    app = Flask(
        __name__,
        instance_path=str(instance_path),
        template_folder=str(BASE_DIR / 'templates'),
        static_folder=str(BASE_DIR / 'static'),
    )
    app.config.from_object(Config)
    app.config['USERS'] = configured_users()
    if overrides:
        app.config.update(overrides)

    _configure_logging(app.config.get('LOG_LEVEL', 'INFO'))

    db.init_app(app)
    with app.app_context():
        ensure_schema()
    init_auth(app)
    init_errors(app)
    register_api(app)
    app.register_blueprint(views_bp)
    app.register_blueprint(login_bp)
    register_cli(app)

    from .auth import current_user_name, current_user_role

    asset_version = _asset_version()

    @app.context_processor
    def inject_globals():
        return {
            'current_role': current_user_role(),
            'is_authenticated': current_user_name() != 'anonymous',
            'asset_version': asset_version,
            'portal_url': app.config.get('PORTAL_URL', ''),
        }

    logging.getLogger(__name__).info(
        '1cpatches запущен: база=%s, авторизация=%s',
        app.config['SQLALCHEMY_DATABASE_URI'],
        'выключена' if app.config.get('AUTH_DISABLED')
        else f'{len(app.config.get("USERS") or {})} польз.',
    )
    return app
