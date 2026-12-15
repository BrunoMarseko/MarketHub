"""Opt-in PostgreSQL checks using the existing isolated auth fixture."""
import os
import pytest
from test_auth_live import live, register_login, header

pytestmark = pytest.mark.skipif(os.environ.get('MARKETHUB_AUTH_LIVE') != '1', reason='Opt-in isolated live authorization tests')


def test_live_customer_role_and_revocation(live):
    client, _, _ = live
    assert client.get('/api/v1/customer/orders').status_code == 401
    _, _, tokens = register_login(client)
    h = header(tokens)
    r = client.get('/api/v1/customer/orders', headers=h)
    assert r.status_code == 200, r.text
    assert r.json()['items'] == []
    assert client.get('/api/v1/customer/orders/9223372036854775807', headers=h).status_code == 404
    assert client.get('/api/v1/seller/stores', headers=h).status_code == 403
    assert client.get('/api/v1/admin/roles', headers=h).status_code == 403
    assert client.post('/api/v1/auth/logout', json={'refresh_token': tokens['refresh_token']}).status_code == 204
    assert client.get('/api/v1/customer/orders', headers=h).status_code == 401
