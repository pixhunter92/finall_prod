# -*- coding: utf-8 -*-
"""Модели данных.

Имена таблиц и колонок менять нельзя: телеграм-бот читает базу напрямую
в режиме read-only (см. telegram-bot/bot.py), а расширение 1С пишет через API.
"""
from datetime import datetime

from .db import db


class Node(db.Model):
    __tablename__ = 'nodes'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False, unique=True)
    description = db.Column(db.Text)
    host = db.Column(db.String(200))
    port = db.Column(db.String(10))
    is_active = db.Column(db.Boolean, default=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    sessions = db.relationship(
        'UploadSession', backref='node', lazy='dynamic', cascade='all, delete-orphan'
    )

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'host': self.host,
            'port': self.port,
            'is_active': self.is_active,
        }


class UploadSession(db.Model):
    __tablename__ = 'upload_sessions'

    id = db.Column(db.Integer, primary_key=True)
    node_id = db.Column(db.Integer, db.ForeignKey('nodes.id'), nullable=False, index=True)
    session_date = db.Column(db.Date, nullable=False, index=True)
    description = db.Column(db.Text)
    file_name = db.Column(db.String(500))
    total_extensions = db.Column(db.Integer, default=0)
    active_count = db.Column(db.Integer, default=0)
    inactive_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    extensions = db.relationship(
        'Extension1C', backref='session', lazy='dynamic', cascade='all, delete-orphan'
    )

    def to_dict(self):
        return {
            'id': self.id,
            'node_id': self.node_id,
            'node_name': self.node.name if self.node else None,
            'session_date': self.session_date.strftime('%Y-%m-%d'),
            'description': self.description,
            'file_name': self.file_name,
            'total_extensions': self.total_extensions,
            'active_count': self.active_count,
            'inactive_count': self.inactive_count,
        }


class Extension1C(db.Model):
    __tablename__ = 'extensions_1c'

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(
        db.Integer, db.ForeignKey('upload_sessions.id'), nullable=False, index=True
    )
    unique_id = db.Column(db.String(36), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False, index=True)
    synonym = db.Column(db.Text)
    version = db.Column(db.String(50))
    purpose = db.Column(db.String(100))
    is_active = db.Column(db.Boolean, default=True)
    safe_mode = db.Column(db.Boolean, default=False)
    protection_from_dangerous_actions = db.Column(db.Boolean, default=False)
    use_main_roles_for_all_users = db.Column(db.Boolean, default=False)
    used_in_distributed_infobase = db.Column(db.Boolean, default=False)
    main_node = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'session_id': self.session_id,
            'node_id': self.session.node_id if self.session else None,
            'node_name': self.session.node.name if self.session and self.session.node else None,
            'Активно': self.is_active,
            'БезопасныйРежим': self.safe_mode,
            'Версия': self.version or '',
            'ГлавныйУзел': self.main_node,
            'ЗащитаОтОпасныхДействий': self.protection_from_dangerous_actions,
            'Имя': self.name,
            'ИспользоватьОсновныеРолиДляВсехПользователей': self.use_main_roles_for_all_users,
            'ИспользуетсяВРаспределеннойИнформационнойБазе': self.used_in_distributed_infobase,
            'Назначение': self.purpose or '',
            'Синоним': self.synonym or '',
            'УникальныйИдентификатор': self.unique_id,
        }


class AuditLog(db.Model):
    """Журнал изменений: кто, что и когда поменял."""

    __tablename__ = 'audit_log'

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    user = db.Column(db.String(100), index=True)
    action = db.Column(db.String(50), nullable=False)
    entity = db.Column(db.String(50))
    entity_id = db.Column(db.Integer)
    details = db.Column(db.Text)
    ip = db.Column(db.String(64))

    def to_dict(self):
        return {
            'id': self.id,
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S') if self.created_at else None,
            'user': self.user,
            'action': self.action,
            'entity': self.entity,
            'entity_id': self.entity_id,
            'details': self.details,
            'ip': self.ip,
        }


