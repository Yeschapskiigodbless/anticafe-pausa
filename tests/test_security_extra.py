from app.passwords import generate_password_hash, check_password_hash
from app.extensions import db
from app.models import User
from conftest import login_as


def test_argon2_random_salt():
    a, b = [generate_password_hash('ExamplePassword123!') for _ in range(2)]
    assert a.startswith('$argon2id$') and a != b
    assert check_password_hash(a, 'ExamplePassword123!')
    assert not check_password_hash(a, 'wrong')


def test_legacy_login_upgrade(app, client, data):
    response = client.post('/login', data={'email':'customer-test@example.test','password':'TestPass123!'})
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(User, data['customer']).password_hash.startswith('$argon2id$')


def test_sql_injection_login(client, data):
    response = client.post('/login', data={'email':"' OR 1=1 --", 'password':'wrong'})
    assert response.status_code == 401
    with client.session_transaction() as session:
        assert 'user_id' not in session


def test_stored_xss_admin_view(app, client, data):
    payload = '<script>alert(1)</script>'
    with app.app_context():
        user = db.session.get(User, data['customer'])
        user.name = payload
        db.session.commit()
    login_as(client, data['admin'])
    response = client.get('/staff/users')
    assert response.status_code == 200
    assert payload.encode() not in response.data
    assert b'&lt;script&gt;alert(1)&lt;/script&gt;' in response.data
