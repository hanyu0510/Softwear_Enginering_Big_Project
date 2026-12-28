"""Avatar integration tests using the existing authenticated upload endpoint."""
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.modules.account.settings import Settings


@pytest.fixture
def env(tmp_path):
    app = create_app(Settings(require_email_verification=False, database_path=tmp_path / 'avatar.db', rate_limit_enabled=False))
    try:
        with TestClient(app) as client:
            users = []
            for name in ('alice', 'bob'):
                body = {'email': f'{name}@example.com', 'password': 'Password123', 'nickname': name}
                assert client.post('/api/v1/auth/register', json=body).status_code == 200
                data = client.post('/api/v1/auth/login', json={
                    'email': body['email'], 'password': body['password']}).json()['data']
                users.append((data['user']['id'], {'Authorization': 'Bearer ' + data['token']}))
            yield app, client, users
    finally:
        app.state.orm_engine.dispose()


def upload(client, header, color='red'):
    output = BytesIO()
    image = Image.new('RGB', (800, 600), color)
    exif = image.getexif()
    exif[270] = 'private metadata'
    image.save(output, format='JPEG', exif=exif)
    response = client.post('/api/v1/uploads/image', headers=header,
                           files={'file': ('avatar.jpg', output.getvalue(), 'image/jpeg')})
    assert response.status_code == 200, response.text
    return response.json()['data']


def patch(client, header, file_id, **fields):
    return client.patch('/api/v1/me', headers=header, json={'avatarFileId': file_id, **fields})


def test_upload_link_public_copy_and_original_stays_private(env):
    app, client, ((a, ah), (_, bh)) = env
    uploaded = upload(client, ah)
    # 私有原图和不存在的文件对游客均不可见，公开头像使用独立副本。
    original = client.get(uploaded['url'])
    assert original.status_code == 404
    assert original.json()['code'] == 40401
    assert client.get(uploaded['url'], headers=ah).status_code == 200
    assert client.get(uploaded['url'], headers=bh).status_code == 404
    response = patch(client, ah, uploaded['fileId'], nickname='New nickname')
    assert response.status_code == 200, response.text
    url = response.json()['data']['avatar_url']
    assert response.json()['data']['nickname'] == 'New nickname'
    assert url.startswith(f'/api/v1/users/{a}/avatar/')
    public = client.get(url)
    assert public.status_code == 200
    assert public.headers['content-type'] == 'image/jpeg'
    assert public.headers['cache-control'] == 'no-store'
    with Image.open(BytesIO(public.content)) as image:
        assert max(image.size) <= 512
        assert not image.getexif()
    assert client.get(url, headers=bh).status_code == 200
    assert client.get(uploaded['url']).status_code == 404
    assert client.get(uploaded['url'], headers=bh).status_code == 404
    assert client.get('/api/v1/me', headers=ah).json()['data']['avatar_url'] == url
    assert client.get(f'/api/v1/users/{a}').json()['data']['avatar_url'] == url
    assert client.get('/api/v1/config', headers=ah).json()['data']['avatarUpdateEnabled'] is True


def test_other_users_file_and_unknown_file_cannot_change_profile(env):
    _, client, ((_, ah), (_, bh)) = env
    file_id = upload(client, ah)['fileId']
    for value in (file_id, 'file_missing'):
        response = patch(client, bh, value, nickname='Must not save')
        assert response.status_code == 404
        assert response.json()['code'] == 40401
        assert client.get('/api/v1/me', headers=bh).json()['data']['nickname'] == 'bob'


@pytest.mark.parametrize('mutation,code', [
    ('mime', 40001), ('content', 40001), ('missing', 40401),
    ('outside', 40401), ('oversized_pixels', 40001),
])
def test_invalid_upload_records_are_rechecked_and_atomic(env, tmp_path, mutation, code):
    app, client, ((_, ah), _) = env
    file_id = upload(client, ah)['fileId']
    with app.state.database.connection() as conn:
        source = Path(conn.execute('SELECT stored_path FROM uploaded_files WHERE id=?', (file_id,)).fetchone()[0])
        if mutation == 'mime':
            conn.execute("UPDATE uploaded_files SET mime_type='text/html' WHERE id=?", (file_id,))
        elif mutation == 'content':
            source.write_text('not an image')
        elif mutation == 'missing':
            source.unlink()
        elif mutation == 'outside':
            outside = tmp_path / 'outside.jpg'
            outside.write_bytes(source.read_bytes())
            conn.execute('UPDATE uploaded_files SET stored_path=? WHERE id=?', (str(outside), file_id))
        else:
            Image.new('RGB', (4001, 4000)).save(source, format='JPEG')
    response = patch(client, ah, file_id, nickname='Must not save')
    assert response.json()['code'] == code, response.text
    user = client.get('/api/v1/me', headers=ah).json()['data']
    assert user['nickname'] == 'alice'
    assert user['avatar_url'] is None


def test_duplicate_email_rolls_back_avatar_and_removes_uncommitted_copy(env):
    app, client, ((_, ah), _) = env
    file_id = upload(client, ah)['fileId']
    response = patch(client, ah, file_id, email='bob@example.com', nickname='Must not save')
    assert response.status_code == 409, response.text
    user = client.get('/api/v1/me', headers=ah).json()['data']
    assert user['nickname'] == 'alice'
    assert user['avatar_url'] is None
    assert list(app.state.integrations.uploads.avatar_dir.rglob('*.jpg')) == []


def test_replacement_revokes_old_url_and_missing_files_are_404(env):
    app, client, ((a, ah), (b, _)) = env
    first = patch(client, ah, upload(client, ah)['fileId']).json()['data']['avatar_url']
    second = patch(client, ah, upload(client, ah, 'blue')['fileId']).json()['data']['avatar_url']
    assert first != second
    assert client.get(first).status_code == 404
    assert client.get(second).status_code == 200
    assert client.get(second.replace(a, b)).status_code == 404
    assert client.get(f'/api/v1/users/{a}/avatar/not-a-version').status_code == 404
    app.state.integrations.uploads._path(a, second.rsplit('/', 1)[-1]).unlink()
    assert client.get(second).status_code == 404


def test_avatar_survives_new_app_and_omitted_field_stays_unchanged(env):
    app, client, ((_, ah), _) = env
    url = patch(client, ah, upload(client, ah)['fileId']).json()['data']['avatar_url']
    changed = client.patch('/api/v1/me', headers=ah, json={'nickname': 'Still same avatar'})
    assert changed.json()['data']['avatar_url'] == url
    assert client.patch('/api/v1/me', json={'avatarFileId': 'file_missing'}).status_code == 401
    second = create_app(app.state.settings)
    try:
        with TestClient(second) as reopened:
            assert reopened.get(url).status_code == 200
    finally:
        second.state.orm_engine.dispose()
