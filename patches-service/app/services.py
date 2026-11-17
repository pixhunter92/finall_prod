# -*- coding: utf-8 -*-
"""Бизнес-логика: выборки, импорт, сравнение нод, ретеншен.

Держим отдельно от HTTP-слоя, чтобы это можно было тестировать и
переиспользовать в CLI.
"""
import logging
import re
from datetime import date, datetime, timedelta

from sqlalchemy.orm import joinedload

from .db import db
from .models import Extension1C, Node, UploadSession

logger = logging.getLogger(__name__)


def latest_session(node_id):
    """Последняя сессия ноды: сначала по дате, затем по времени создания и id."""
    return (
        UploadSession.query
        .filter_by(node_id=node_id)
        .order_by(
            UploadSession.session_date.desc(),
            UploadSession.created_at.desc(),
            UploadSession.id.desc(),
        )
        .first()
    )


def extensions_for_node(node_id, session=None):
    """Расширения последней сессии ноды.

    Сессия и нода подгружаются сразу: иначе `to_dict()` даёт по два
    дополнительных запроса на каждую строку (N+1).
    """
    session = session or latest_session(node_id)
    if not session:
        return []
    return (
        Extension1C.query
        .options(
            joinedload(Extension1C.session).joinedload(UploadSession.node)
        )
        .filter_by(session_id=session.id)
        .order_by(Extension1C.name)
        .all()
    )


def update_stats(session_id):
    session = db.session.get(UploadSession, session_id)
    if not session:
        return
    query = Extension1C.query.filter_by(session_id=session_id)
    session.total_extensions = query.count()
    session.active_count = query.filter_by(is_active=True).count()
    session.inactive_count = session.total_extensions - session.active_count
    db.session.commit()


