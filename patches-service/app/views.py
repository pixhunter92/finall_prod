# -*- coding: utf-8 -*-
"""HTML-страницы и healthcheck."""
import logging

from flask import Blueprint, Response, current_app, jsonify, render_template, request
from sqlalchemy import text

from .auth import current_user_role
from .db import db
from .models import AuditLog, User
from .services import (
    all_node_names,
    archive_files,
    build_archive,
    build_overview,
    evaluate_checks,
    nodes_with_data,
    search_extensions,
)

logger = logging.getLogger(__name__)
bp = Blueprint('views', __name__)


@bp.get('/')
def index():
    return render_template('index.html')


@bp.get('/health')
def health():
    """Публичный healthcheck: не требует авторизации, нужен мониторингу."""
    database_ok = True
    try:
        db.session.execute(text('SELECT 1'))
    except Exception:
        database_ok = False
        logger.exception('Healthcheck: база недоступна')

    status = 200 if database_ok else 503
    from . import APP_STARTED

    return jsonify({
        'status': 'ok' if database_ok else 'degraded',
        'database': database_ok,
        'started': APP_STARTED,
    }), status


@bp.get('/overview')
def overview_page():
    """Экран «Обзор»: свежесть данных и изменения с прошлой выгрузки."""
    data = build_overview(
        current_app.config.get('FRESH_HOURS', 36),
        current_app.config.get('STALE_DAYS', 7),
    )
    return render_template('overview.html', **data)


@bp.get('/search')
def search_page():
    """Глобальный поиск: на каких нодах встречается расширение."""
    from flask import request

    term = request.args.get('q', '').strip()
    results = search_extensions(term, limit=5000) if term else []

    known_nodes = all_node_names()
    with_data = set(nodes_with_data())

    groups = {}
    for item in results:
        key = (item['name'], item['version'])
        group = groups.setdefault(key, {
            'name': item['name'],
            'version': item['version'],
            'synonym': item['synonym'],
            'nodes': [],
        })
        group['nodes'].append({
            'name': item['node_name'],
            'active': item['active'],
            'session_date': item['session_date'],
        })

    for group in groups.values():
        group['nodes'].sort(key=lambda n: n['name'])
        present = {n['name'] for n in group['nodes']}
        group['missing'] = [
            {'name': name, 'has_data': name in with_data}
            for name in known_nodes if name not in present
        ]
        group['installed_count'] = len(present)
        group['total_nodes'] = len(known_nodes)

    return render_template(
        'search.html',
        query=term,
        groups=sorted(groups.values(), key=lambda g: g['name'].lower()),
        total=len(results),
        node_total=len(known_nodes),
    )


@bp.get('/checks')
def checks_page():
    """Страница «Проверки»: правила эталона и найденные отклонения."""
    data = evaluate_checks()
    return render_template('checks.html', **data)


@bp.get('/audit')
def audit_page():
    """Журнал изменений — только администратору."""
    if current_user_role() != 'admin':
        from flask import abort
        abort(403)

    rows = AuditLog.query.order_by(AuditLog.id.desc()).limit(300).all()
    return render_template('audit.html', rows=[r.to_dict() for r in rows])


@bp.get('/users')
def users_page():
    """Управление пользователями — только администратору."""
    if current_user_role() != 'admin':
        from flask import abort
        abort(403)

    users = User.query.order_by(User.username).all()
    from .config import configured_users
    return render_template('users.html', users=[u.to_dict() for u in users],
                           env_users=sorted(configured_users().keys()))


@bp.get('/archive')
def archive_page():
    """Архив: что когда-либо стояло на нодах, включая снятое."""
    from flask import request

    term = request.args.get('q', '')
    groups = build_archive(term)
    return render_template(
        'archive.html',
        query=term,
        groups=[dict(group, files=archive_files(group['name'])) for group in groups],
    )


@bp.get('/install')
def install_page():
    """Задания на установку расширений: загрузка файла и список заданий."""
    from .models import Node

    nodes = Node.query.order_by(Node.name).all()
    return render_template('install.html', nodes=nodes)


@bp.route('/api/templates', methods=['GET', 'POST', 'PUT', 'DELETE'], defaults={'subpath': ''})
@bp.route('/api/templates/<path:subpath>', methods=['GET', 'POST', 'PUT', 'DELETE'])
def proxy_portal_templates(subpath=''):
    """Проксирует API шаблонов в портал.

    Шаблоны ШМД и обработки живут в отдельном сервисе, но расширение 1С
    должно работать с любым из двух адресов: если в настройках указан
    этот сервис, запросы к шаблонам всё равно дойдут до портала.
    """
    import urllib.error
    import urllib.request

    # защита от цикла: портал помечает свои запросы, обратно не проксируем
    if request.headers.get('X-Proxy-Hop') == 'portal':
        return jsonify({'error': 'Не найдено', 'code': 'not_found'}), 404

    base = (current_app.config.get('PORTAL_INTERNAL_URL') or '').rstrip('/')
    if not base:
        return jsonify({'error': 'Адрес портала не настроен', 'code': 'no_portal'}), 502

    tail = f'/{subpath}' if subpath else ''
    target = f'{base}/api/templates{tail}'
    if request.query_string:
        target += '?' + request.query_string.decode('utf-8', 'ignore')

    data = request.get_data() or None
    upstream = urllib.request.Request(target, data=data, method=request.method)

    for header in ('Content-Type', 'Authorization', 'Accept', 'Cookie'):
        value = request.headers.get(header)
        if value:
            upstream.add_header(header, value)

    upstream.add_header('X-Proxy-Hop', 'patches')

    try:
        with urllib.request.urlopen(upstream, timeout=120) as response:
            body, status = response.read(), response.status
            content_type = response.headers.get('Content-Type', 'application/json')
    except urllib.error.HTTPError as error:
        body, status = error.read(), error.code
        content_type = error.headers.get('Content-Type', 'application/json')
    except Exception as error:
        current_app.logger.warning('Прокси портала недоступен: %s', error)
        return jsonify({'error': f'Сервис шаблонов недоступен: {error}', 'code': 'upstream'}), 502

    return Response(body, status=status, content_type=content_type)
