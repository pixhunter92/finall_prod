# -*- coding: utf-8 -*-
"""Приём, список и скачивание файлов шаблонов."""
import json
from datetime import date, datetime

from flask import jsonify, request, send_file, abort

from ..auth import current_user_name
from ..db import db
from ..models import Node, TemplateFile
from ..storage import full_path, read_bytes, save_file, sha_of
from . import api
from .nodes import get_or_create_node


def _allowed_ext(filename):
    ext = (filename.rsplit('.', 1)[-1] if '.' in filename else '').lower()
    return ext


def _latest_rows(query):
    """Оставляет последнюю версию для каждой пары (нода, имя шаблона)."""
    latest = {}

    for row in query.order_by(TemplateFile.uploaded_at.desc(), TemplateFile.id.desc()):
        key = (row.node_id, row.name)
        if key not in latest:
            latest[key] = row

    return sorted(latest.values(), key=lambda item: (item.node.name, item.name))


DEFAULT_LIMIT = 200
MAX_LIMIT = 1000


@api.get('/templates')
def list_templates():
    """Список шаблонов с постраничной выдачей.

    Раньше отдавался весь список: почти тысяча записей и больше мегабайта
    на каждый запрос. Теперь limit/offset, а общее число — в заголовке
    X-Total-Count.
    """
    node_id = request.args.get('node_id', type=int)
    name = (request.args.get('name') or '').strip()
    category = (request.args.get('category') or 'shmd').strip()
    want_history = request.args.get('history') == '1'

    limit = request.args.get('limit', type=int) or DEFAULT_LIMIT
    limit = max(1, min(limit, MAX_LIMIT))
    offset = max(0, request.args.get('offset', type=int) or 0)

    query = TemplateFile.query

    if category:
        query = query.filter_by(category=category)
    if node_id:
        query = query.filter_by(node_id=node_id)
    if name:
        query = query.filter(TemplateFile.name.ilike(f'%{name}%'))

    if want_history:
        rows = query.order_by(TemplateFile.uploaded_at.desc(), TemplateFile.id.desc()).all()
    else:
        rows = _latest_rows(query)

    total = len(rows)
    page = rows[offset:offset + limit]

    response = jsonify([row.to_dict() for row in page])
    response.headers['X-Total-Count'] = str(total)
    response.headers['X-Limit'] = str(limit)
    response.headers['X-Offset'] = str(offset)

    return response


@api.get('/templates/<int:file_id>/history')
def template_history(file_id):
    row = db.session.get(TemplateFile, file_id)
    if row is None:
        abort(404)

    rows = (TemplateFile.query
            .filter_by(node_id=row.node_id, name=row.name)
            .order_by(TemplateFile.uploaded_at.desc(), TemplateFile.id.desc())
            .all())

    return jsonify([item.to_dict() for item in rows])


@api.post('/templates/missing')
def missing_files():
    """Предварительная проверка: какие файлы надо отправлять."""
    payload = request.get_json(silent=True) or {}
    raw_node_id = str(payload.get('node_id') or '').strip()
    node_id = int(raw_node_id) if raw_node_id.isdigit() else None

    node = get_or_create_node(payload.get('node'), node_id)

    if node is None:
        return jsonify({'error': 'Не указана нода', 'code': 'no_node'}), 400

    db.session.commit()

    category = (payload.get('category') or 'shmd').strip()

    known = {row.sha256 for row in TemplateFile.query.filter_by(
        node_id=node.id, category=category).all() if row.sha256}

    items = payload.get('files') or []
    needed, skipped = [], []

    for item in items:
        digest = (item or {}).get('sha256') or ''
        if not digest:
            needed.append(item)
        elif digest in known:
            skipped.append(digest)
        else:
            needed.append(item)

    return jsonify({
        'node_id': node.id,
        'needed': needed,
        'skipped': skipped,
        'known': len(known),
        'total': len(items),
    })


@api.post('/templates')
def upload_templates():
    """Загрузка пачкой: поле node, поле meta (JSON) и файлы в files."""
    raw_node_id = (request.form.get('node_id') or '').strip()
    node_id = int(raw_node_id) if raw_node_id.isdigit() else None

    node = get_or_create_node(request.form.get('node'), node_id)

    if node is None:
        return jsonify({'error': 'Не указана нода', 'code': 'no_node'}), 400

    category = (request.form.get('category') or 'shmd').strip()

    try:
        meta = json.loads(request.form.get('meta') or '[]')
    except ValueError:
        return jsonify({'error': 'Поле meta не разбирается как JSON', 'code': 'bad_meta'}), 400

    if not isinstance(meta, list):
        return jsonify({'error': 'meta должен быть списком', 'code': 'bad_meta'}), 400

    by_filename = {(item.get('filename') or ''): item for item in meta if isinstance(item, dict)}
    uploads = request.files.getlist('files')

    if not uploads:
        return jsonify({'error': 'Не переданы файлы', 'code': 'no_files'}), 400

    created, skipped, errors = [], [], []
    limit = request.max_content_length

    for upload in uploads:
        filename = upload.filename or ''
        ext = _allowed_ext(filename)

        if ext not in _allowed():
            errors.append({'filename': filename, 'error': 'Такое расширение не принимается'})
            continue

        data = read_bytes(upload)
        size = len(data)

        if size == 0:
            errors.append({'filename': filename, 'error': 'Пустой файл'})
            continue
        if size > _max_bytes():
            errors.append({'filename': filename, 'error': 'Файл слишком большой'})
            continue

        digest = sha_of(data)
        item = by_filename.get(filename) or {}
        name = (item.get('name') or filename).strip()

        exists = TemplateFile.query.filter_by(
            node_id=node.id, category=category, name=name, sha256=digest).first()

        if exists is not None:
            skipped.append(name)
            continue

        upload.stream.seek(0)
        rel_path = save_file(upload, node.name, name, ext, digest, date.today(), category)

        row = TemplateFile(
            node_id=node.id,
            category=category,
            name=name,
            kind=(item.get('kind') or '')[:60],
            author=(item.get('author') or '')[:150],
            comment=item.get('comment') or '',
            changed_at=(item.get('changed_at') or '')[:30],
            version_label=(item.get('version_label') or '')[:100],
            archived=bool(item.get('archived')),
            original_name=filename[:255],
            ext=ext,
            size_bytes=size,
            sha256=digest,
            rel_path=rel_path,
            uploaded_on=date.today(),
            uploaded_at=datetime.utcnow(),
            uploaded_by=current_user_name(),
        )

        db.session.add(row)
        created.append(name)

    db.session.commit()

    return jsonify({
        'node_id': node.id,
        'created': len(created),
        'skipped': len(skipped),
        'errors': errors,
        'names': created,
    }), 201 if created else 200


def _allowed():
    from flask import current_app
    return current_app.config['TEMPLATE_ALLOWED_EXT']


def _max_bytes():
    from flask import current_app
    return current_app.config['TEMPLATE_MAX_BYTES']


@api.get('/templates/<int:file_id>/file')
def download_file(file_id):
    """Скачивание файла шаблона — доступно без входа."""
    row = db.session.get(TemplateFile, file_id)
    if row is None or not row.rel_path:
        abort(404)

    path = full_path(row.rel_path)
    if not path.exists():
        abort(404)

    return send_file(path, as_attachment=True, download_name=row.original_name)
