# -*- coding: utf-8 -*-
"""Ноды — информационные базы, с которых приходят шаблоны."""
import shutil

from flask import current_app, jsonify, request, abort

from ..db import db
from ..models import Node, TemplateFile
from ..storage import full_path, slug, storage_dir
from . import api


def get_or_create_node(name):
    name = (name or '').strip()
    if not name:
        return None
    node = Node.query.filter_by(name=name).first()
    if node is None:
        node = Node(name=name)
        db.session.add(node)
        db.session.flush()
    return node


@api.get('/nodes')
def list_nodes():
    nodes = Node.query.order_by(Node.name).all()
    return jsonify([node.to_dict() for node in nodes])


@api.post('/nodes')
def create_node():
    payload = request.get_json(silent=True) or {}
    name = (payload.get('name') or '').strip()

    if not name:
        return jsonify({'error': 'Не указано имя ноды', 'code': 'no_name'}), 400

    if Node.query.filter_by(name=name).first():
        return jsonify({'error': 'Такая нода уже есть', 'code': 'exists'}), 409

    node = Node(name=name, description=(payload.get('description') or '').strip())
    db.session.add(node)
    db.session.commit()

    return jsonify(node.to_dict()), 201


@api.delete('/nodes/<int:node_id>')
def delete_node(node_id):
    """Удаляет ноду вместе с её шаблонами.

    Файлы на диске тоже удаляются: иначе после удаления ноды в хранилище
    остаются мегабайты мусора, до которых уже нет ссылок.
    """
    node = db.session.get(Node, node_id)
    if node is None:
        abort(404)

    rows = TemplateFile.query.filter_by(node_id=node.id).all()
    files_removed = 0

    for row in rows:
        if not row.rel_path:
            continue
        try:
            path = full_path(row.rel_path)
            if path.exists():
                path.unlink()
                files_removed += 1
        except OSError:
            current_app.logger.warning('Не удалось удалить файл %s', row.rel_path)

    # каталог ноды целиком: старые файлы лежат в <нода>/<дата>,
    # новые — в <категория>/<нода>/<дата>
    try:
        shutil.rmtree(storage_dir() / slug(node.name), ignore_errors=True)
        for category_dir in storage_dir().iterdir():
            if category_dir.is_dir():
                shutil.rmtree(category_dir / slug(node.name), ignore_errors=True)
    except OSError:
        pass

    name = node.name
    TemplateFile.query.filter_by(node_id=node.id).delete()
    db.session.delete(node)
    db.session.commit()

    current_app.logger.info('Удалена нода %s: файлов %s', name, files_removed)

    return jsonify({'deleted': node_id, 'name': name, 'files_removed': files_removed})
