# -*- coding: utf-8 -*-
import json

from app.models import TemplateFile


def test_health(client):
    response = client.get('/health')
    assert response.status_code == 200
    assert response.get_json()['status'] == 'ok'


def test_portal_renders(client):
    assert client.get('/').status_code == 200
    assert client.get('/templates').status_code == 200


def test_patches_section(client):
    response = client.get('/patches')
    assert response.status_code == 200
    assert 'Патчи и расширения' in response.get_data(as_text=True)


def test_templates_page_has_groups(client):
    html = client.get('/templates').get_data(as_text=True)
    assert 'Актуальные шаблоны' in html
    assert 'Архивные шаблоны' in html
    assert 'На главную' in html


def test_upload_requires_auth(client):
    response = client.post('/api/templates', data={'node': 'База 1'})
    assert response.status_code == 401


def test_node_created_and_listed(admin):
    response = admin.post('/api/templates', data={
        'node': 'База 1',
        'meta': json.dumps([]),
    })
    # нет файлов — отказ, но нода уже создана
    assert response.status_code == 400

    nodes = admin.get('/api/templates/nodes').get_json()
    assert [node['name'] for node in nodes] == ['База 1']


def test_upload_and_list(admin, app, sample_file):
    payload, filename = sample_file()

    response = admin.post('/api/templates', data={
        'node': 'База 1',
        'meta': json.dumps([{'filename': filename, 'name': 'Осмотр', 'kind': 'EPFШаблон'}]),
        'files': [(payload, filename)],
    }, content_type='multipart/form-data')

    assert response.status_code == 201
    body = response.get_json()
    assert body['created'] == 1

    items = admin.get('/api/templates').get_json()
    assert len(items) == 1
    assert items[0]['name'] == 'Осмотр'
    assert items[0]['kind'] == 'EPFШаблон'
    assert items[0]['node_name'] == 'База 1'


def test_dedupe_same_hash(admin, sample_file):
    _, filename = sample_file()

    # каждый запрос — свой поток: werkzeug закрывает файл после чтения
    for _ in range(2):
        payload, _ = sample_file()
        admin.post('/api/templates', data={
            'node': 'База 1',
            'meta': json.dumps([{'filename': filename, 'name': 'Осмотр'}]),
            'files': [(payload, filename)],
        }, content_type='multipart/form-data')

    with admin.application.app_context():
        assert TemplateFile.query.count() == 1


def test_latest_version_wins(admin, sample_file):
    first, filename = sample_file(payload=b'AAA')
    second, _ = sample_file(payload=b'BBB')

    admin.post('/api/templates', data={
        'node': 'База 1',
        'meta': json.dumps([{'filename': filename, 'name': 'Осмотр'}]),
        'files': [(first, filename)],
    }, content_type='multipart/form-data')

    admin.post('/api/templates', data={
        'node': 'База 1',
        'meta': json.dumps([{'filename': filename, 'name': 'Осмотр'}]),
        'files': [(second, filename)],
    }, content_type='multipart/form-data')

    latest = admin.get('/api/templates').get_json()
    assert len(latest) == 1

    history = admin.get('/api/templates?history=1').get_json()
    assert len(history) == 2


def test_missing_endpoint(admin, sample_file):
    payload, filename = sample_file()

    admin.post('/api/templates', data={
        'node': 'База 1',
        'meta': json.dumps([{'filename': filename, 'name': 'Осмотр'}]),
        'files': [(payload, filename)],
    }, content_type='multipart/form-data')

    with admin.application.app_context():
        digest = TemplateFile.query.first().sha256

    response = admin.post('/api/templates/missing', json={
        'node': 'База 1',
        'files': [{'name': 'Осмотр', 'sha256': digest}],
    })

    body = response.get_json()
    assert body['needed'] == []
    assert body['skipped'] == [digest]


def test_download_open_for_everyone(admin, app, sample_file):
    payload, filename = sample_file()

    admin.post('/api/templates', data={
        'node': 'База 1',
        'meta': json.dumps([{'filename': filename, 'name': 'Осмотр'}]),
        'files': [(payload, filename)],
    }, content_type='multipart/form-data')

    file_id = admin.get('/api/templates').get_json()[0]['id']

    anonymous = app.test_client()
    assert anonymous.get(f'/api/templates/{file_id}/file').status_code == 200

    response = admin.get(f'/api/templates/{file_id}/file')
    assert response.status_code == 200
    assert response.data == b'EPF-BINARY-DATA'


def test_delete_node_removes_files(admin, app, sample_file):
    payload, filename = sample_file()

    admin.post('/api/templates', data={
        'node': 'Временная',
        'meta': json.dumps([{'filename': filename, 'name': 'Осмотр'}]),
        'files': [(payload, filename)],
    }, content_type='multipart/form-data')

    with admin.application.app_context():
        from app.models import Node, TemplateFile
        from app.storage import full_path

        node = Node.query.filter_by(name='Временная').first()
        row = TemplateFile.query.first()
        path = full_path(row.rel_path)
        assert path.exists()
        node_id = node.id

    response = admin.delete(f'/api/templates/nodes/{node_id}')
    assert response.status_code == 200
    assert response.get_json()['files_removed'] == 1
    assert not path.exists()

    with admin.application.app_context():
        from app.models import Node, TemplateFile
        assert Node.query.count() == 0
        assert TemplateFile.query.count() == 0


def test_nodes_page_requires_admin_to_show_buttons(app, admin):
    anonymous = app.test_client()
    assert 'Удалить' not in anonymous.get('/nodes').get_data(as_text=True)

    assert 'Удалить' in admin.get('/nodes').get_data(as_text=True)
