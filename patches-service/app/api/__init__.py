# -*- coding: utf-8 -*-
"""Сборка API.

Все blueprints регистрируются дважды: по старому пути `/api/...`
(его использует расширение 1С, менять нельзя) и по версионированному
`/api/v1/...` для новых клиентов.

Обратите внимание: `/api/bulk-toggle` в старой версии жил на верхнем
уровне, а не под `/api/extensions`, поэтому у него отдельный blueprint
без префикса — путь сохранён для совместимости.
"""
from .archive import bp as archive_bp
from .audit import bp as audit_bp
from .checks import bp as checks_bp
from .compare import bp as compare_bp
from .exports import bp as exports_bp
from .extensions import bp as extensions_bp
from .extensions import bp_bulk as bulk_bp
from .imports import bp as imports_bp
from .me import bp as me_bp
from .nodes import bp as nodes_bp
from .notes import bp as notes_bp
from .overview import bp as overview_bp
from .patches import bp as patches_bp
from .search import bp as search_bp
from .sessions import bp as sessions_bp
from .statistics import bp as statistics_bp
from .tasks import bp as tasks_bp
from .users import bp as users_bp

BLUEPRINTS = [
    me_bp,
    overview_bp,
    notes_bp,
    patches_bp,
    tasks_bp,
    nodes_bp,
    sessions_bp,
    extensions_bp,
    bulk_bp,
    imports_bp,
    statistics_bp,
    search_bp,
    users_bp,
    compare_bp,
    checks_bp,
    audit_bp,
    archive_bp,
    exports_bp,
]

__all__ = ['BLUEPRINTS', 'register_api']


def register_api(app):
    for bp in BLUEPRINTS:
        app.register_blueprint(bp, url_prefix='/api' + (bp.url_prefix or ''))
    for bp in BLUEPRINTS:
        app.register_blueprint(
            bp,
            url_prefix='/api/v1' + (bp.url_prefix or ''),
            name='v1_' + bp.name,
        )
