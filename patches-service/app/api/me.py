# -*- coding: utf-8 -*-
"""Кто я: роль текущего посетителя.

Фронтенд по этому ответу решает, показывать ли кнопки изменения.
"""
from flask import Blueprint, jsonify

from ..auth import current_user_name, current_user_role

bp = Blueprint('me', __name__)


@bp.get('/me')
def whoami():
    role = current_user_role()
    return jsonify({
        'username': current_user_name(),
        'role': role,
        'can_edit': role == 'admin',
    })
