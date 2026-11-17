# -*- coding: utf-8 -*-
"""Заметки к нодам и расширениям."""
from flask import Blueprint, jsonify, request

from ..audit import log_action
from ..auth import current_user_name
from ..db import db
from ..models import Note

bp = Blueprint('notes', __name__, url_prefix='/notes')

ENTITY_TYPES = {'node', 'extension'}
MAX_LENGTH = 2000


@bp.get('')
def list_notes():
    query = Note.query
    entity_type = request.args.get('entity_type')
    if entity_type in ENTITY_TYPES:
        query = query.filter_by(entity_type=entity_type)
    return jsonify([note.to_dict() for note in query.all()])


@bp.put('')
def upsert_note():
    data = request.get_json(silent=True) or {}
    entity_type = (data.get('entity_type') or '').strip()
    entity_key = str(data.get('entity_key') or '').strip()
    text = (data.get('text') or '').strip()

    if entity_type not in ENTITY_TYPES:
        return jsonify({'error': 'Неизвестный тип объекта', 'code': 'validation_error'}), 400
    if not entity_key:
        return jsonify({'error': 'Не указан объект', 'code': 'validation_error'}), 400
    if len(text) > MAX_LENGTH:
        return jsonify({'error': f'Заметка длиннее {MAX_LENGTH} символов', 'code': 'validation_error'}), 400

    note = Note.query.filter_by(entity_type=entity_type, entity_key=entity_key).first()

    if not text:
        if note:
            db.session.delete(note)
            db.session.commit()
            log_action('note.delete', entity_type, None, {'key': entity_key})
        return jsonify({'success': True, 'data': None})

    if note is None:
        note = Note(entity_type=entity_type, entity_key=entity_key, text=text)
        db.session.add(note)
    else:
        note.text = text
    note.author = current_user_name()

    db.session.commit()
    log_action('note.save', entity_type, note.id, {'key': entity_key})
    return jsonify({'success': True, 'data': note.to_dict()})
