# -*- coding: utf-8 -*-
"""Журнал изменений. Доступен только администратору."""
from flask import Blueprint, jsonify, request

from ..auth import admin_required
from ..models import AuditLog

bp = Blueprint('audit', __name__, url_prefix='/audit')


@bp.get('')
@admin_required
def list_entries():
    limit = min(request.args.get('limit', type=int, default=200) or 200, 1000)
    query = AuditLog.query

    user = request.args.get('user')
    if user:
        query = query.filter(AuditLog.user == user)

    action = request.args.get('action')
    if action:
        query = query.filter(AuditLog.action.like(f'{action}%'))

    rows = query.order_by(AuditLog.id.desc()).limit(limit).all()
    return jsonify([row.to_dict() for row in rows])
