# -*- coding: utf-8 -*-
"""Файлы патчей: загрузка, список версий, скачивание.

Файл принадлежит ноде и хранится в дереве <нода>/<ГГГГ-ММ-ДД>/. Дата —
фактическая дата загрузки: файл могли прислать позже самой выгрузки.
Скачивание требует входа: это бинарники, а не справочник.
"""
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, send_file

from ..audit import log_action
from ..auth import admin_required, authenticated_required, current_user_name
from ..db import db
from ..models import Node, PatchFile
from ..services import build_patches_zip, collect_patch_files, save_patch_file

bp = Blueprint('patches', __name__, url_prefix='/patches')


def _storage():
    path = Path(current_app.config['PATCHES_DIR'])
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cleanup_empty_dirs(path):
    """Убирает опустевшие каталоги ноды и даты после удаления файла."""
    storage = _storage().resolve()
    parent = path.parent
    while parent.resolve() != storage and storage in parent.resolve().parents:
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent


def _file_path(record):
    """Путь на диске: новое дерево, либо старое плоское хранение."""
    storage = _storage()
    if record.rel_path:
        return storage / record.rel_path
    return storage / record.stored_name


@bp.get('')
def list_patches():
    query = PatchFile.query

    name = request.args.get('extension_name')
    if name:
        query = query.filter(PatchFile.extension_name == name)

    node_id = request.args.get('node_id', type=int)
    if node_id:
        query = query.filter(PatchFile.node_id == node_id)

    limit = min(request.args.get('limit', type=int, default=200) or 200, 500)
    rows = query.order_by(PatchFile.uploaded_at.desc()).limit(limit).all()
    return jsonify([row.to_dict() for row in rows])


@bp.post('')
@admin_required
def upload_patch():
    upload = request.files.get('file')
    extension_name = (request.form.get('extension_name') or '').strip()
    if not extension_name:
        return jsonify({'error': 'Укажите расширение', 'code': 'validation_error'}), 400

    node = None
    node_id = request.form.get('node_id')
    if node_id:
        node = db.session.get(Node, int(node_id)) if str(node_id).isdigit() else None
        if node is None:
            return jsonify({'error': 'Нода не найдена', 'code': 'not_found'}), 404

    record, error, created = save_patch_file(
        upload,
        extension_name,
        node=node,
        version=request.form.get('version'),
        comment=request.form.get('comment'),
        author=current_user_name(),
    )
    if error:
        db.session.rollback()
        return jsonify({'error': error, 'code': 'validation_error'}), 400

    db.session.commit()
    if created:
        log_action('patch.upload', 'patch', record.id, {
            'extension': extension_name,
            'version': record.version,
            'file': record.original_name,
            'node': node.name if node else '',
        })
    return jsonify({
        'success': True,
        'created': created,
        'message': None if created else 'Такой файл уже загружен для этой ноды',
        'data': record.to_dict(),
    })


def _normalize_hash(value):
    """Приводит хеш к hex-виду.

    1С присылает base64 (ей так проще), hex тоже принимаем: сравнивать
    иначе нельзя — в базе хеш хранится в hex.
    """
    import base64
    import binascii

    text = value.strip()
    if len(text) == 64 and all(char in '0123456789abcdefABCDEF' for char in text):
        return text.lower()

    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        return None

    return raw.hex() if len(raw) == 32 else None


