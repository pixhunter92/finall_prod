# -*- coding: utf-8 -*-
"""Создание и лёгкое обновление схемы без миграций.

Сервис молодой, поэтому схема правится через create_all и точечные
ALTER TABLE: этого достаточно, чтобы не тащить Alembic.
"""
import logging

from sqlalchemy import inspect, text

from .db import db

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = [
    ('template_files', 'category', "VARCHAR(20) NOT NULL DEFAULT 'shmd'"),
    ('template_files', 'kind', 'VARCHAR(60)'),
    ('template_files', 'comment', 'TEXT'),
    ('template_files', 'changed_at', 'VARCHAR(30)'),
    ('template_files', 'version_label', 'VARCHAR(100)'),
    ('template_files', 'archived', 'BOOLEAN'),
    ('template_files', 'rel_path', 'VARCHAR(500)'),
    ('template_files', 'uploaded_on', 'DATE'),
]


def ensure_schema():
    try:
        db.create_all()
    except Exception:  # гонка воркеров при первом старте
        logger.warning('create_all: схема уже создана параллельно')

    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())

    for table, column, ddl in REQUIRED_COLUMNS:
        if table not in tables:
            continue
        existing = {item['name'] for item in inspector.get_columns(table)}
        if column in existing:
            continue
        db.session.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {ddl}'))
        logger.info('Схема: добавлен %s.%s', table, column)

    db.session.commit()
