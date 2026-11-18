# -*- coding: utf-8 -*-
"""Идемпотентное приведение схемы SQLite к актуальному виду.

Почему не Alembic: база — один файл SQLite, схема меняется редко, а
полноценные миграции добавляют больше движущихся частей, чем пользы.
Здесь каждая операция проверяет своё состояние и выполняется только если
нужна, поэтому запускать можно сколько угодно раз.

Что делает:
  1. создаёт отсутствующие таблицы (db.create_all);
  2. добавляет недостающие колонки (ALTER TABLE);
  3. создаёт индексы (CREATE INDEX IF NOT EXISTS).

Запуск вручную: flask db-upgrade
Автоматически: при старте приложения (wsgi.py → create_app).
"""
import logging

from sqlalchemy import inspect, text

from .db import db

logger = logging.getLogger(__name__)

# (таблица, колонка, DDL для добавления)
REQUIRED_COLUMNS = [
    ('install_tasks', 'kind',
     "ALTER TABLE install_tasks ADD COLUMN kind VARCHAR(20) NOT NULL DEFAULT 'install'"),
    ('nodes', 'is_active', 'ALTER TABLE nodes ADD COLUMN is_active BOOLEAN DEFAULT 1'),
    ('nodes', 'created_at', 'ALTER TABLE nodes ADD COLUMN created_at DATETIME'),
    ('upload_sessions', 'created_at', 'ALTER TABLE upload_sessions ADD COLUMN created_at DATETIME'),
    ('upload_sessions', 'total_extensions', 'ALTER TABLE upload_sessions ADD COLUMN total_extensions INTEGER DEFAULT 0'),
    ('upload_sessions', 'active_count', 'ALTER TABLE upload_sessions ADD COLUMN active_count INTEGER DEFAULT 0'),
    ('upload_sessions', 'inactive_count', 'ALTER TABLE upload_sessions ADD COLUMN inactive_count INTEGER DEFAULT 0'),
    ('extensions_1c', 'created_at', 'ALTER TABLE extensions_1c ADD COLUMN created_at DATETIME'),
    ('patch_files', 'node_id', 'ALTER TABLE patch_files ADD COLUMN node_id INTEGER'),
    ('patch_files', 'rel_path', 'ALTER TABLE patch_files ADD COLUMN rel_path VARCHAR(500)'),
    ('patch_files', 'uploaded_on', 'ALTER TABLE patch_files ADD COLUMN uploaded_on DATE'),
]

REQUIRED_INDEXES = [
    ('ix_nodes_is_active', 'nodes', 'is_active'),
    ('ix_upload_sessions_node_id', 'upload_sessions', 'node_id'),
    ('ix_upload_sessions_session_date', 'upload_sessions', 'session_date'),
    ('ix_extensions_1c_session_id', 'extensions_1c', 'session_id'),
    ('ix_extensions_1c_unique_id', 'extensions_1c', 'unique_id'),
    ('ix_extensions_1c_name', 'extensions_1c', 'name'),
    ('ix_audit_log_created_at', 'audit_log', 'created_at'),
    ('ix_audit_log_user', 'audit_log', 'user'),
    ('ix_patch_files_node_id', 'patch_files', 'node_id'),
    ('ix_patch_files_uploaded_on', 'patch_files', 'uploaded_on'),
    ('ix_extension_archive_unique_id', 'extension_archive', 'unique_id'),
    ('ix_extension_archive_node_id', 'extension_archive', 'node_id'),
    ('ix_install_tasks_node_id', 'install_tasks', 'node_id'),
    ('ix_install_tasks_status', 'install_tasks', 'status'),
]


def ensure_schema():
    """Возвращает список выполненных изменений (для лога и тестов)."""
    applied = []

    try:
        db.create_all()
    except Exception:
        # Два воркера gunicorn могут стартовать одновременно и наперегонки
        # создавать таблицы. Проигравший получает «already exists» — это
        # не ошибка, схема в итоге одинаковая.
        db.session.rollback()
        logger.warning('create_all: таблицы уже создаются другим процессом, продолжаю')

    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())

    for table, column, ddl in REQUIRED_COLUMNS:
        if table not in tables:
            continue
        columns = {c['name'] for c in inspector.get_columns(table)}
        if column in columns:
            continue
        db.session.execute(text(ddl))
        applied.append(f'column {table}.{column}')

    existing_indexes = {
        row[0] for row in db.session.execute(
            text("SELECT name FROM sqlite_master WHERE type='index'")
        )
    }

    for name, table, column in REQUIRED_INDEXES:
        if table not in tables or name in existing_indexes:
            continue
        db.session.execute(text(
            f'CREATE INDEX IF NOT EXISTS {name} ON {table} ({column})'
        ))
        applied.append(f'index {name}')

    db.session.commit()

    if applied:
        logger.info('Схема обновлена: %s', ', '.join(applied))
    return applied
