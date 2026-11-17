# -*- coding: utf-8 -*-
"""API расширений.

`bp` живёт под /api/extensions, а массовое переключение исторически
находится на /api/bulk-toggle — поэтому для него отдельный blueprint
без префикса.
"""
from datetime import date

from flask import Blueprint, jsonify, request

from ..audit import log_action
from ..db import db
from ..models import Extension1C, UploadSession
from ..services import extensions_for_node, update_stats

bp = Blueprint('extensions', __name__, url_prefix='/extensions')
bp_bulk = Blueprint('bulk', __name__)

EDITABLE_FIELDS = {
    'Имя': 'name',
    'Синоним': 'synonym',
    'Версия': 'version',
    'Назначение': 'purpose',
    'Активно': 'is_active',
    'БезопасныйРежим': 'safe_mode',
    'ЗащитаОтОпасныхДействий': 'protection_from_dangerous_actions',
    'ИспользоватьОсновныеРолиДляВсехПользователей': 'use_main_roles_for_all_users',
    'ИспользуетсяВРаспределеннойИнформационнойБазе': 'used_in_distributed_infobase',
    'ГлавныйУзел': 'main_node',
}


def _paginate(rows, limit, offset):
    if offset:
        rows = rows[offset:]
    if limit:
        rows = rows[:limit]
    return rows


@bp.get('')
def list_extensions():
    session_id = request.args.get('session_id', type=int)
    node_id = request.args.get('node_id', type=int)
    limit = request.args.get('limit', type=int)
    offset = request.args.get('offset', type=int, default=0)

    if session_id:
        query = Extension1C.query.filter_by(session_id=session_id).order_by(Extension1C.name)
        if offset:
            query = query.offset(offset)
        if limit:
            query = query.limit(limit)
        return jsonify([e.to_dict() for e in query.all()])

    if node_id:
        rows = extensions_for_node(node_id)
        return jsonify([e.to_dict() for e in _paginate(rows, limit, offset)])

    query = Extension1C.query.order_by(Extension1C.name)
    if offset:
        query = query.offset(offset)
    if limit:
        query = query.limit(limit)
    return jsonify([e.to_dict() for e in query.all()])


@bp.post('')
def add_extension():
    data = request.get_json(silent=True) or {}
    session_id = data.get('session_id')
    node_id = data.get('node_id')

    if not session_id:
        if not node_id:
            return jsonify({'error': 'Укажите ноду или сессию', 'code': 'validation_error'}), 400
        today = date.today()
        session = UploadSession.query.filter_by(node_id=node_id, session_date=today).first()
        if not session:
            session = UploadSession(
                node_id=node_id, session_date=today, description='Автосоздано', file_name=''
            )
            db.session.add(session)
            db.session.flush()
        session_id = session.id

    import uuid as _uuid
    ext = Extension1C(
        session_id=session_id,
        unique_id=data.get('УникальныйИдентификатор') or str(_uuid.uuid4()),
        name=data.get('Имя', ''),
        synonym=data.get('Синоним', ''),
        version=data.get('Версия', ''),
        purpose=data.get('Назначение', ''),
        is_active=data.get('Активно', True),
        safe_mode=data.get('БезопасныйРежим', False),
        protection_from_dangerous_actions=data.get('ЗащитаОтОпасныхДействий', False),
        use_main_roles_for_all_users=data.get('ИспользоватьОсновныеРолиДляВсехПользователей', False),
        used_in_distributed_infobase=data.get('ИспользуетсяВРаспределеннойИнформационнойБазе', False),
        main_node=data.get('ГлавныйУзел'),
    )
    db.session.add(ext)
    db.session.commit()
    update_stats(session_id)
    log_action('extension.create', 'extension', ext.id, {'name': ext.name})
    return jsonify({'success': True, 'data': ext.to_dict()})


@bp.put('/<int:extension_id>')
def update_extension(extension_id):
    data = request.get_json(silent=True) or {}
    ext = db.session.get(Extension1C, extension_id)
    if not ext:
        return jsonify({'error': 'Не найдено', 'code': 'not_found'}), 404

    changed = {}
    for api_field, attr in EDITABLE_FIELDS.items():
        if api_field in data:
            setattr(ext, attr, data[api_field])
            changed[api_field] = data[api_field]

    db.session.commit()
    update_stats(ext.session_id)
    log_action('extension.update', 'extension', ext.id, {'fields': list(changed)})
    return jsonify({'success': True, 'data': ext.to_dict()})


@bp.delete('/<int:extension_id>')
def delete_extension(extension_id):
    ext = db.session.get(Extension1C, extension_id)
    if not ext:
        return jsonify({'error': 'Не найдено', 'code': 'not_found'}), 404

    session_id, name = ext.session_id, ext.name
    db.session.delete(ext)
    db.session.commit()
    update_stats(session_id)
    log_action('extension.delete', 'extension', extension_id, {'name': name})
    return jsonify({'success': True})


@bp.post('/bulk-delete')
def bulk_delete():
    ids = (request.get_json(silent=True) or {}).get('ids', [])
    if not ids:
        return jsonify({'error': 'Нет ID', 'code': 'validation_error'}), 400

    session_ids = {
        row.session_id
        for row in Extension1C.query.filter(Extension1C.id.in_(ids)).all()
    }
    deleted = Extension1C.query.filter(Extension1C.id.in_(ids)).delete(synchronize_session=False)
    db.session.commit()
    for session_id in session_ids:
        update_stats(session_id)
    log_action('extension.bulk_delete', 'extension', None, {'ids': len(ids), 'deleted': deleted})
    return jsonify({'success': True, 'deleted': deleted})


@bp_bulk.post('/bulk-toggle')
def bulk_toggle():
    data = request.get_json(silent=True) or {}
    ids = data.get('ids', [])
    activate = data.get('activate', True)
    if not ids:
        return jsonify({'error': 'Нет ID', 'code': 'validation_error'}), 400

    rows = Extension1C.query.filter(Extension1C.id.in_(ids)).all()
    session_ids = {row.session_id for row in rows}
    Extension1C.query.filter(Extension1C.id.in_(ids)).update(
        {'is_active': activate}, synchronize_session=False
    )
    db.session.commit()
    for session_id in session_ids:
        update_stats(session_id)
    log_action('extension.bulk_toggle', 'extension', None, {'ids': len(ids), 'activate': activate})
    return jsonify({'success': True, 'updated': len(rows)})
