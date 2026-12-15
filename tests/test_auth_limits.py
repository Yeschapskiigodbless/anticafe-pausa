import pytest


@pytest.mark.parametrize('path,limit', [('/login', 5), ('/forgot-password', 3)])
def test_auth_limit(client, monkeypatch, path, limit):
    monkeypatch.setattr('app.auth_limits.time.time', lambda: 1800000000)
    for _ in range(limit):
        assert client.post(path, data={'email': 'unknown@example.test', 'password': 'wrong'}).status_code != 429
    response = client.post(path, data={'email': 'unknown@example.test', 'password': 'wrong'})
    assert response.status_code == 429
    assert response.headers['Retry-After'] == '900'
    monkeypatch.setattr('app.auth_limits.time.time', lambda: 1800000900)
    assert client.post(path, data={'email': 'unknown@example.test', 'password': 'wrong'}).status_code != 429


def test_ip_limit(client, monkeypatch):
    monkeypatch.setattr('app.auth_limits.time.time', lambda: 1800000000)
    for i in range(10):
        assert client.post('/forgot-password', data={'email': f'{i}@example.test'}).status_code != 429
    assert client.post('/forgot-password', data={'email': 'new@example.test'}).status_code == 429


def test_csrf_and_headers(app, client):
    app.config.update(WTF_CSRF_ENABLED=True, WTF_CSRF_CHECK_DEFAULT=True)
    assert client.post('/login', data={'email': 'x@example.test'}).status_code == 400
    response = client.get('/login')
    assert response.headers['X-Frame-Options'] == 'DENY'
    assert response.headers['Cache-Control'] == 'no-store'
