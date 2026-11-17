# -*- coding: utf-8 -*-
"""Управление пользователями. Доступно только администратору."""
from flask import Blueprint, jsonify, request
from werkzeug.security import generate_password_hash

from ..audit import log_action
from ..auth import admin_required, current_user_name
from ..db import db
from ..models import User

bp = Blueprint('users', __name__, url_prefix='/users')

ROLES = {'admin', 'viewer'}
MIN_PASSWORD = 6


def _active_admins():
    return User.query.filter_by(role='admin', is_active=True).count()


def _validate(data):
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    role = (data.get('role') or 'viewer').strip()

    if not username:
        return 'Укажите логин'
    if User.query.filter_by(username=username).first():
        return 'Такой логин уже существует'
    if len(password) < MIN_PASSWORD:
        return f'Пароль должен быть не короче {MIN_PASSWORD} символов'

    if role not in ROLES:
        return 'Роль должна быть admin или viewer'
    return None


@bp.get('')
@admin_required
def list_users():
    users = User.query.order_by(User.username).all()
    return jsonify([u.to_dict() for u in users])


@bp.post('')
@admin_required
def create_user():
    data = request.get_json(silent=True) or {}
    error = _validate(data)
    if error:
        return jsonify({'error': error, 'code': 'validation_error'}), 400

    user = User(
        username=data['username'].strip(),
        password_hash=generate_password_hash(data['password']),
        role=data.get('role', 'viewer'),
        is_active=True,
    )
    db.session.add(user)
    db.session.commit()
    log_action('user.create', 'user', user.id, {'username': user.username, 'role': user.role})
    return jsonify({'success': True, 'data': user.to_dict()})


@bp.put('/<int:user_id>')
@admin_required
def update_user(user_id):
    """Частичное обновление: роль, активность и пароль меняются независимо."""
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({'error': 'Пользователь не найден', 'code': 'not_found'}), 404

    data = request.get_json(silent=True) or {}

    new_role = data.get('role')
    if new_role is not None and new_role not in ROLES:
        return jsonify({'error': 'Роль должна быть admin или viewer', 'code': 'validation_error'}), 400

    new_active = data.get('is_active')

    if user.role == 'admin' and (
        (new_role is not None and new_role != 'admin') or new_active is False
    ):
        if _active_admins() <= 1:
            return jsonify({
                'error': 'Нельзя снять последнего администратора',
                'code': 'conflict',
            }), 400

    password = data.get('password')
    if password:
        if len(password) < MIN_PASSWORD:
            return jsonify({
                'error': f'Пароль должен быть не короче {MIN_PASSWORD} символов',
                'code': 'validation_error',
            }), 400
        user.password_hash = generate_password_hash(password)

    if new_role is not None:
        user.role = new_role
    if new_active is not None:
        user.is_active = bool(new_active)

    db.session.commit()
    log_action('user.update', 'user', user.id, {'username': user.username, 'role': user.role})
    return jsonify({'success': True, 'data': user.to_dict()})


@bp.delete('/<int:user_id>')
@admin_required
def delete_user(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({'error': 'Пользователь не найден', 'code': 'not_found'}), 404

    if user.username == current_user_name():
        return jsonify({'error': 'Нельзя удалить самого себя', 'code': 'conflict'}), 400

    if user.is_active and user.role == 'admin' and _active_admins() <= 1:
        return jsonify({
            'error': 'Нельзя удалить последнего администратора',
            'code': 'conflict',
        }), 400

    username = user.username
    db.session.delete(user)
    db.session.commit()
    log_action('user.delete', 'user', user_id, {'username': username})
    return jsonify({'success': True})
