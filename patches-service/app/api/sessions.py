# -*- coding: utf-8 -*-
"""API сессий выгрузки."""
from flask import Blueprint, jsonify, request

from ..models import UploadSession

bp = Blueprint('sessions', __name__, url_prefix='/sessions')


@bp.get('')
def list_sessions():
    query = UploadSession.query
    node_id = request.args.get('node_id', type=int)
    if node_id:
        query = query.filter_by(node_id=node_id)
    sessions = query.order_by(
        UploadSession.session_date.desc(), UploadSession.id.desc()
    ).all()
    return jsonify([s.to_dict() for s in sessions])
