# -*- coding: utf-8 -*-
"""API нод."""
import logging
from datetime import datetime

from flask import Blueprint, current_app, jsonify, request

from ..audit import log_action
from ..db import db
from ..models import Node
from ..services import freshness_map, human_age, node_status

logger = logging.getLogger(__name__)
bp = Blueprint('nodes', __name__, url_prefix='/nodes')


def _extensions_count_by_node():
    """Число расширений в последней сессии каждой ноды.

    Двумя запросами вместо двух на каждую ноду: раньше список из 19 баз
    тянул 19 отдельных выборок со всеми расширениями.
    """
    from sqlalchemy import func

    from ..models import Extension1C, UploadSession

    latest = {}

    sessions = (
        UploadSession.query
        .order_by(
            UploadSession.session_date.desc(),
            UploadSession.created_at.desc(),
            UploadSession.id.desc(),
        )
        .all()
    )

    for session in sessions:
        latest.setdefault(session.node_id, session.id)

    if not latest:
        return {}

    counts = (
        db.session.query(Extension1C.session_id, func.count(Extension1C.id))
        .filter(Extension1C.session_id.in_(list(latest.values())))
        .group_by(Extension1C.session_id)
        .all()
    )

    by_session = {session_id: count for session_id, count in counts}

    return {node_id: by_session.get(session_id, 0)
            for node_id, session_id in latest.items()}


@bp.get('')
def list_nodes():
    nodes = Node.query.order_by(Node.name).all()

    uploads = freshness_map()
    extensions = _extensions_count_by_node()
    now = datetime.utcnow()
    fresh_hours = current_app.config.get('FRESH_HOURS', 36)
    stale_days = current_app.config.get('STALE_DAYS', 7)

    result = []
    for node in nodes:
        item = node.to_dict()
        uploaded_at = uploads.get(node.id)
        hours = round((now - uploaded_at).total_seconds() / 3600, 1) if uploaded_at else None
        item['hours_ago'] = hours
        item['age'] = human_age(hours)
        item['freshness'] = node_status(hours, fresh_hours, stale_days)
        # сколько расширений в последней выгрузке ноды
        item['extensions'] = extensions.get(node.id, 0)
        result.append(item)
    return jsonify(result)


@bp.post('')
def create_node():
    data = request.get_json(silent=True) or {}
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'Имя ноды обязательно', 'code': 'validation_error'}), 400

    if Node.query.filter_by(name=name).first():
        return jsonify({'error': f'Нода "{name}" уже существует', 'code': 'conflict'}), 400

    node = Node(
        name=name,
        description=data.get('description', ''),
        host=data.get('host', ''),
        port=data.get('port', ''),
        is_active=data.get('is_active', True),
    )
    db.session.add(node)
    db.session.commit()
    log_action('node.create', 'node', node.id, {'name': node.name})
    return jsonify({'success': True, 'data': node.to_dict()})


def _snapshot_database(reason):
    """Делает копию базы перед разрушительным действием.

    Удаление ноды уносит её выгрузки и расширения, поэтому перед ним
    сохраняем состояние целиком — откатиться можно без ночного бэкапа.
    """
    import sqlite3
    from datetime import datetime
    from pathlib import Path

    from flask import current_app

    uri = str(current_app.config.get('SQLALCHEMY_DATABASE_URI', ''))
    if not uri.startswith('sqlite:///'):
        return None

    source = Path(uri.replace('sqlite:///', '', 1))
    if not source.exists():
        return None

    folder = source.parent / 'snapshots'
    folder.mkdir(exist_ok=True)

    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    target = folder / f'{source.stem}_{reason}_{stamp}.db'

    src = sqlite3.connect(source)
    dst = sqlite3.connect(target)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()

    # держим последние двадцать снимков
    for old in sorted(folder.glob('*.db'))[:-20]:
        old.unlink(missing_ok=True)

    return target


@bp.delete('/<int:node_id>')
def delete_node(node_id):
    node = db.session.get(Node, node_id)
    if not node:
        return jsonify({'error': 'Не найдено', 'code': 'not_found'}), 404

    name = node.name
    snapshot = _snapshot_database('before_node_delete')
    db.session.delete(node)
    db.session.commit()
    log_action('node.delete', 'node', node_id, {
        'name': name,
        'snapshot': snapshot.name if snapshot else '',
    })
    return jsonify({'success': True})
