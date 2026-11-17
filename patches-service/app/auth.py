# -*- coding: utf-8 -*-
"""HTTP Basic авторизация с ролями и анонимным чтением.

Модель доступа:
    аноним  — чтение: просмотр нод, расширений, статистики, сравнение нод
              и выгрузка Excel. Любая попытка изменить данные — 401.
    viewer  — то же, что аноним (роль нужна, если понадобится ограничить
              чтение в будущем).
    admin   — чтение и изменение; требуется логин и пароль.

Сравнение нод (`POST /api/compare/...`) считается чтением: оно ничего не
меняет, но исторически объявлено через POST.

Почему Basic: расширение 1С уже передаёт логин и пароль в HTTPСоединение,
а 1С отправляет их именно как Basic. Поэтому защита работает без правок
расширения — достаточно заполнить пользователя и пароль в настройках.

Если AUTH_DISABLED не выставлен и пользователи не заданы, приложение
не стартует: лучше упасть, чем молча отдать API наружу.
"""
import hmac
import logging
from functools import wraps

from flask import current_app, g, jsonify, make_response, request, session
from werkzeug.security import check_password_hash

from . import throttle

logger = logging.getLogger(__name__)

READ_METHODS = {'GET', 'HEAD', 'OPTIONS'}
WRITE_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}
# blueprints, у которых POST не меняет данные
READ_ONLY_BLUEPRINTS = {'compare'}
PUBLIC_PATHS = {'/health', '/login', '/logout'}

# POST-маршруты, которые ничего не меняют и открыты всем.
# Скачивание пачки файлов архивом: это чтение, хотя и POST.
PUBLIC_POST_PATHS = {'/api/patches/download-zip'}

ANONYMOUS = {'username': 'anonymous', 'role': 'viewer'}


def _db_user(username):
    """Пользователь из базы (если таблица уже существует)."""
    try:
        from .models import User
        return User.query.filter_by(username=username, is_active=True).first()
    except Exception:  # база ещё не готова — работаем на env-пользователях
        return None


def _check_credentials(username, password):
    """Сначала база, затем переменные окружения."""
    user = _db_user(username)
    if user is not None:
        if check_password_hash(user.password_hash, password or ''):
            return {'password': '', 'role': user.role}
        return None

    users = current_app.config.get('USERS') or {}
    record = users.get(username)
    if not record:
        return None
    if hmac.compare_digest(record['password'], password or ''):
        return record
    return None


def find_active_user(username):
    """Роль пользователя без проверки пароля (для сессии)."""
    user = _db_user(username)
    if user is not None:
        return {'username': username, 'role': user.role}
    record = (current_app.config.get('USERS') or {}).get(username)
    if record:
        return {'username': username, 'role': record['role']}
    return None


def _authenticate():
    auth = request.authorization
    if not auth or not auth.username:
        return None
    record = _check_credentials(auth.username, auth.password)
    if not record:
        throttle.register_failure()
        return None
    throttle.reset()
    return {'username': auth.username, 'role': record['role']}


def is_read_only_request():
    """Чтение — всё, что не меняет данные."""
    if request.method in READ_METHODS:
        return True
    return request.method == 'POST' and request.blueprint in READ_ONLY_BLUEPRINTS


def _session_identity():
    """Пользователь, вошедший через форму (cookie-сессия)."""
    # портал может записать словарь, старый вариант — строку
    username = session.get('user')
    if isinstance(username, dict):
        username = username.get('username')
    if not username:
        return None
    identity = find_active_user(username)
    if not identity:
        session.clear()
        return None
    return identity


def _unauthorized():
    if request.path.startswith('/api/'):
        response = jsonify({
            'error': 'Для изменения данных требуется вход администратора',
            'code': 'unauthorized',
        })
        response.status_code = 401
    else:
        response = make_response(
            '<!doctype html><meta charset="utf-8"><title>401</title>'
            '<h1>Требуется авторизация</h1>', 401
        )
    response.headers['WWW-Authenticate'] = 'Basic realm="1cpatches", charset="UTF-8"'
    return response


def init_auth(app):
    users = app.config.get('USERS') or {}
    disabled = app.config.get('AUTH_DISABLED')

    if disabled:
        logger.warning('Авторизация отключена (APP_AUTH_DISABLED=1) — не используйте в продакшене')
    elif not users:
        with app.app_context():
            try:
                from .models import User
                has_db_users = User.query.filter_by(is_active=True).count() > 0
            except Exception:
                has_db_users = False
        if not has_db_users:
            raise RuntimeError(
                'Не заданы пользователи: укажите APP_USERS/APP_PASSWORD '
                'или создайте пользователя в базе. '
                'Для локальной отладки без пароля выставьте APP_AUTH_DISABLED=1.'
            )

    @app.before_request
    def require_auth():
        if request.path in PUBLIC_PATHS:
            g.user = ANONYMOUS
            return None

        if request.method == 'POST' and request.path in PUBLIC_POST_PATHS:
            g.user = ANONYMOUS
            return None

        identity = _session_identity() or _authenticate()

        if disabled:
            g.user = identity or {'username': 'anonymous', 'role': 'admin'}
            return None

        if is_read_only_request():
            # Неверные учётные данные не должны молча превращаться в анонима:
            # иначе клиент с устаревшим паролем не поймёт, почему он только читает.
            if identity is None and request.authorization is not None:
                return _unauthorized()
            g.user = identity or ANONYMOUS
            return None

        if not identity:
            return _unauthorized()

        if identity['role'] != 'admin':
            return jsonify({
                'error': 'Недостаточно прав: изменение требует роли admin',
                'code': 'forbidden',
            }), 403

        g.user = identity
        return None


def current_user_name():
    return (getattr(g, 'user', None) or {}).get('username', 'anonymous')


def current_user_role():
    return (getattr(g, 'user', None) or {}).get('role', 'viewer')


def authenticated_required(view):
    """Разрешает маршрут любому вошедшему пользователю, но не анониму."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if current_app.config.get('AUTH_DISABLED'):
            return view(*args, **kwargs)
        user = getattr(g, 'user', None) or {}
        if user.get('username') in (None, 'anonymous'):
            return jsonify({'error': 'Требуется вход', 'code': 'unauthorized'}), 401
        return view(*args, **kwargs)

    return wrapper


def admin_required(view):
    """Дополнительная защита для отдельных маршрутов."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if current_user_role() != 'admin':
            return jsonify({'error': 'Недостаточно прав', 'code': 'forbidden'}), 403
        return view(*args, **kwargs)

    return wrapper
