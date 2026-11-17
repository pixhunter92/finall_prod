# -*- coding: utf-8 -*-
"""Сравнение нод: матрица присутствия и выгрузка в Excel."""
import logging
from datetime import datetime

from flask import Blueprint, jsonify, request, send_file

from ..auth import authenticated_required
from ..export import build_compare_workbook
from ..services import build_matrix, compare_nodes

logger = logging.getLogger(__name__)
bp = Blueprint('compare', __name__, url_prefix='/compare')


def _node_ids():
    data = request.get_json(silent=True) or {}
    ids = data.get('node_ids', [])
    return [int(i) for i in ids if str(i).isdigit()]


@bp.post('/all-nodes')
def all_nodes():
    node_ids = _node_ids()
    if len(node_ids) < 2:
        return jsonify({'error': 'Выберите минимум 2 ноды', 'code': 'validation_error'}), 400

    nodes_data, all_extensions, duplicates = compare_nodes(node_ids)
    if len(nodes_data) < 2:
        return jsonify({'error': 'Ноды не найдены', 'code': 'not_found'}), 404

    matrix = build_matrix(nodes_data, all_extensions)
    common_all = sum(1 for row in matrix if row['all_present'])

    return jsonify({
        'nodes': nodes_data,
        'matrix': matrix,
        'summary': {
            'total_unique': len(matrix),
            'common_all': common_all,
            'duplicate_keys': duplicates,
        },
    })


@bp.post('/export-excel')
@authenticated_required
def export_excel():
    node_ids = _node_ids()
    if len(node_ids) < 2:
        return jsonify({'error': 'Выберите минимум 2 ноды', 'code': 'validation_error'}), 400

    nodes_data, all_extensions, _ = compare_nodes(node_ids)
    if not nodes_data:
        return jsonify({'error': 'Ноды не найдены', 'code': 'not_found'}), 404

    output = build_compare_workbook(nodes_data, all_extensions)
    filename = f'compare_matrix_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
    logger.info('Матрица сравнения выгружена: нод=%s, расширений=%s',
                len(nodes_data), len(all_extensions))
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=filename,
    )
