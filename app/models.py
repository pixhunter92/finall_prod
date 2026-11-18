# -*- coding: utf-8 -*-
"""Модели сервиса шаблонов медицинских документов."""
from datetime import datetime

from .db import db


def human_size(size):
    size = size or 0
    for unit in ('Б', 'КБ', 'МБ', 'ГБ'):
        if size < 1024 or unit == 'ГБ':
            return f'{size:.0f} {unit}' if unit == 'Б' else f'{size:.1f} {unit}'
        size /= 1024
    return f'{size:.1f} ГБ'


class Node(db.Model):
    """Информационная база (нода), с которой приходят шаблоны."""
    __tablename__ = 'nodes'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description or '',
            'templates': TemplateFile.query.filter_by(node_id=self.id).count(),
        }


class TemplateFile(db.Model):
    """Одна загруженная версия файла шаблона для конкретной ноды."""
    __tablename__ = 'template_files'

    id = db.Column(db.Integer, primary_key=True)
    node_id = db.Column(db.Integer, db.ForeignKey('nodes.id'), index=True, nullable=False)

    # shmd — шаблоны меддокументов, pf — печатные формы, отчёты и обработки
    category = db.Column(db.String(20), nullable=False, default='shmd', index=True)
    name = db.Column(db.String(300), nullable=False, index=True)
    kind = db.Column(db.String(60))
    author = db.Column(db.String(150))
    comment = db.Column(db.Text)
    changed_at = db.Column(db.String(30))
    version_label = db.Column(db.String(100))
    archived = db.Column(db.Boolean, default=False)

    original_name = db.Column(db.String(255), nullable=False)
    ext = db.Column(db.String(10))
    size_bytes = db.Column(db.Integer, default=0)
    sha256 = db.Column(db.String(64), index=True)
    rel_path = db.Column(db.String(500))
    uploaded_on = db.Column(db.Date, index=True)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)
    uploaded_by = db.Column(db.String(100))

    node = db.relationship(
        'Node',
        backref=db.backref('files', cascade='all, delete-orphan'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'node_id': self.node_id,
            'node_name': self.node.name if self.node else '',
            'category': self.category or 'shmd',
            'name': self.name,
            'kind': self.kind or '',
            'author': self.author or '',
            'comment': self.comment or '',
            'changed_at': self.changed_at or '',
            'version_label': self.version_label or '',
            'archived': bool(self.archived),
            'original_name': self.original_name,
            'ext': self.ext or '',
            'size_bytes': self.size_bytes or 0,
            'size_human': human_size(self.size_bytes),
            'sha256': self.sha256 or '',
            'uploaded_on': self.uploaded_on.isoformat() if self.uploaded_on else '',
            'uploaded_at': self.uploaded_at.strftime('%d.%m.%Y %H:%M') if self.uploaded_at else '',
            'uploaded_by': self.uploaded_by or '',
        }
