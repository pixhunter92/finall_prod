# -*- coding: utf-8 -*-
"""Приём выгрузки от расширения 1С.

Один запрос может содержать и манифест (JSON), и сами файлы расширений:
    file     — JSON со списком расширений
    patches  — один или несколько файлов .cfe/.cfu (необязательно)

Файл привязывается к расширению по имени: основа имени файла должна
совпасть с именем расширения из манифеста. Если в манифесте ровно одно
расширение, файл привязывается к нему без угадывания.
"""
import json
import logging
import os

from io import BytesIO

from flask import Blueprint, current_app, jsonify, request

from ..audit import log_action
from ..auth import current_user_name
from ..db import db
from ..models import Node
from ..services import extract_extensions, import_extensions, save_patch_file

logger = logging.getLogger(__name__)
bp = Blueprint('imports', __name__, url_prefix='/import')


def _match_extension(filename, items):
    """Находит расширение для файла: точное совпадение основы имени, иначе
    единственное расширение в манифесте."""
    stem = os.path.splitext(os.path.basename(filename or ''))[0].lower()
    by_name = {
        item['Имя']: item
        for item in items
        if isinstance(item, dict) and item.get('Имя')
    }
    for name, item in by_name.items():
        if name.lower() == stem:
            return name, item
    if len(by_name) == 1:
        name = next(iter(by_name))
        return name, by_name[name]
    return None, None


def _payload_stream():
    """Возвращает поток с JSON выгрузки из любого разумного места.

    1С присылает его полем file в multipart. Но клиент может положить
    данные и в другое поле или прислать тело целиком — принимаем все
    варианты, чтобы выгрузка не падала из-за имени поля.
    """
    upload = request.files.get('file')
    if upload is not None:
        return upload

    for key in request.files:
        return request.files[key]

    for key in request.form:
        value = request.form[key]
        if value and value.strip().startswith('{'):
            return BytesIO(value.encode('utf-8'))

    raw = request.get_data(cache=True)
    if raw and raw.lstrip().startswith(b'{'):
        return BytesIO(raw)

    return None


@bp.post('')
def import_data():
    upload = _payload_stream()

    if upload is None:
        details = {
            'content_type': request.content_type,
            'content_length': request.content_length,
            'files': list(request.files.keys()),
            'form': list(request.form.keys()),
        }
        current_app.logger.warning('Импорт без данных: %s', details)
        return jsonify({
            'error': 'Нет файла',
            'code': 'validation_error',
            'details': details,
        }), 400

    node_id = request.form.get('node_id')
    if not node_id:
        return jsonify({'error': 'Выберите ноду', 'code': 'validation_error'}), 400

    node = db.session.get(Node, int(node_id)) if str(node_id).isdigit() else None
    if not node:
        return jsonify({'error': 'Нода не найдена', 'code': 'not_found'}), 404

    try:
        raw = upload.read().decode('utf-8-sig')
        payload = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        logger.warning('Некорректный JSON от ноды %s: %s', node.name, error)
        return jsonify({
            'error': 'Файл не является корректным JSON в кодировке UTF-8',
            'code': 'invalid_json',
        }), 400

    items = extract_extensions(payload)
    if not items:
        return jsonify({'error': 'В файле нет расширений', 'code': 'empty_payload'}), 400

    mode = current_app.config.get('IMPORT_SESSION_MODE', 'replace')
    try:
        session, imported = import_extensions(node, items, upload.filename or '', mode=mode)
    except Exception:
        db.session.rollback()
        logger.exception('Ошибка импорта для ноды %s', node.name)
        return jsonify({'error': 'Не удалось сохранить выгрузку', 'code': 'import_failed'}), 500

    # Файлы расширений, если 1С их прислала вместе с манифестом
    saved, skipped = [], []
    patch_uploads = request.files.getlist('patches')
    if patch_uploads:
        logger.info('Импорт от ноды %s: получено файлов %s', node.name, len(patch_uploads))
    else:
        logger.info('Импорт от ноды %s: файлы не переданы', node.name)
    for patch in patch_uploads:
        name, item = _match_extension(patch.filename, items)
        if not name:
            skipped.append({
                'file': patch.filename,
                'reason': 'нет расширения с таким именем',
            })
            continue

        version = (item.get('Версия') or '').strip()
        record, error, created = save_patch_file(
            patch, name, node=node, version=version,
            comment='из выгрузки 1С', author=current_user_name(),
        )
        if error:
            skipped.append({'file': patch.filename, 'reason': error})
            continue
        db.session.flush()  # нужен id до коммита
        saved.append({
            'file': record.original_name,
            'extension': name,
            'version': version,
            'id': record.id,
            'created': created,
        })

    if patch_uploads:
        db.session.commit()
        log_action('import.files', 'session', session.id, {
            'node': node.name, 'saved': len(saved), 'skipped': len(skipped),
        })

    log_action('import.create', 'session', session.id, {
        'node': node.name,
        'imported': imported,
        'file': upload.filename,
        'mode': mode,
    })
    return jsonify({
        'success': True,
        'imported': imported,
        'session_id': session.id,
        'patches_saved': saved,
        'patches_skipped': skipped,
    })
