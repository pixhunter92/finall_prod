# -*- coding: utf-8 -*-
"""Единые обработчики ошибок.

Наружу отдаётся короткое сообщение и код, подробности (трейсбек, текст
исключения) уходят в лог. Раньше клиент видел `str(e)` — это утекало
внутренние детали и мешало диагностике.
"""
import logging

from flask import jsonify, request
from werkzeug.exceptions import HTTPException

logger = logging.getLogger(__name__)


def _wants_json():
    if request.path.startswith('/api/'):
        return True
    best = request.accept_mimetypes.best_match(['application/json', 'text/html'])
    return best == 'application/json'


def init_errors(app):
    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        if _wants_json():
            return jsonify({
                'error': error.description,
                'code': error.name.lower().replace(' ', '_'),
            }), error.code
        return error

    @app.errorhandler(Exception)
    def handle_unexpected_error(error):
        logger.exception('Необработанная ошибка на %s %s', request.method, request.path)
        if _wants_json():
            return jsonify({
                'error': 'Внутренняя ошибка сервера',
                'code': 'internal_error',
            }), 500
        return 'Внутренняя ошибка сервера', 500
