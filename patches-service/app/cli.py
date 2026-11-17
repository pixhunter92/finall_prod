# -*- coding: utf-8 -*-
"""Команды обслуживания.

    flask db-upgrade   — привести схему к актуальному виду
    flask retain       — удалить старые сессии
    flask audit        — показать журнал изменений
    flask stats        — сводка по базе
"""
import json
from datetime import date, timedelta

import click
from flask import current_app
from flask.cli import with_appcontext
from sqlalchemy import text

from .db import db
from .models import AuditLog, Extension1C, ExtensionArchive, Node, UploadSession
from .schema import ensure_schema
from .services import purge_old_sessions


def register_cli(app):
    app.cli.add_command(db_upgrade)
    app.cli.add_command(archive_rebuild)
    app.cli.add_command(retain)
    app.cli.add_command(audit)
    app.cli.add_command(stats)


@click.command('db-upgrade')
@with_appcontext
def db_upgrade():
    """Создаёт недостающие таблицы, колонки и индексы."""
    applied = ensure_schema()
    if applied:
        click.echo('Применено:')
        for item in applied:
            click.echo(f'  {item}')
    else:
        click.echo('Схема уже актуальна.')


@click.command('retain')
@click.option('--days', default=None, type=int, help='Сколько дней истории хранить')
@click.option('--dry-run', is_flag=True, help='Только показать, что будет удалено')
@with_appcontext
def retain(days, dry_run):
    """Удаляет сессии старше RETENTION_DAYS (или указанного --days)."""
    days = days if days is not None else current_app.config.get('RETENTION_DAYS', 365)
    if days <= 0:
        click.echo('Ретеншен отключён (days <= 0), ничего не удаляю.')
        return

    threshold = date.today() - timedelta(days=days)
    old = UploadSession.query.filter(UploadSession.session_date < threshold).all()
    click.echo(f'Порог: {threshold}. Сессий к удалению: {len(old)}')

    if dry_run:
        for session in old[:20]:
            node = session.node.name if session.node else '?'
            click.echo(f'  #{session.id} {node} {session.session_date}')
        if len(old) > 20:
            click.echo(f'  … и ещё {len(old) - 20}')
        return

    removed = purge_old_sessions(days)
    click.echo(f'Удалено сессий: {removed}')


@click.command('audit')
@click.option('--limit', default=20, type=int)
@with_appcontext
def audit(limit):
    """Показывает последние записи журнала изменений."""
    rows = AuditLog.query.order_by(AuditLog.id.desc()).limit(limit).all()
    if not rows:
        click.echo('Журнал пуст.')
        return
    for row in rows:
        details = row.details or ''
        try:
            details = json.dumps(json.loads(details), ensure_ascii=False)
        except (TypeError, ValueError):
            pass
        click.echo(
            f'{row.created_at:%Y-%m-%d %H:%M} {row.user:<12} {row.action:<22} '
            f'{row.entity or "-"}:{row.entity_id or "-"} {details[:80]}'
        )


@click.command('stats')
@with_appcontext
def stats():
    """Краткая сводка по базе."""
    click.echo(f'Нод: {Node.query.count()}')
    click.echo(f'Сессий: {UploadSession.query.count()}')
    click.echo(f'Расширений: {Extension1C.query.count()}')
    click.echo(f'Записей аудита: {AuditLog.query.count()}')
    pages = db.session.execute(text('PRAGMA page_count')).scalar()
    size = db.session.execute(text('PRAGMA page_size')).scalar()
    if pages and size:
        click.echo(f'Размер БД: {pages * size / 1024 / 1024:.1f} МБ')


@click.command('archive-rebuild')
@with_appcontext
def archive_rebuild():
    """Заполняет архив по всем сохранённым выгрузкам.

    Нужно один раз после включения каталога: до этого архив наполнялся
    только новыми импортами и не знал о прошлых сессиях.
    """
    from datetime import datetime as _dt

    ExtensionArchive.query.delete()
    db.session.commit()

    entries = {}
    sessions = UploadSession.query.order_by(UploadSession.session_date, UploadSession.id).all()
    created = 0

    for session in sessions:
        when = session.created_at or _dt.utcnow()
        rows = (
            db.session.query(
                Extension1C.unique_id, Extension1C.name,
                Extension1C.synonym, Extension1C.version,
            )
            .filter(Extension1C.session_id == session.id)
            .all()
        )
        for unique_id, name, synonym, version in rows:
            key = (unique_id, session.node_id)
            entry = entries.get(key)
            if entry is None:
                entry = ExtensionArchive(
                    unique_id=unique_id,
                    node_id=session.node_id,
                    name=name,
                    synonym=synonym,
                    last_version=version,
                    first_seen=when,
                    last_seen=when,
                )
                db.session.add(entry)
                entries[key] = entry
                created += 1
            else:
                entry.name = name
                entry.synonym = synonym
                entry.last_version = version or entry.last_version
                entry.last_seen = when

    db.session.commit()
    click.echo(f'Записей в архиве: {created}')
