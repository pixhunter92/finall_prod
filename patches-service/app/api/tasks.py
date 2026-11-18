# -*- coding: utf-8 -*-
"""Задания на установку расширений.

Сайт создаёт задание на ноду, расширение 1С забирает его вручную
по кнопке, устанавливает и присылает отчёт. Автоматической установки нет.
"""
import hashlib
from datetime import datetime
from io import BytesIO

from flask import Blueprint, jsonify, request, send_file
from werkzeug.datastructures import FileStorage

from ..audit import log_action
from ..auth import admin_required, authenticated_required, current_user_name
from ..db import db
from ..models import InstallTask, Node, PatchFile
from ..services import save_patch_file

bp = Blueprint('tasks', __name__, url_prefix='/tasks')

STATUSES = ('pending', 'installed', 'failed')


def _file_path(record):
    from pathlib import Path

    from flask import current_app

    storage = Path(current_app.config['PATCHES_DIR'])
    return storage / (record.rel_path or record.stored_name)


@bp.get('')
@authenticated_required
def list_tasks():
    query = InstallTask.query

    node_id = request.args.get('node_id', type=int)
    if node_id:
        query = query.filter(InstallTask.node_id == node_id)

    status = request.args.get('status')
    if status:
        query = query.filter(InstallTask.status == status)

    rows = query.order_by(InstallTask.created_at.desc()).limit(200).all()
    return jsonify([row.to_dict() for row in rows])


@bp.post('/delete')
@admin_required
def create_delete_tasks():
    """Задание на удаление расширения с нод.

    Файл не нужен: расширение ищется на ноде по имени.
    """
    payload = request.get_json(silent=True) or request.form

    name = (payload.get('extension_name') or '').strip()
    if not name:
        return jsonify({'error': 'Укажите имя расширения', 'code': 'validation_error'}), 400

    version = (payload.get('version') or '').strip() or None

    raw_ids = payload.getlist('node_ids') if hasattr(payload, 'getlist') else payload.get('node_ids')
    if isinstance(raw_ids, str):
        raw_ids = [chunk.strip() for chunk in raw_ids.split(',')]

    node_ids = []
    for value in raw_ids or []:
        value = str(value).strip()
        if value.isdigit():
            node_ids.append(int(value))

    if not node_ids:
        return jsonify({'error': 'Отметьте хотя бы одну ноду', 'code': 'validation_error'}), 400

    nodes = Node.query.filter(Node.id.in_(node_ids)).all()
    if not nodes:
        return jsonify({'error': 'Ноды не найдены', 'code': 'not_found'}), 404

    author = current_user_name()
    created, skipped = [], []

    for node in nodes:
        duplicate = InstallTask.query.filter_by(
            node_id=node.id, kind='delete', extension_name=name, status='pending').first()

        if duplicate:
            skipped.append(node.name)
            continue

        task = InstallTask(
            node_id=node.id,
            kind='delete',
            extension_name=name,
            version=version,
            status='pending',
            created_by=author,
        )
        db.session.add(task)
        created.append(task)

    db.session.commit()

    log_action('task.create', 'task', created[0].id if created else nodes[0].id, {
        'kind': 'delete',
        'extension': name,
        'nodes': [node.name for node in nodes],
    })

    return jsonify({
        'success': True,
        'created': len(created),
        'skipped': len(skipped),
        'skipped_nodes': skipped,
        'data': [task.to_dict() for task in created],
    })


