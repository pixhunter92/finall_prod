# -*- coding: utf-8 -*-
"""Вход и выход через форму.

Basic-авторизация остаётся для машинных клиентов (расширение 1С, curl),
а люди входят формой — иначе браузер не показывает окно входа, пока не
получит 401, а кнопки изменения к тому моменту уже скрыты.
"""
import hmac
import logging
import secrets
from datetime import datetime

from flask import (
    Blueprint,
    redirect,
    render_template,
    request,
    session,
)

from . import throttle
from .auth import _check_credentials

logger = logging.getLogger(__name__)
bp = Blueprint('login', __name__)


def _csrf_token():
    token = session.get('csrf')
    if not token:
        token = secrets.token_urlsafe(32)
        session['csrf'] = token
    return token


def _render(error=None, status=200):
    return render_template('login.html', csrf=_csrf_token(), error=error), status


def _too_many():
    response = render_template(
        'login.html', csrf=_csrf_token(),
        error='Слишком много неудачных попыток. Попробуйте позже.',
    )
    return response, 429, {'Retry-After': str(throttle.retry_after())}


@bp.get('/login')
def login_form():
    if session.get('user'):
        pass  # уже вошли — форма не нужна
        return redirect('/')
    return _render()


@bp.post('/login')
def login_submit():
    expected = session.get('csrf')
    provided = request.form.get('csrf', '')
    if not expected or not hmac.compare_digest(expected, provided):
        logger.warning('Форма входа: несовпадение CSRF-токена')
        return _render('Сессия устарела, попробуйте войти ещё раз', 400)

    if throttle.is_blocked():
        logger.warning('Вход заблокирован для %s', throttle.client_key())
        return _too_many()

    username = (request.form.get('username') or '').strip()
    password = request.form.get('password') or ''
    record = _check_credentials(username, password)
    if not record:
        throttle.register_failure()
        logger.warning('Неудачный вход: %s с %s', username or '(пусто)', throttle.client_key())
        return _render('Неверный логин или пароль', 401)

    throttle.reset()

    from .db import db
    from .models import User

    db_user = User.query.filter_by(username=username).first()
    if db_user:
        db_user.last_login_at = datetime.utcnow()
        db.session.commit()

    session.clear()
    session['user'] = username
    session['csrf'] = secrets.token_urlsafe(32)
    logger.info('Вход выполнен: %s (%s)', username, record['role'])
    return redirect('/')


@bp.route('/logout', methods=['GET', 'POST'])
def logout():
    username = session.get('user')
    if isinstance(username, dict):
        username = username.get('username')
    session.clear()
    if username:
        logger.info('Выход: %s', username)
    return redirect('/')