class CheckRule(db.Model):
    """Правило проверки: что и где должно (или не должно) быть.

    Виды:
        must_exist     — расширение с таким именем должно быть на каждой ноде
        must_not_exist — такого расширения не должно быть нигде
        min_version    — версия найденных расширений не ниже указанной
    """

    __tablename__ = 'check_rules'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    kind = db.Column(db.String(32), nullable=False)
    pattern = db.Column(db.String(200), nullable=False)
    version = db.Column(db.String(50))
    enabled = db.Column(db.Boolean, default=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'title': self.title,
            'kind': self.kind,
            'pattern': self.pattern,
            'version': self.version or '',
            'enabled': self.enabled,
        }


class User(db.Model):
    """Пользователь сайта. Пароли хранятся только в виде хеша.

    Пользователи из APP_USERS остаются как аварийный вход: если база
    недоступна или в ней не осталось администраторов, переменные окружения
    всё ещё пускают внутрь.
    """

    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='viewer')
    is_active = db.Column(db.Boolean, default=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login_at = db.Column(db.DateTime)

    def to_dict(self):
        return {
            'id': self.id,
            'username': self.username,
            'role': self.role,
            'is_active': self.is_active,
            'created_at': self.created_at.strftime('%d.%m.%Y') if self.created_at else None,
            'last_login_at': self.last_login_at.strftime('%d.%m.%Y %H:%M') if self.last_login_at else None,
        }


class Note(db.Model):
    """Заметка к ноде или расширению.

    Ключ сущности: для ноды — её id, для расширения — имя (оно стабильно
    между выгрузками, в отличие от id строки сессии, которая пересоздаётся).
    """

    __tablename__ = 'notes'
    __table_args__ = (
        db.UniqueConstraint('entity_type', 'entity_key', name='uq_note_entity'),
    )

    id = db.Column(db.Integer, primary_key=True)
    entity_type = db.Column(db.String(20), nullable=False, index=True)
    entity_key = db.Column(db.String(200), nullable=False, index=True)
    text = db.Column(db.Text, nullable=False)
    author = db.Column(db.String(100))
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'entity_type': self.entity_type,
            'entity_key': self.entity_key,
            'text': self.text,
            'author': self.author,
            'updated_at': self.updated_at.strftime('%d.%m.%Y %H:%M') if self.updated_at else None,
        }


class PatchFile(db.Model):
    """Файл расширения (.cfe/.cfu и подобные), привязанный к имени и версии.

    На диске лежит под случайным именем, исходное имя хранится отдельно —
    так файл с любого узла не перезапишет чужой и не выйдет за пределы
    каталога хранения.
    """

    __tablename__ = 'patch_files'

    id = db.Column(db.Integer, primary_key=True)
    node_id = db.Column(db.Integer, db.ForeignKey('nodes.id'), index=True)
    extension_name = db.Column(db.String(200), nullable=False, index=True)
    version = db.Column(db.String(50), index=True)
    original_name = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(64), nullable=False, unique=True)
    # путь относительно каталога хранилища: <нода>/<ГГГГ-ММ-ДД>/<файл>
    rel_path = db.Column(db.String(500))
    uploaded_on = db.Column(db.Date, index=True)
    size_bytes = db.Column(db.Integer, default=0)
    sha256 = db.Column(db.String(64))
    comment = db.Column(db.Text)
    uploaded_by = db.Column(db.String(100))
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    node = db.relationship('Node', backref='patch_files')

    def to_dict(self):
        return {
            'id': self.id,
            'extension_name': self.extension_name,
            'node_id': self.node_id,
            'node_name': self.node.name if self.node else '',
            'version': self.version or '',
            'rel_path': self.rel_path,
            'uploaded_on': self.uploaded_on.strftime('%d.%m.%Y') if self.uploaded_on else '',
            'original_name': self.original_name,
            'size_bytes': self.size_bytes or 0,
            'size_human': human_size(self.size_bytes or 0),
            'sha256': self.sha256,
            'comment': self.comment or '',
            'uploaded_by': self.uploaded_by,
            'uploaded_at': self.uploaded_at.strftime('%d.%m.%Y %H:%M') if self.uploaded_at else None,
        }


