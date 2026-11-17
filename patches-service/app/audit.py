# -*- coding: utf-8 -*-
"""Журнал изменений.

Пишем в отдельную таблицу, чтобы можно было ответить на вопрос «кто снёс
ноду» и «когда у расширения переключили активность». Ошибка записи аудита
не должна ломать основной запрос — поэтому фиксируем её в логе.
"""
import json
import logging

from flask import has_request_context, request

from .auth import current_user_name
from .db import db
from .models import AuditLog

logger = logging.getLogger(__name__)


def log_action(action, entity=None, entity_id=None, details=None):
    try:
        ip = None
        if has_request_context():
            ip = request.headers.get('CF-Connecting-IP') or request.remote_addr
        entry = AuditLog(
            user=current_user_name(),
            action=action,
            entity=entity,
            entity_id=entity_id,
            details=json.dumps(details, ensure_ascii=False) if details is not None else None,
            ip=ip,
        )
        db.session.add(entry)
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception('Не удалось записать аудит: %s %s %s', action, entity, entity_id)