@bp.post('/missing')
@authenticated_required
def missing_files():
    """Возвращает хеши файлов, которых ещё нет у ноды.

    1С считает sha256 каждого расширения и спрашивает, что отправлять:
    так при ежедневной выгрузке передаются только изменившиеся файлы.
    Проверка идёт по паре «имя расширения + хеш»: одинаковые байты под
    другим именем считаются новым файлом.
    """
    data = request.get_json(silent=True) or {}
    raw_files = data.get('files')

    if not isinstance(raw_files, list) or not raw_files:
        return jsonify({'error': 'Список файлов пуст', 'code': 'validation_error'}), 400

    node_id = data.get('node_id')
    node = db.session.get(Node, int(node_id)) if str(node_id).isdigit() else None
    if node is None:
        return jsonify({'error': 'Нода не найдена', 'code': 'not_found'}), 404

    known = {
        (name, (sha or '').lower())
        for name, sha in db.session.query(PatchFile.extension_name, PatchFile.sha256)
        .filter(PatchFile.node_id == node.id)
        .all()
    }

    needed = []
    seen = set()
    already = 0

    for item in raw_files:
        if not isinstance(item, dict):
            continue
        name = str(item.get('name') or '').strip()
        raw_hash = str(item.get('sha256') or '').strip()
        if not name or not raw_hash:
            continue

        normalized = _normalize_hash(raw_hash)
        if normalized is None:
            # не понимаем формат — просим файл, чтобы не потерять его
            if raw_hash not in seen:
                seen.add(raw_hash)
                needed.append(raw_hash)
            continue

        if (name, normalized) in known:
            already += 1
            continue
        if normalized in seen:
            continue

        seen.add(normalized)
        needed.append(raw_hash)

    return jsonify({
        'needed': needed,
        'known': already,
        'total': len(raw_files),
    })


@bp.post('/download-zip')
def download_zip():
    """Скачивание файлов нескольких расширений одним архивом — без входа."""
    from datetime import datetime

    data = request.get_json(silent=True) or {}
    names = data.get('names') or []
    if not isinstance(names, list) or not names:
        return jsonify({'error': 'Не выбрано ни одного расширения', 'code': 'validation_error'}), 400

    node_id = data.get('node_id')
    node_id = int(node_id) if str(node_id).isdigit() else None

    records = collect_patch_files(names, node_id=node_id)
    if not records:
        return jsonify({
            'error': 'У выбранных расширений нет загруженных файлов',
            'code': 'not_found',
        }), 404

    archive = build_patches_zip(records, current_app.config['PATCHES_DIR'])
    if archive is None:
        return jsonify({'error': 'Файлы не найдены на диске', 'code': 'not_found'}), 404

    stamp = datetime.now().strftime('%Y%m%d_%H%M')
    return send_file(
        archive,
        mimetype='application/zip',
        as_attachment=True,
        download_name=f'patches_{stamp}.zip',
    )


@bp.get('/<int:patch_id>/download')
def download_patch(patch_id):
    """Скачивание файла расширения — доступно без входа."""

    record = db.session.get(PatchFile, patch_id)
    if not record:
        return jsonify({'error': 'Файл не найден', 'code': 'not_found'}), 404

    path = _file_path(record)
    if not path.exists():
        return jsonify({'error': 'Файл потерян на диске', 'code': 'not_found'}), 404

    return send_file(path, as_attachment=True, download_name=record.original_name)


@bp.put('/<int:patch_id>')
@admin_required
def update_patch(patch_id):
    """Правка описания файла: версия и комментарий."""
    record = db.session.get(PatchFile, patch_id)
    if not record:
        return jsonify({'error': 'Файл не найден', 'code': 'not_found'}), 404

    data = request.get_json(silent=True) or {}

    if 'version' in data:
        record.version = (data.get('version') or '').strip() or None

    if 'comment' in data:
        comment = (data.get('comment') or '').strip()
        if len(comment) > 2000:
            return jsonify({
                'error': 'Комментарий длиннее 2000 символов',
                'code': 'validation_error',
            }), 400
        record.comment = comment or None

    db.session.commit()
    log_action('patch.update', 'patch', record.id, {
        'extension': record.extension_name,
        'version': record.version,
    })
    return jsonify({'success': True, 'data': record.to_dict()})


@bp.delete('/<int:patch_id>')
@admin_required
def delete_patch(patch_id):
    record = db.session.get(PatchFile, patch_id)
    if not record:
        return jsonify({'error': 'Файл не найден', 'code': 'not_found'}), 404

    path = _file_path(record)
    db.session.delete(record)
    db.session.commit()
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    _cleanup_empty_dirs(path)

    log_action('patch.delete', 'patch', patch_id, {'extension': record.extension_name})
    return jsonify({'success': True})
