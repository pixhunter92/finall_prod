# -*- coding: utf-8 -*-
"""Поиск расширения по последним выгрузкам всех нод."""
from flask import Blueprint, jsonify, request

from ..services import search_extensions

bp = Blueprint('search', __name__)


@bp.get('/search')
def search():
    term = request.args.get('q', '')
    limit = request.args.get('limit', type=int, default=500)
    results = search_extensions(term, limit=limit)
    return jsonify({
        'query': term.strip(),
        'count': len(results),
        'results': results,
    })
