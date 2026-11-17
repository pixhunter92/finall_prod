# -*- coding: utf-8 -*-
import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402
from app.db import db  # noqa: E402


@pytest.fixture()
def app(tmp_path):
    application = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': f'sqlite:///{tmp_path / "test.db"}',
        'STORAGE_DIR': str(tmp_path / 'storage'),
        'USERS': {'admin': {'password': 'secret', 'role': 'admin'}},
        'AUTH_DISABLED': False,
    })

    with application.app_context():
        yield application


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def admin(client):
    import base64

    token = base64.b64encode(b'admin:secret').decode()
    client.environ_base['HTTP_AUTHORIZATION'] = f'Basic {token}'
    return client


@pytest.fixture()
def sample_file():
    def _make(name='Шаблон осмотра.epf', payload=b'EPF-BINARY-DATA'):
        return io.BytesIO(payload), name

    return _make
