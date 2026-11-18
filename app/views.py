# -*- coding: utf-8 -*-
"""Страницы сервиса."""
from flask import (Blueprint, current_app, jsonify, redirect, render_template,
                   request, session, url_for)

from .auth import _check_credentials
from .config import Config
from .models import Node, TemplateFile
from . import APP_STARTED

views = Blueprint('views', __name__)


@views.route('/api/<path:subpath>', methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH'])
def proxy_patches_api(subpath):
    """Проксирует API сервиса патчей.

    Один адрес для всех разделов: всё, что портал не обслуживает сам,
    уходит в сервис патчей. Портал владеет только /api/templates*.
    """
    import urllib.error
    import urllib.request

    from flask import Response

    # шаблоны обслуживает сам портал; если сюда дошли — маршрута нет
    if subpath == 'templates' or subpath.startswith('templates/'):
        return jsonify({'error': 'Не найдено', 'code': 'not_found'}), 404

    base = (current_app.config.get('PATCHES_URL') or '').rstrip('/')
    if not base:
        return jsonify({'error': 'Сервис патчей не настроен', 'code': 'no_patches'}), 502

    target = f'{base}/api/{subpath}'
    if request.query_string:
        target += '?' + request.query_string.decode('utf-8', 'ignore')

    data = request.get_data() or None
    upstream = urllib.request.Request(target, data=data, method=request.method)

    for header in ('Content-Type', 'Authorization', 'Accept', 'Cookie'):
        value = request.headers.get(header)
        if value:
            upstream.add_header(header, value)

    upstream.add_header('X-Proxy-Hop', 'portal')

    try:
        with urllib.request.urlopen(upstream, timeout=30) as response:
            body, status = response.read(), response.status
            content_type = response.headers.get('Content-Type', 'application/json')
    except urllib.error.HTTPError as error:
        body, status = error.read(), error.code
        content_type = error.headers.get('Content-Type', 'application/json')
    except Exception as error:  # сервис недоступен
        current_app.logger.warning('Прокси патчей недоступен: %s', error)
        return jsonify({'error': f'Сервис патчей недоступен: {error}', 'code': 'upstream'}), 502

    return Response(body, status=status, content_type=content_type)


@views.get('/health')
def health():
    from .db import db

    database = 'ok'
    try:
        db.session.execute(db.text('SELECT 1'))
    except Exception:
        database = 'error'

    return jsonify({
        'status': 'ok' if database == 'ok' else 'degraded',
        'database': database,
        'started': APP_STARTED,
        'service': 'shmd-templates',
    })


def _patches_api(path, timeout=None):
    """Дёргает старый сервис. Его недоступность не должна ломать портал."""
    import json
    import urllib.request

    url = (current_app.config.get('PATCHES_URL') or '').rstrip('/')
    if not url:
        return None

    try:
        with urllib.request.urlopen(
                f'{url}{path}',
                timeout=timeout or current_app.config.get('PATCHES_TIMEOUT', 2)) as response:
            return json.loads(response.read().decode('utf-8'))
    except Exception:
        return None


def _patches_summary():
    data = _patches_api('/api/overview')
    if not data:
        return None

    summary = data.get('summary') or {}

    return {
        'nodes': summary.get('nodes', 0),
        'changes': summary.get('changes', 0),
        'ok': summary.get('ok', 0),
        'old': summary.get('old', 0),
        'stale': summary.get('stale', 0),
    }


def _node_count(category='shmd'):
    """Сколько нод реально имеют файлы этой категории."""
    from sqlalchemy import func

    from .db import db
    from .models import TemplateFile

    return (db.session.query(func.count(func.distinct(TemplateFile.node_id)))
            .filter(TemplateFile.category == category)
            .scalar() or 0)


def _latest_templates(category='shmd'):
    """Последняя версия каждого файла в каждой ноде для категории."""
    from .models import TemplateFile

    rows = (TemplateFile.query
            .filter_by(category=category)
            .order_by(TemplateFile.uploaded_at.desc(), TemplateFile.id.desc())
            .all())

    latest = {}

    for row in rows:
        key = (row.node_id, row.name)
        if key not in latest:
            latest[key] = row

    return sorted(latest.values(), key=lambda item: (item.node.name, item.name))


@views.get('/')
def portal():
    shmd = _latest_templates('shmd')
    pf = _latest_templates('pf')

    return render_template(
        'portal.html',
        patches=_patches_summary(),
        patches_url=current_app.config.get('PATCHES_URL'),
        actual_count=len([row for row in shmd if not row.archived]),
        archived_count=len([row for row in shmd if row.archived]),
        pf_count=len([row for row in pf if not row.archived]),
        pf_archived=len([row for row in pf if row.archived]),
        pf_nodes=_node_count('pf'),
        shmd_nodes=_node_count('shmd'),
        node_count=Node.query.count(),
    )


def _by_node(rows):
    """Группирует строки по имени ноды, сохраняя порядок."""
    grouped = {}

    for row in rows:
        grouped.setdefault(row.node.name, []).append(row)

    return sorted(grouped.items(), key=lambda item: item[0])


def _catalog_page(category, title):
    nodes = Node.query.order_by(Node.name).all()
    rows = _latest_templates(category)

    return render_template(
        'index.html',
        title=title,
        category=category,
        nodes=nodes,
        actual=_by_node([row for row in rows if not row.archived]),
        archived=_by_node([row for row in rows if row.archived]),
        actual_count=len([row for row in rows if not row.archived]),
        archived_count=len([row for row in rows if row.archived]),
    )


@views.get('/templates')
def templates_page():
    return _catalog_page('shmd', 'ШМД')


@views.get('/processings')
def processings_page():
    return _catalog_page('pf', 'ПФ, отчёты и обработки')


@views.get('/patches')
def patches_section():
    return render_template(
        'patches.html',
        patches=_patches_summary(),
        nodes=_patches_api('/api/nodes') or [],
        patches_url=current_app.config.get('PATCHES_URL'),
        ui_url=current_app.config.get('PATCHES_UI_URL'),
    )


@views.get('/nodes')
def nodes_page():
    from .auth import current_user_role

    nodes = Node.query.order_by(Node.name).all()
    rows = []

    for node in nodes:
        total = TemplateFile.query.filter_by(node_id=node.id).count()
        archived = TemplateFile.query.filter_by(node_id=node.id, archived=True).count()
        last = (TemplateFile.query
                .filter_by(node_id=node.id)
                .order_by(TemplateFile.uploaded_at.desc())
                .first())
        rows.append({
            'id': node.id,
            'name': node.name,
            'total': total,
            'archived': archived,
            'last': last.uploaded_at.strftime('%d.%m.%Y %H:%M') if last and last.uploaded_at else '—',
        })

    origin = request.args.get('from', 'shmd')
    back_url = (url_for('views.processings_page') if origin == 'pf'
                else url_for('views.templates_page'))

    return render_template('nodes.html', nodes=rows,
                           can_delete=current_user_role() == 'admin',
                           back_url=back_url)


@views.route('/login', methods=['GET', 'POST'])
def login():
    error = None

    if request.method == 'POST':
        login_value = request.form.get('username', '')
        password = request.form.get('password', '')
        identity = _check_credentials(login_value, password)

        if identity is None:
            error = 'Неверный логин или пароль'
        else:
            session['user'] = identity['username']
            return redirect(url_for('views.portal'))

    return render_template('login.html', error=error)


@views.get('/logout')
def logout():
    session.pop('user', None)
    return redirect(url_for('views.portal'))
