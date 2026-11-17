# -*- coding: utf-8 -*-
"""Архив: всё, что когда-либо стояло на нодах."""
from flask import Blueprint, jsonify, request

from ..services import archive_files, build_archive

bp = Blueprint('archive', __name__, url_prefix='/archive')


@bp.get('')
def list_archive():
    term = request.args.get('q', '')
    groups = build_archive(term)

    payload = []
    for group in groups:
        payload.append({
            'name': group['name'],
            'synonym': group['synonym'],
            'versions': group['versions'],
            'present_count': group['present_count'],
            'removed_count': group['removed_count'],
            'first_seen': group['first_seen_text'],
            'last_seen': group['last_seen_text'],
            'nodes': group['nodes'],
            'files': archive_files(group['name']),
        })
    return jsonify({'query': term.strip(), 'count': len(payload), 'items': payload})
