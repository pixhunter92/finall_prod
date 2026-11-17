# -*- coding: utf-8 -*-
"""Плоская выгрузка расширений в Excel."""
from datetime import datetime

from flask import Blueprint, request, send_file

from ..auth import authenticated_required
from ..export import build_extensions_workbook
from ..models import Extension1C
from ..services import extensions_for_node

bp = Blueprint('exports', __name__, url_prefix='/export')


@bp.get('/excel')
@authenticated_required
def export_excel():
    node_id = request.args.get('node_id', type=int)
    if node_id:
        extensions = extensions_for_node(node_id)
    else:
        extensions = Extension1C.query.order_by(Extension1C.name).all()

    output = build_extensions_workbook(extensions)
    filename = f'extensions_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=filename,
    )
