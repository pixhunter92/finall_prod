# -*- coding: utf-8 -*-
"""Простая авторизация: HTTP Basic и cookie-сессия.

Чтение открыто, изменение требует роли admin. Скачивание файлов —
только после входа: это всё-таки рабочие файлы базы.
"""
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import current_app, g, jsonify, request, session

PUBLIC_PATHS = {'/health', '/login', '/logout'}
ANONYMOUS = {'username': 'anonymous', 'role': 'viewer'}

_failures = {}


def _users():
    return current_app.config.get('USERS') or {}


def _check_credentials(login, password):
    user = _users().get(login)
    if not user:
        return None
    if not secrets.compare_digest(str(user['password']), str(password)):
        return None
    return {'username': login, 'role': user.get('role', 'viewer')}


def _too_many_failures(ip):
    window = current_app.config.get('LOGIN_WINDOW_SECONDS', 900)
    limit = current_app.config.get('LOGIN_MAX_FAILURES', 10)
    now = datetime.utcnow()
    stamps = [stamp for stamp in _failures.get(ip, []) if now - stamp < timedelta(seconds=window)]
    _failures[ip] = stamps
    return len(stamps) >= limit


def _register_failure(ip):
    _failures.setdefault(ip, []).append(datetime.utcnow())


def _session_identity():
    """Единая сессия с сервисом патчей.

    Старый сервис пишет в session['user'] строку, портал — словарь.
    Понимаем оба варианта, чтобы вход на одном сайте действовал на обоих.
    """
    data = session.get('user')
    if not data:
        return None

    username = data.get('username') if isinstance(data, dict) else str(data)
    if not username:
        return None

    user = _users().get(username)
    if not user:
        return None

    return {'username': username, 'role': user.get('role', 'viewer')}


def current_user_name():
    return (getattr(g, 'user', None) or ANONYMOUS).get('username', 'anonymous')


def current_user_role():
    return (getattr(g, 'user', None) or ANONYMOUS).get('role', 'viewer')


def _is_read_only():
    return request.method in ('GET', 'HEAD', 'OPTIONS')


def init_auth(app):
    disabled = app.config.get('AUTH_DISABLED')

    @app.before_request
    def require_auth():
        if request.path in PUBLIC_PATHS:
            g.user = ANONYMOUS
            return None

        identity = _session_identity()

        if identity is None and request.authorization is not None:
            login = request.authorization.username or ''
            password = request.authorization.password or ''
            if _too_many_failures(request.remote_addr or '?'):
                return jsonify({'error': 'Слишком много попыток входа', 'code': 'too_many'}), 429
            identity = _check_credentials(login, password)
            if identity is None:
                _register_failure(request.remote_addr or '?')
                return jsonify({'error': 'Неверный логин или пароль', 'code': 'unauthorized'}), 401

        if disabled:
            g.user = identity or {'username': 'anonymous', 'role': 'admin'}
            return None

        if _is_read_only():
            g.user = identity or ANONYMOUS
            return None

        if identity is None:
            return jsonify({'error': 'Требуется вход', 'code': 'unauthorized'}), 401
        if identity.get('role') != 'admin':
            return jsonify({'error': 'Недостаточно прав', 'code': 'forbidden'}), 403

        g.user = identity
        return None


def authenticated_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if current_app.config.get('AUTH_DISABLED'):
            return view(*args, **kwargs)
        if current_user_name() == 'anonymous':
            from flask import redirect, url_for

            if request.accept_mimetypes.accept_html and not request.path.startswith('/api/v1'):
                return redirect(url_for('views.login', next=request.path))
            return jsonify({'error': 'Требуется вход', 'code': 'unauthorized'}), 401
        return view(*args, **kwargs)

    return wrapper
