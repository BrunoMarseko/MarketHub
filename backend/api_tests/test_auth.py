import secrets
import uuid
from datetime import datetime, timedelta, timezone
import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.auth import access_token, decode_access, digest, ph, verify_password, ISSUER, AUDIENCE
from app.main import create_app
from test_api import Engine


def test_password_hash():
    password='A long test password 123'
    encoded=ph.hash(password)
    assert encoded.startswith('$argon2id$') and encoded!=password
    assert verify_password(encoded,password)
    assert not verify_password(encoded,'wrong')
    assert not verify_password('invalid hash',password)


def test_signed_access_token():
    key=secrets.token_hex(48); sid=uuid.uuid4()
    token=access_token(key,123,sid)
    assert decode_access(key,token)==(123,sid)
    with pytest.raises(HTTPException): decode_access(secrets.token_hex(48),token)


def test_expired_access_token():
    key=secrets.token_hex(48); now=datetime.now(timezone.utc)
    token=jwt.encode({'sub':'123','sid':str(uuid.uuid4()),'iat':now-timedelta(minutes=20),'exp':now-timedelta(minutes=5),'iss':ISSUER,'aud':AUDIENCE,'typ':'access'},key,algorithm='HS256')
    with pytest.raises(HTTPException): decode_access(key,token)


def test_refresh_hash():
    value=secrets.token_urlsafe(48)
    assert len(digest(value))==64 and digest(value)!=value
    assert digest(value)==digest(value) and digest(value)!=digest(value+'x')


def test_reject_role_assignment_and_hide_password():
    with TestClient(create_app(Engine)) as client:
        # Override the resource dependency to reach validation without live credentials.
        from app.auth import resources
        client.app.dependency_overrides[resources]=lambda: (None,None)
        r=client.post('/api/v1/auth/register',json={'email':'test@example.com','password':'secret-too-short'[:5],'full_name':'Test','roles':['admin']})
        assert r.status_code==422 and 'secre' not in r.text and 'extra_forbidden' in r.text
