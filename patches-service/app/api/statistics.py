# -*- coding: utf-8 -*-
"""Статистика по сессии или последней сессии ноды."""
from flask import Blueprint, jsonify, request

from ..models import Extension1C
from ..services import latest_session

bp = Blueprint('statistics', __name__, url_prefix='/statistics')

EMPTY = {'total': 0, 'active': 0, 'inactive': 0, 'distributed': 0}


@bp.get('')
def statistics():
    session_id = request.args.get('session_id', type=int)
    node_id = request.args.get('node_id', type=int)

    query = Extension1C.query
    if session_id:
        query = query.filter_by(session_id=session_id)
    elif node_id:
        session = latest_session(node_id)
        if not session:
            return jsonify(EMPTY)
        query = query.filter_by(session_id=session.id)

    total = query.count()
    active = query.filter_by(is_active=True).count()
    distributed = query.filter_by(used_in_distributed_infobase=True).count()
    return jsonify({
        'total': total,
        'active': active,
        'inactive': total - active,
        'distributed': distributed,
    })