def human_size(size):
    value = float(size or 0)
    for unit in ('Б', 'КБ', 'МБ', 'ГБ'):
        if value < 1024 or unit == 'ГБ':
            return f'{value:.1f} {unit}' if unit != 'Б' else f'{int(value)} {unit}'
        value /= 1024
    return f'{value:.1f} ГБ'


class ExtensionArchive(db.Model):
    """Что когда-либо стояло на ноде — независимо от текущих выгрузок.

    Сессии живут по политике хранения и со временем удаляются, а этот
    каталог остаётся: он отвечает на вопрос «а что тут вообще было»
    и не даёт потерять историю расширения, снятого с ноды.
    """

    __tablename__ = 'extension_archive'
    __table_args__ = (
        db.UniqueConstraint('unique_id', 'node_id', name='uq_archive_ext_node'),
    )

    id = db.Column(db.Integer, primary_key=True)
    unique_id = db.Column(db.String(36), nullable=False, index=True)
    node_id = db.Column(db.Integer, db.ForeignKey('nodes.id'), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False, index=True)
    synonym = db.Column(db.Text)
    last_version = db.Column(db.String(50))
    first_seen = db.Column(db.DateTime, default=datetime.utcnow)
    last_seen = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    # При удалении ноды её записи каталога уходят вместе с ней:
    # node_id обязателен, обнулить его нельзя.
    node = db.relationship(
        'Node',
        backref=db.backref('archive_entries', cascade='all, delete-orphan'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'unique_id': self.unique_id,
            'node_id': self.node_id,
            'node_name': self.node.name if self.node else '',
            'name': self.name,
            'synonym': self.synonym or '',
            'last_version': self.last_version or '',
            'first_seen': self.first_seen.strftime('%d.%m.%Y') if self.first_seen else '',
            'last_seen': self.last_seen.strftime('%d.%m.%Y') if self.last_seen else '',
        }


class InstallTask(db.Model):
    """Задание на установку расширения на ноду.

    Создаётся на сайте, забирается расширением 1С вручную по кнопке
    и закрывается отчётом о результате. Автоматической установки нет.
    """
    __tablename__ = 'install_tasks'

    id = db.Column(db.Integer, primary_key=True)
    node_id = db.Column(db.Integer, db.ForeignKey('nodes.id'), nullable=False, index=True)
    # install — поставить расширение, delete — удалить его с ноды
    kind = db.Column(db.String(20), nullable=False, default='install', index=True)
    patch_file_id = db.Column(db.Integer, db.ForeignKey('patch_files.id'), nullable=True)
    extension_name = db.Column(db.String(200), nullable=False)
    version = db.Column(db.String(50))
    status = db.Column(db.String(20), nullable=False, default='pending', index=True)
    message = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    created_by = db.Column(db.String(100))
    processed_at = db.Column(db.DateTime)

    node = db.relationship(
        'Node',
        backref=db.backref('install_tasks', cascade='all, delete-orphan'),
    )
    patch_file = db.relationship('PatchFile')

    def to_dict(self):
        return {
            'id': self.id,
            'node_id': self.node_id,
            'node_name': self.node.name if self.node else '',
            'kind': self.kind or 'install',
            'extension_name': self.extension_name,
            'version': self.version or '',
            'status': self.status,
            'message': self.message or '',
            'created_at': self.created_at.strftime('%d.%m.%Y %H:%M') if self.created_at else '',
            'created_by': self.created_by or '',
            'processed_at': self.processed_at.strftime('%d.%m.%Y %H:%M') if self.processed_at else '',
            'file_id': self.patch_file_id,
            'file_name': self.patch_file.original_name if self.patch_file else '',
            'file_size': human_size(self.patch_file.size_bytes) if self.patch_file else '',
        }
