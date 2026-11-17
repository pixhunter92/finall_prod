# -*- coding: utf-8 -*-
"""Правила проверок (эталон) и их результаты."""
from flask import Blueprint, jsonify, request

from ..audit import log_action
from ..db import db
from ..models import CheckRule
from ..services import evaluate_checks, extension_history

bp = Blueprint('checks', __name__, url_prefix='/checks')

KINDS = {'must_exist', 'must_not_exist', 'min_version'}


def _validate(data):
    title = (data.get('title') or '').strip()
    kind = (data.get('kind') or '').strip()
    pattern = (data.get('pattern') or '').strip()
    version = (data.get('version') or '').strip()

    if not title:
        return None, 'Укажите название правила'
    if kind not in KINDS:
        return None, f'Неизвестный тип правила: {kind}'
    if not pattern:
        return None, 'Укажите имя расширения или его часть'
    if kind == 'min_version' and not version:
        return None, 'Для проверки версии укажите минимальную версию'

    return {
        'title': title,
        'kind': kind,
        'pattern': pattern,
        'version': version or None,
        'enabled': bool(data.get('enabled', True)),
    }, None


@bp.get('')
def list_rules():
    rules = CheckRule.query.order_by(CheckRule.id).all()
    return jsonify([rule.to_dict() for rule in rules])


@bp.post('')
def create_rule():
    payload, error = _validate(request.get_json(silent=True) or {})
    if error:
        return jsonify({'error': error, 'code': 'validation_error'}), 400

    rule = CheckRule(**payload)
    db.session.add(rule)
    db.session.commit()
    log_action('check.create', 'check', rule.id, {'title': rule.title, 'kind': rule.kind})
    return jsonify({'success': True, 'data': rule.to_dict()})


@bp.put('/<int:rule_id>')
def update_rule(rule_id):
    rule = db.session.get(CheckRule, rule_id)
    if not rule:
        return jsonify({'error': 'Правило не найдено', 'code': 'not_found'}), 404

    payload, error = _validate(request.get_json(silent=True) or {})
    if error:
        return jsonify({'error': error, 'code': 'validation_error'}), 400

    for field, value in payload.items():
        setattr(rule, field, value)
    db.session.commit()
    log_action('check.update', 'check', rule.id, {'title': rule.title})
    return jsonify({'success': True, 'data': rule.to_dict()})


@bp.delete('/<int:rule_id>')
def delete_rule(rule_id):
    rule = db.session.get(CheckRule, rule_id)
    if not rule:
        return jsonify({'error': 'Правило не найдено', 'code': 'not_found'}), 404

    title = rule.title
    db.session.delete(rule)
    db.session.commit()
    log_action('check.delete', 'check', rule_id, {'title': title})
    return jsonify({'success': True})


@bp.get('/results')
def results():
    return jsonify(evaluate_checks())


@bp.get('/history')
def history():
    return jsonify(extension_history(
        unique_id=request.args.get('unique_id'),
        name=request.args.get('name'),
        node_id=request.args.get('node_id', type=int),
    ))
