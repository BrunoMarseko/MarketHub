"""Isolated role and SQL ownership tests using a small SQLite fixture.

The identity dependency is overridden only for these tests. SQL predicates
execute against real fixture rows, rather than a mock returning canned rows.
"""
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from app.auth import identity
from app.authorization import router, require_roles


@pytest.fixture
def sandbox():
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    with engine.begin() as c:
        for sql in [
            "ATTACH DATABASE ':memory:' AS public",
            'CREATE TABLE public.orders (order_id INTEGER, customer_id INTEGER, order_number TEXT, currency_code TEXT, subtotal NUMERIC, discount_amount NUMERIC, total_amount NUMERIC, created_at TEXT)',
            "INSERT INTO public.orders VALUES (11,1,'A','TWD',100,0,100,'2026-01-01'),(12,2,'B','TWD',200,0,200,'2026-01-01')",
            'CREATE TABLE public.stores (store_id INTEGER, owner_id INTEGER, store_name TEXT, slug TEXT, currency_code TEXT, approval_status TEXT)',
            "INSERT INTO public.stores VALUES (21,1,'One','one','TWD','approved'),(22,2,'Two','two','TWD','pending')",
            'CREATE TABLE public.roles (role_id INTEGER, role_name TEXT)',
            "INSERT INTO public.roles VALUES (1,'customer'),(2,'seller'),(3,'admin'),(4,'logistics')",
        ]:
            c.execute(text(sql))
    app = FastAPI()
    app.state.engine = engine
    app.include_router(router)
    state = {'profile': None}
    def fake_identity():
        if state['profile'] is None:
            raise HTTPException(401, 'Invalid credentials or session')
        return state['profile'], None
    app.dependency_overrides[identity] = fake_identity
    with TestClient(app) as client:
        yield client, state
    engine.dispose()


def act(state, *roles, uid=1):
    state['profile'] = {'user_id': uid, 'roles': list(roles)}


@pytest.mark.parametrize('path', ['/customer/orders','/customer/orders/11','/seller/stores','/seller/stores/21','/admin/roles'])
def test_guest_denied(sandbox, path):
    client, _ = sandbox
    assert client.get('/api/v1'+path).status_code == 401


def test_customer_order_isolation(sandbox):
    client, state = sandbox; act(state, 'customer')
    r = client.get('/api/v1/customer/orders'); assert r.status_code == 200
    assert [x['order_id'] for x in r.json()['items']] == [11]
    assert client.get('/api/v1/customer/orders/11').status_code == 200
    foreign = client.get('/api/v1/customer/orders/12'); missing = client.get('/api/v1/customer/orders/999')
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert client.get('/api/v1/customer/orders?limit=1&offset=1').json()['items'] == []


def test_seller_store_isolation(sandbox):
    client, state = sandbox; act(state, 'seller')
    r = client.get('/api/v1/seller/stores'); assert r.status_code == 200
    assert [x['store_id'] for x in r.json()['items']] == [21]
    assert client.get('/api/v1/seller/stores/21').status_code == 200
    assert client.get('/api/v1/seller/stores/22').status_code == 404


@pytest.mark.parametrize('role,path',[('customer','/seller/stores'),('customer','/admin/roles'),('seller','/customer/orders'),('seller','/admin/roles'),('logistics','/seller/stores'),('logistics','/admin/roles'),('admin','/customer/orders')])
def test_wrong_role_denied(sandbox, role, path):
    client, state = sandbox; act(state, role)
    assert client.get('/api/v1'+path).status_code == 403


def test_admin_and_multiple_roles(sandbox):
    client, state = sandbox; act(state, 'admin','seller')
    assert len(client.get('/api/v1/admin/roles').json()) == 4
    assert client.get('/api/v1/seller/stores/21').status_code == 200
    assert client.get('/api/v1/seller/stores/22').status_code == 404


def test_bad_policy():
    with pytest.raises(ValueError): require_roles('support')
    with pytest.raises(ValueError): require_roles()
