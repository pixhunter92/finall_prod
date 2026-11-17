# -*- coding: utf-8 -*-
"""Сервис хранения шаблонов медицинских документов (ШМД)."""
from datetime import datetime

from flask import Flask, jsonify, render_template, request

from .config import Config
from .db import db

APP_STARTED = datetime.utcnow().isoformat() + 'Z'


def _asset_version():
    """Метка версии статики, чтобы браузер не держал старый JS."""
    from pathlib import Path

    root = Path(__file__).parent / 'static'
    stamps = []
    for name in ('app.css', 'app.js'):
        path = root / name
        if path.exists():
            stamps.append(str(int(path.stat().st_mtime)))
    return '-'.join(stamps) or '1'


def create_app(config_object=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)

    if config_object:
        app.config.update(config_object)

    db.init_app(app)

    from .auth import init_auth
    init_auth(app)

    from .api import api as api_blueprint
    app.register_blueprint(api_blueprint, url_prefix='/api')
    app.register_blueprint(api_blueprint, url_prefix='/api/v1', name='api_v1')

    from .views import views
    app.register_blueprint(views)

    from .schema import ensure_schema
    with app.app_context():
        ensure_schema()

    from .models import human_size as _human_size

    @app.template_filter('human_size')
    def human_size_filter(value):
        return _human_size(value)

    @app.context_processor
    def inject_common():
        from .auth import current_user_name, current_user_role

        return {
            'asset_version': _asset_version(),
            'current_user': current_user_name(),
            'current_role': current_user_role(),
            'is_authenticated': current_user_name() != 'anonymous',
            'started': APP_STARTED,
        }

    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith('/api'):
            return jsonify({'error': 'Не найдено', 'code': 'not_found'}), 404
        return render_template('404.html'), 404

    return app