def extract_extensions(payload):
    """Понимает три формата: список, {'extensions': [...]}, одиночный объект."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        if isinstance(payload.get('extensions'), list):
            return payload['extensions']
        return [payload]
    return []


def _extension_kwargs(session_id, item):
    return dict(
        session_id=session_id,
        unique_id=item['УникальныйИдентификатор'],
        name=item.get('Имя', ''),
        synonym=item.get('Синоним', ''),
        version=item.get('Версия', ''),
        purpose=item.get('Назначение', ''),
        is_active=item.get('Активно', True),
        safe_mode=item.get('БезопасныйРежим', False),
        protection_from_dangerous_actions=item.get('ЗащитаОтОпасныхДействий', False),
        use_main_roles_for_all_users=item.get('ИспользоватьОсновныеРолиДляВсехПользователей', False),
        used_in_distributed_infobase=item.get('ИспользуетсяВРаспределеннойИнформационнойБазе', False),
        main_node=item.get('ГлавныйУзел'),
    )


def _touch_archive(node, item):
    """Отмечает расширение в постоянном каталоге: впервые и когда последний раз."""
    from .models import ExtensionArchive

    unique_id = item.get('УникальныйИдентификатор')
    if not unique_id:
        return

    now = datetime.utcnow()
    entry = ExtensionArchive.query.filter_by(unique_id=unique_id, node_id=node.id).first()
    if entry is None:
        db.session.add(ExtensionArchive(
            unique_id=unique_id,
            node_id=node.id,
            name=item.get('Имя', ''),
            synonym=item.get('Синоним', ''),
            last_version=(item.get('Версия') or '') or None,
            first_seen=now,
            last_seen=now,
        ))
        return

    entry.name = item.get('Имя', entry.name)
    entry.synonym = item.get('Синоним', entry.synonym)
    entry.last_version = (item.get('Версия') or '') or entry.last_version
    entry.last_seen = now


def import_extensions(node, items, file_name='', mode='replace'):
    """Импортирует список расширений в сессию ноды.

    mode='replace' — перезаписывает сессию за сегодняшний день: регламентная
    выгрузка раз в сутки не должна плодить по сессии в день.
    mode='append' — всегда создаёт новую сессию (старое поведение).
    """
    today = date.today()
    session = None

    if mode == 'replace':
        session = UploadSession.query.filter_by(node_id=node.id, session_date=today).first()

    if session is None:
        session = UploadSession(
            node_id=node.id,
            session_date=today,
            file_name=file_name,
            description=f'Импорт {file_name}' if file_name else 'Импорт',
        )
        db.session.add(session)
        db.session.flush()
    else:
        Extension1C.query.filter_by(session_id=session.id).delete(synchronize_session=False)
        if file_name:
            session.file_name = file_name

    imported = 0
    for item in items:
        if not item.get('УникальныйИдентификатор'):
            continue
        db.session.add(Extension1C(**_extension_kwargs(session.id, item)))
        _touch_archive(node, item)
        imported += 1

    db.session.commit()
    update_stats(session.id)
    return session, imported


def compare_nodes(node_ids):
    """Строит данные для матрицы присутствия расширений по нодам.

    Ключ — «имя|версия», как в телеграм-боте: разные реализации с одинаковым
    именем и версией считаются одним расширением. Если такие дубликаты
    встречаются, их ключи возвращаются отдельно (warnings).
    """
    nodes_data = []
    all_extensions = {}
    duplicate_keys = set()

    for node_id in node_ids:
        node = db.session.get(Node, int(node_id))
        if not node:
            continue

        session = latest_session(node.id)
        extensions = extensions_for_node(node.id, session) if session else []

        for ext in extensions:
            # Группируем по имени: версии разных нод должны попасть в одну
            # строку матрицы, иначе одно расширение выглядит как два.
            key = ext.name
            bucket = all_extensions.get(key)
            if bucket is None:
                bucket = all_extensions[key] = {
                    'name': ext.name,
                    'versions': set(),
                    'presence': {},
                    'details': {},
                    'unique_ids': set(),
                }
            if ext.version:
                bucket['versions'].add(ext.version)
            if ext.unique_id not in bucket['unique_ids']:
                if bucket['unique_ids']:
                    duplicate_keys.add(key)
                bucket['unique_ids'].add(ext.unique_id)
            bucket['presence'][node.id] = True
            bucket['details'][node.id] = ext.to_dict()

        nodes_data.append({
            'id': node.id,
            'name': node.name,
            'session_date': session.session_date.strftime('%Y-%m-%d') if session else 'Нет данных',
            'total': len(extensions),
            'active': sum(1 for e in extensions if e.is_active),
            'inactive': sum(1 for e in extensions if not e.is_active),
        })

    # строка версий для выгрузки в Excel и для списка «общие для всех»
    for bucket in all_extensions.values():
        bucket['version'] = ', '.join(sorted(bucket['versions'], key=parse_version))

    return nodes_data, all_extensions, sorted(duplicate_keys)


def build_matrix(nodes_data, all_extensions):
    """Строки матрицы для фронтенда (совместимо с прежним форматом)."""
    matrix = []
    total_nodes = len(nodes_data)

    for key in sorted(all_extensions, key=lambda k: all_extensions[k]['name'].lower()):
        info = all_extensions[key]
        presence = []
        versions = set()

        for node in nodes_data:
            present = info['presence'].get(node['id'], False)
            details = info['details'].get(node['id'])
            version = str(details.get('Версия') or '') if details else ''

            if present and version:
                versions.add(version)

            presence.append({
                'node_id': node['id'],
                'node_name': node['name'],
                'present': present,
                'version': version,
                'active': details['Активно'] if details else None,
                'extension': details,
            })

        present_count = sum(1 for p in presence if p['present'])
        ordered = sorted(versions, key=parse_version)

        matrix.append({
            'key': key,
            'name': info['name'],
            'version': ', '.join(ordered),
            'versions': ordered,
            'version_differs': len(ordered) > 1,
            'presence': presence,
            'present_count': present_count,
            'total_nodes': total_nodes,
            'all_present': present_count == total_nodes,
        })

    return matrix


def purge_old_sessions(days):
    """Удаляет сессии старше N дней вместе с расширениями (каскад)."""
    if days <= 0:
        return 0
    threshold = date.today() - timedelta(days=days)
    old = UploadSession.query.filter(UploadSession.session_date < threshold).all()
    count = len(old)
    for session in old:
        db.session.delete(session)
    db.session.commit()
    return count


# ========== ОБЗОР: СВЕЖЕСТЬ И ИЗМЕНЕНИЯ ==========

def freshness_map():
    """Последняя фактическая выгрузка по каждой ноде (одним запросом)."""
    from sqlalchemy import func

    rows = (
        db.session.query(UploadSession.node_id, func.max(UploadSession.created_at))
        .group_by(UploadSession.node_id)
        .all()
    )
    return {node_id: uploaded_at for node_id, uploaded_at in rows}


def node_status(hours_ago, fresh_hours, stale_days):
    if hours_ago is None:
        return 'missing'
    if hours_ago <= fresh_hours:
        return 'ok'
    if hours_ago <= stale_days * 24:
        return 'stale'
    return 'old'


def _extensions_snapshot(session_id):
    rows = (
        db.session.query(
            Extension1C.unique_id, Extension1C.name, Extension1C.version, Extension1C.is_active,
        )
        .filter(Extension1C.session_id == session_id)
        .all()
    )
    return {row.unique_id: row for row in rows}


def diff_last_sessions(node):
    """Что изменилось между двумя последними выгрузками ноды.

    Сравнение по unique_id: две реализации с одинаковым именем — разные
    расширения, и наоборот, переименование не выглядит как удаление+добавление.
    """
    sessions = (
        UploadSession.query
        .filter_by(node_id=node.id)
        .order_by(
            UploadSession.session_date.desc(),
            UploadSession.created_at.desc(),
            UploadSession.id.desc(),
        )
        .limit(2)
        .all()
    )
    if len(sessions) < 2:
        return []

    current = _extensions_snapshot(sessions[0].id)
    previous = _extensions_snapshot(sessions[1].id)
    changes = []

    def add(kind, name, before=None, after=None):
        changes.append({
            'node_id': node.id,
            'node_name': node.name,
            'kind': kind,
            'name': name,
            'before': before,
            'after': after,
        })

    for uid, ext in current.items():
        old = previous.get(uid)
        if old is None:
            add('added', ext.name)
            continue
        if ext.name != old.name:
            add('renamed', ext.name, old.name, ext.name)
        if (ext.version or '') != (old.version or ''):
            add('version', ext.name, old.version or '—', ext.version or '—')
        if bool(ext.is_active) != bool(old.is_active):
            add('status', ext.name,
                'активно' if old.is_active else 'отключено',
                'активно' if ext.is_active else 'отключено')

    for uid, old in previous.items():
        if uid not in current:
            add('removed', old.name)

    return changes


def human_age(hours):
    if hours is None:
        return 'нет данных'
    if hours < 1:
        return f'{max(1, int(hours * 60))} мин назад'
    if hours < 24:
        return f'{int(hours)} ч назад'
    return f'{int(hours // 24)} дн. назад'


def build_overview(fresh_hours, stale_days, limit=300):
    """Сводка для экрана «Обзор»: состояние нод и изменения."""
    from datetime import datetime as _dt

    nodes = Node.query.order_by(Node.name).all()
    uploads = freshness_map()
    now = _dt.utcnow()

    node_rows = []
    changes = []
    for node in nodes:
        uploaded_at = uploads.get(node.id)
        hours = None
        if uploaded_at:
            hours = round((now - uploaded_at).total_seconds() / 3600, 1)
        session = latest_session(node.id)
        node_rows.append({
            'id': node.id,
            'name': node.name,
            'hours_ago': hours,
            'last_date': session.session_date.strftime('%d.%m.%Y') if session else None,
            'total': session.total_extensions if session else 0,
            'active': session.active_count if session else 0,
            'inactive': session.inactive_count if session else 0,
            'status': node_status(hours, fresh_hours, stale_days),
            'age': human_age(hours),
        })
        changes.extend(diff_last_sessions(node))

    order = {'added': 0, 'removed': 1, 'version': 2, 'status': 3, 'renamed': 4}
    changes.sort(key=lambda c: (order.get(c['kind'], 9), c['node_name'], c['name']))

    silent = [row for row in node_rows if row['status'] in ('stale', 'old', 'missing')]
    total_changes = len(changes)
    return {
        'nodes': node_rows,
        'silent': silent,
        'changes': changes[:limit],
        'changes_total': total_changes,
        'changes_truncated': total_changes > limit,
        'summary': {
            'nodes': len(node_rows),
            'ok': sum(1 for r in node_rows if r['status'] == 'ok'),
            'stale': sum(1 for r in node_rows if r['status'] == 'stale'),
            'old': sum(1 for r in node_rows if r['status'] == 'old'),
            'missing': sum(1 for r in node_rows if r['status'] == 'missing'),
            'changes': total_changes,
        },
    }


# ========== ГЛОБАЛЬНЫЙ ПОИСК ==========

def search_extensions(term, limit=300):
    """Ищет расширение по последним выгрузкам всех нод.

    Фильтрация идёт в Python, а не в SQL: SQLite `lower()` и `LIKE`
    понимают регистр только для ASCII, поэтому «имц» не находило «ИМЦ».
    Заодно подстроки вида «_ИМЦ» ищутся буквально, а не как шаблон LIKE.
    На текущих объёмах (десятки нод, тысячи расширений) это единицы
    миллисекунд.
    """
    term = (term or '').strip().lower()
    if not term:
        return []

    sessions = []
    for node in Node.query.order_by(Node.name).all():
        session = latest_session(node.id)
        if session:
            sessions.append((node, session))
    if not sessions:
        return []

    session_ids = [session.id for _, session in sessions]
    by_session = {session.id: (node, session) for node, session in sessions}

    rows = (
        Extension1C.query
        .filter(Extension1C.session_id.in_(session_ids))
        .order_by(Extension1C.name)
        .all()
    )

    results = []
    for ext in rows:
        haystack = ' '.join(filter(None, [ext.name, ext.synonym, ext.version])).lower()
        if term not in haystack:
            continue
        node, session = by_session[ext.session_id]
        results.append({
            'node_id': node.id,
            'node_name': node.name,
            'extension_id': ext.id,
            'name': ext.name,
            'synonym': ext.synonym or '',
            'version': ext.version or '',
            'active': ext.is_active,
            'session_date': session.session_date.strftime('%d.%m.%Y'),
        })
        if len(results) >= limit:
            break
    return results


def all_node_names():
    """Все зарегистрированные ноды, включая те, что ни разу не выгружались."""
    return [node.name for node in Node.query.order_by(Node.name).all()]


def nodes_with_data():
    """Ноды, у которых есть хотя бы одна выгрузка (по ним и идёт сравнение)."""
    return [
        node.name
        for node in Node.query.order_by(Node.name).all()
        if latest_session(node.id)
    ]


# ========== ПРОВЕРКИ (ЭТАЛОН) ==========



def parse_version(value):
    """'1.10.2' -> (1, 10, 2). Нечисловые части отбрасываются."""
    parts = re.findall(r'\d+', value or '')
    return tuple(int(p) for p in parts)


def version_less(left, right):
    """True, если версия left меньше right. Пустые версии не сравниваются."""
    a, b = parse_version(left), parse_version(right)
    if not a or not b:
        return False
    size = max(len(a), len(b))
    a = a + (0,) * (size - len(a))
    b = b + (0,) * (size - len(b))
    return a < b


def evaluate_checks(rules=None):
    """Проверяет правила по последним выгрузкам всех нод."""
    from .models import CheckRule

    rules = rules if rules is not None else (
        CheckRule.query.filter_by(enabled=True).order_by(CheckRule.id).all()
    )

    snapshots = []
    for node in Node.query.order_by(Node.name).all():
        session = latest_session(node.id)
        if not session:
            continue
        extensions = (
            db.session.query(Extension1C.name, Extension1C.version)
            .filter(Extension1C.session_id == session.id)
            .all()
        )
        snapshots.append({
            'node': node.name,
            'session_date': session.session_date.strftime('%d.%m.%Y'),
            'extensions': [{'name': e.name, 'version': e.version or ''} for e in extensions],
        })

    violations = []
    for rule in rules:
        needle = rule.pattern.lower()
        for snap in snapshots:
            matches = [e for e in snap['extensions'] if needle in e['name'].lower()]

            if rule.kind == 'must_exist' and not matches:
                violations.append({
                    'rule_id': rule.id,
                    'rule_title': rule.title,
                    'kind': rule.kind,
                    'node': snap['node'],
                    'extension': '',
                    'detail': f"нет ни одного расширения по шаблону «{rule.pattern}»",
                })
            elif rule.kind == 'must_not_exist':
                for match in matches:
                    violations.append({
                        'rule_id': rule.id,
                        'rule_title': rule.title,
                        'kind': rule.kind,
                        'node': snap['node'],
                        'extension': match['name'],
                        'detail': 'присутствует, хотя не должно',
                    })
            elif rule.kind == 'min_version':
                for match in matches:
                    if version_less(match['version'], rule.version):
                        violations.append({
                            'rule_id': rule.id,
                            'rule_title': rule.title,
                            'kind': rule.kind,
                            'node': snap['node'],
                            'extension': match['name'],
                            'detail': f"версия {match['version'] or '—'} ниже требуемой {rule.version}",
                        })

    return {
        'rules': [r.to_dict() for r in rules],
        'violations': violations,
        'checked_nodes': len(snapshots),
        'summary': {
            'rules': len(rules),
            'violations': len(violations),
            'nodes': len(snapshots),
        },
    }


def extension_history(unique_id=None, name=None, node_id=None, limit=200):
    """История расширения: как менялись версия и статус по датам.

    node_id ограничивает историю одной нодой — именно это нужно, когда
    открываешь расширение из таблицы конкретной ноды.
    """
    query = Extension1C.query.options(
        joinedload(Extension1C.session).joinedload(UploadSession.node)
    )
    if node_id:
        query = query.join(UploadSession, Extension1C.session_id == UploadSession.id).filter(
            UploadSession.node_id == node_id
        )

    if unique_id:
        query = query.filter(Extension1C.unique_id == unique_id)
    elif name:
        query = query.filter(Extension1C.name == name)
    else:
        return []

    rows = query.order_by(Extension1C.id.desc()).limit(limit).all()
    history = []
    for ext in rows:
        session = ext.session
        history.append({
            'node': session.node.name if session and session.node else '?',
            'date': session.session_date.strftime('%d.%m.%Y') if session else '',
            'version': ext.version or '',
            'active': ext.is_active,
        })
    history.sort(key=lambda item: (item['date'], item['node']), reverse=True)
    return history


# ========== ФАЙЛЫ ПАТЧЕЙ ==========

def _slug(value):
    """Безопасное имя каталога из имени ноды."""
    cleaned = re.sub(r'[^0-9A-Za-zА-Яа-я._-]+', '_', (value or '').strip())
    return cleaned.strip('._')[:60] or 'no-node'


def save_patch_file(upload, extension_name, node=None, version=None,
                    comment=None, author=None):
    """Сохраняет файл расширения в дерево <нода>/<дата>/.

    Возвращает (запись, ошибка, создана_ли_новая). Дата в пути — дата
    фактической загрузки, а не дата выгрузки из 1С: файл могли прислать
    и позже. Одинаковый файл той же ноды второй раз не сохраняется.
    """
    import hashlib
    import os
    import uuid
    from datetime import date
    from pathlib import Path as _Path

    from flask import current_app

    from .models import PatchFile

    if not upload or not upload.filename:
        return None, 'Файл не выбран', False

    safe_name = os.path.basename(upload.filename)
    extension = safe_name.rsplit('.', 1)[-1].lower() if '.' in safe_name else ''
    allowed = current_app.config.get('PATCH_ALLOWED_EXT', set())
    if extension not in allowed:
        return None, f'Недопустимый тип файла: {safe_name}', False

    limit = current_app.config.get('PATCH_MAX_BYTES', 64 * 1024 * 1024)
    upload.stream.seek(0, os.SEEK_END)
    size = upload.stream.tell()
    upload.stream.seek(0)
    if size > limit:
        return None, f'Файл больше {limit // (1024 * 1024)} МБ: {safe_name}', False

    digest = hashlib.sha256(upload.stream.read()).hexdigest()
    upload.stream.seek(0)

    node_id = node.id if node is not None else None
    if node_id is not None:
        existing = PatchFile.query.filter_by(
            node_id=node_id, extension_name=extension_name, sha256=digest,
        ).first()
        if existing:
            return existing, None, False

    today = date.today()
    stem = os.path.splitext(safe_name)[0][:80]
    rel_dir = _Path(_slug(getattr(node, 'name', None))) / today.isoformat()
    file_name = f'{stem}_{digest[:8]}.{extension}'
    rel_path = str(rel_dir / file_name)

    storage = _Path(current_app.config['PATCHES_DIR'])
    target = storage / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    upload.save(target)

    record = PatchFile(
        node_id=node_id,
        extension_name=extension_name,
        version=(version or '').strip() or None,
        original_name=safe_name,
        stored_name=f'{uuid.uuid4().hex}.{extension}',
        rel_path=rel_path,
        uploaded_on=today,
        size_bytes=size,
        sha256=digest,
        comment=(comment or '').strip() or None,
        uploaded_by=author,
    )
    db.session.add(record)
    return record, None, True


# ========== АРХИВ РАСШИРЕНИЙ ==========

def build_archive(term=''):
    """Всё, что когда-либо стояло на нодах, включая уже снятое.

    Источник — постоянный каталог, поэтому расширение не исчезает из
    истории, даже когда его убрали с нод и старые сессии почистились.
    """
    from .models import ExtensionArchive

    term = (term or '').strip().lower()
    entries = ExtensionArchive.query.all()
    if term:
        # SQLite не умеет регистронезависимый поиск по кириллице
        entries = [entry for entry in entries if term in (entry.name or '').lower()]

    # что реально стоит сейчас: последняя сессия каждой ноды
    current = {}
    for node in Node.query.all():
        session = latest_session(node.id)
        if not session:
            continue
        names = {
            row.name.lower()
            for row in db.session.query(Extension1C.name)
            .filter(Extension1C.session_id == session.id)
            .all()
        }
        current[node.id] = names

    groups = {}
    for entry in entries:
        key = entry.name.lower()
        group = groups.get(key)
        if group is None:
            group = groups[key] = {
                'name': entry.name,
                'synonym': entry.synonym or '',
                'nodes': [],
                'versions': set(),
                'first_seen': entry.first_seen,
                'last_seen': entry.last_seen,
            }
        if entry.last_version:
            group['versions'].add(entry.last_version)
        if entry.first_seen and (group['first_seen'] is None or entry.first_seen < group['first_seen']):
            group['first_seen'] = entry.first_seen
        if entry.last_seen and (group['last_seen'] is None or entry.last_seen > group['last_seen']):
            group['last_seen'] = entry.last_seen

        present_now = entry.name.lower() in current.get(entry.node_id, set())
        # одно и то же имя может прийти от разных unique_id — ноду считаем один раз
        known = group.setdefault('_nodes', {})
        node_info = known.get(entry.node_id)
        if node_info is None:
            known[entry.node_id] = {
                'name': entry.node.name if entry.node else '?',
                'node_id': entry.node_id,
                'present': present_now,
                'version': entry.last_version or '',
            }
        else:
            node_info['present'] = node_info['present'] or present_now
            node_info['version'] = entry.last_version or node_info['version']

    result = []
    for group in groups.values():
        group['nodes'] = list(group.pop('_nodes').values())
        group['nodes'].sort(key=lambda item: item['name'])
        group['present_count'] = sum(1 for item in group['nodes'] if item['present'])
        group['removed_count'] = len(group['nodes']) - group['present_count']
        group['versions'] = sorted(group['versions'], key=lambda v: parse_version(v))
        group['last_seen_text'] = group['last_seen'].strftime('%d.%m.%Y') if group['last_seen'] else ''
        group['first_seen_text'] = group['first_seen'].strftime('%d.%m.%Y') if group['first_seen'] else ''
        result.append(group)

    result.sort(key=lambda item: item['name'].lower())
    return result


def archive_files(extension_name):
    """Файлы, привязанные к имени расширения, по всем нодам."""
    from .models import PatchFile

    rows = (
        PatchFile.query
        .filter(PatchFile.extension_name == extension_name)
        .order_by(PatchFile.uploaded_at.desc())
        .all()
    )
    return [row.to_dict() for row in rows]


# ========== АРХИВ ДЛЯ СКАЧИВАНИЯ ==========

def collect_patch_files(names, node_id=None):
    """Файлы указанных расширений (при необходимости — только этой ноды)."""
    from .models import PatchFile

    normalized = {name.strip() for name in names if name and name.strip()}
    if not normalized:
        return []

    query = PatchFile.query.filter(PatchFile.extension_name.in_(normalized))
    if node_id:
        query = query.filter(PatchFile.node_id == node_id)
    return query.order_by(PatchFile.extension_name, PatchFile.uploaded_at).all()


def build_patches_zip(records, storage_dir):
    """Складывает файлы в zip: <расширение>/<версия>/<имя файла>."""
    import io
    import zipfile
    from pathlib import Path as _Path

    storage = _Path(storage_dir)
    buffer = io.BytesIO()
    used = set()
    added = 0

    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_STORED) as archive:
        for record in records:
            path = storage / (record.rel_path or record.stored_name)
            if not path.exists():
                continue

            folder = f"{_slug(record.extension_name)}/{_slug(record.version or 'без версии')}"
            name = record.original_name or path.name
            arcname = f'{folder}/{name}'
            if arcname in used:
                stem, dot, ext = name.rpartition('.')
                counter = 2
                while arcname in used:
                    candidate = f'{stem}_{counter}.{ext}' if dot else f'{name}_{counter}'
                    arcname = f'{folder}/{candidate}'
                    counter += 1
            used.add(arcname)
            archive.write(path, arcname)
            added += 1

    if not added:
        return None

    buffer.seek(0)
    return buffer