@bp.post('')
@admin_required
def create_tasks():
    upload = request.files.get('file')
    if upload is None or not upload.filename:
        return jsonify({'error': 'Выберите файл .cfe', 'code': 'validation_error'}), 400

    name = (request.form.get('extension_name') or '').strip()
    if not name:
        name = upload.filename.rsplit('.', 1)[0]
    version = (request.form.get('version') or '').strip() or None

    raw_ids = request.form.getlist('node_ids')
    if len(raw_ids) == 1 and ',' in raw_ids[0]:
        raw_ids = raw_ids[0].split(',')

    node_ids = []
    for value in raw_ids:
        value = str(value).strip()
        if value.isdigit():
            node_ids.append(int(value))
    if not node_ids:
        return jsonify({'error': 'Отметьте хотя бы одну ноду', 'code': 'validation_error'}), 400

    nodes = Node.query.filter(Node.id.in_(node_ids)).all()
    if not nodes:
        return jsonify({'error': 'Ноды не найдены', 'code': 'not_found'}), 404

    data = upload.read()
    if not data:
        return jsonify({'error': 'Файл пустой', 'code': 'validation_error'}), 400

    author = current_user_name()
    digest = hashlib.sha256(data).hexdigest()
    created = []
    skipped = []

    for node in nodes:
        # Такое же задание уже ждёт установки — второе не создаём,
        # иначе на ноде появляются два одинаковых пункта.
        duplicate = (
            db.session.query(InstallTask.id)
            .join(PatchFile, InstallTask.patch_file_id == PatchFile.id)
            .filter(
                InstallTask.node_id == node.id,
                InstallTask.status == 'pending',
                PatchFile.sha256 == digest,
            )
            .first()
        )
        if duplicate:
            skipped.append(node.name)
            continue

        record, error, _ = save_patch_file(
            FileStorage(stream=BytesIO(data), filename=upload.filename),
            name,
            node=node,
            version=version,
            comment='задание на установку',
            author=author,
        )
        if error:
            return jsonify({'error': error, 'code': 'validation_error'}), 400

        # связываем объектом, а не id: у новой записи id появится только
        # после flush, и patch_file_id остался бы пустым
        task = InstallTask(
            node_id=node.id,
            kind='install',
            patch_file=record,
            extension_name=name,
            version=version,
            status='pending',
            created_by=author,
        )
        db.session.add(task)
        created.append(task)

    db.session.commit()

    if created:
        log_action('task.create', 'task', created[0].id, {
            'extension': name,
            'nodes': [node.name for node in nodes],
        })
    else:
        log_action('task.skip', 'task', nodes[0].id, {
            'extension': name,
            'reason': 'такое задание уже ждёт установки',
            'nodes': skipped,
        })
    return jsonify({
        'success': True,
        'created': len(created),
        'skipped': len(skipped),
        'skipped_nodes': skipped,
        'data': [task.to_dict() for task in created],
    })


@bp.get('/<int:task_id>/file')
@authenticated_required
def download_task_file(task_id):
    task = db.session.get(InstallTask, task_id)
    if not task or not task.patch_file:
        return jsonify({'error': 'Файл задания не найден', 'code': 'not_found'}), 404

    path = _file_path(task.patch_file)
    if not path.exists():
        return jsonify({'error': 'Файл потерян на диске', 'code': 'not_found'}), 404

    return send_file(path, as_attachment=True, download_name=task.patch_file.original_name)


@bp.post('/<int:task_id>/result')
@admin_required
def report_result(task_id):
    task = db.session.get(InstallTask, task_id)
    if not task:
        return jsonify({'error': 'Задание не найдено', 'code': 'not_found'}), 404

    data = request.get_json(silent=True) or {}
    status = (data.get('status') or 'installed').strip().lower()
    if status not in ('installed', 'deleted', 'failed'):
        return jsonify({
            'error': 'Статус должен быть installed, deleted или failed',
            'code': 'validation_error',
        }), 400

    # старые версии расширения отчитывались об удалении как installed —
    # приводим к deleted, чтобы в списке не было «Установлено» после удаления
    if status == 'installed' and task.kind == 'delete':
        status = 'deleted'

    task.status = status
    task.message = (data.get('message') or '').strip()[:2000] or None
    task.processed_at = datetime.utcnow()
    db.session.commit()

    log_action('task.result', 'task', task.id, {
        'extension': task.extension_name,
        'status': status,
    })
    return jsonify({'success': True, 'data': task.to_dict()})


@bp.delete('/<int:task_id>')
@admin_required
def delete_task(task_id):
    task = db.session.get(InstallTask, task_id)
    if not task:
        return jsonify({'error': 'Задание не найдено', 'code': 'not_found'}), 404

    db.session.delete(task)
    db.session.commit()
    log_action('task.delete', 'task', task_id, {'extension': task.extension_name})
    return jsonify({'success': True})
