# -*- coding: utf-8 -*-
"""Сводка для экрана «Обзор»."""
from flask import Blueprint, current_app, jsonify

from ..services import build_overview

bp = Blueprint('overview', __name__)


@bp.get('/overview')
def overview():
    data = build_overview(
        current_app.config.get('FRESH_HOURS', 36),
        current_app.config.get('STALE_DAYS', 7),
    )
    return jsonify(data)
