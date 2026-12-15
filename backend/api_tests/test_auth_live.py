"""Opt-in live integration. Creates synthetic users only in markethub_hardening."""
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from app.main import create_app
from app.auth import digest

pytestmark=pytest.mark.skipif(os.environ.get('MARKETHUB_AUTH_LIVE')!='1',reason='Opt-in isolated live authentication tests')

@pytest.fixture(scope='module')
def live():
    cfg=dotenv_values(Path(__file__).resolve().parents[2]/'.env')
    app_url=make_url(cfg['APP_DATABASE_URL']).set(database='markethub_hardening')
    auth_url=make_url(cfg['AUTH_DATABASE_URL']).set(database='markethub_hardening')
    key=secrets.token_hex(48)
    app=create_app(lambda:create_engine(app_url,hide_parameters=True),lambda:(create_engine(auth_url,hide_parameters=True),key))
    with TestClient(app) as client:
        yield client, app.state.auth_engine, app.state.engine


def register_login(client):
    email=f'auth-test-{secrets.token_hex(10)}@example.com'; password='Long integration password 123!'
    r=client.post('/api/v1/auth/register',json={'email':email,'password':password,'full_name':'Synthetic Auth Test'})
    assert r.status_code==201,r.text
    assert r.json()['roles']==['customer'] and 'password_hash' not in r.json()
    return email,password,client.post('/api/v1/auth/login',json={'email':email,'password':password}).json()


def header(tokens): return {'Authorization':'Bearer '+tokens['access_token']}


def test_live_registration_login_rotation_logout(live):
    client,auth,_=live; email,password,tokens=register_login(client)
    assert client.post('/api/v1/auth/register',json={'email':email,'password':password,'full_name':'Duplicate'}).status_code==409
    assert client.post('/api/v1/auth/login',json={'email':email,'password':'wrong'}).status_code==401
    assert client.get('/api/v1/auth/me',headers=header(tokens)).json()['email']==email
    with auth.connect() as c:
        assert c.execute(text('SELECT count(*) FROM refresh_sessions WHERE token_hash=:h'),{'h':digest(tokens['refresh_token'])}).scalar_one()==1
    r=client.post('/api/v1/auth/refresh',json={'refresh_token':tokens['refresh_token']}); assert r.status_code==200,r.text
    rotated=r.json()
    assert client.post('/api/v1/auth/refresh',json={'refresh_token':tokens['refresh_token']}).status_code==401
    assert client.get('/api/v1/auth/me',headers=header(tokens)).status_code==401
    assert client.get('/api/v1/auth/me',headers=header(rotated)).status_code==200
    assert client.post('/api/v1/auth/logout',json={'refresh_token':rotated['refresh_token']}).status_code==204
    assert client.get('/api/v1/auth/me',headers=header(rotated)).status_code==401


def test_live_password_change(live):
    client,_,_=live; email,password,tokens=register_login(client)
    new='Another long password 456!'
    assert client.post('/api/v1/auth/change-password',headers=header(tokens),json={'current_password':password,'new_password':new}).status_code==204
    assert client.get('/api/v1/auth/me',headers=header(tokens)).status_code==401
    assert client.post('/api/v1/auth/login',json={'email':email,'password':password}).status_code==401
    assert client.post('/api/v1/auth/login',json={'email':email,'password':new}).status_code==200


def test_live_concurrent_refresh(live):
    client,_,_=live; _,_,tokens=register_login(client)
    def rotate(_): return client.post('/api/v1/auth/refresh',json={'refresh_token':tokens['refresh_token']}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(rotate,range(2)))==[200,401]


def test_live_role_boundaries(live):
    _,auth,app=live
    for engine,sql in [(app,'SELECT password_hash FROM users LIMIT 1'),(auth,'SELECT * FROM payments LIMIT 1'),(auth,'INSERT INTO user_roles(user_id,role_id) VALUES (1,1)'),(auth,'CREATE TABLE public.auth_probe(id int)')]:
        with engine.connect() as c:
            with pytest.raises(DBAPIError) as err: c.execute(text(sql))
            assert getattr(err.value.orig,'sqlstate',None)=='42501'
