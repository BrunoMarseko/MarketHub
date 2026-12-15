import hashlib
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from dotenv import dotenv_values
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

BASE = Path(__file__).resolve().parents[2]
router = APIRouter(prefix='/api/v1/auth', tags=['Authentication'])
ph = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)
DUMMY_HASH = ph.hash(secrets.token_urlsafe(32))
bearer = HTTPBearer(auto_error=False)
ISSUER = 'markethub'
AUDIENCE = 'markethub-api'


def auth_config():
    config = dotenv_values(BASE / '.env')
    raw = os.environ.get('AUTH_DATABASE_URL') or config.get('AUTH_DATABASE_URL')
    key = os.environ.get('AUTH_JWT_SECRET') or config.get('AUTH_JWT_SECRET')
    if not raw or not key or len(key) < 64:
        raise RuntimeError('Authentication configuration missing or JWT secret too short')
    url = make_url(raw)
    if url.username != 'markethub_auth' or url.database not in ('markethub','markethub_hardening'):
        raise RuntimeError('Unexpected authentication role or database')
    return create_engine(url, pool_pre_ping=True, hide_parameters=True, connect_args={'connect_timeout':5}), key


def q(connection, statement, /, **params):
    return connection.execute(text(statement), params)


def unauthorized():
    return HTTPException(401, 'Invalid credentials or session', headers={'WWW-Authenticate':'Bearer'})


def verify_password(encoded, password):
    try:
        return ph.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False


def digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def access_token(key, uid, sid):
    now = datetime.now(timezone.utc)
    return jwt.encode({'sub':str(uid),'sid':str(sid),'iat':now,'exp':now+timedelta(minutes=15),
                       'iss':ISSUER,'aud':AUDIENCE,'typ':'access'}, key, algorithm='HS256')


def decode_access(key, token):
    try:
        payload = jwt.decode(token,key,algorithms=['HS256'],issuer=ISSUER,audience=AUDIENCE,
                             options={'require':['sub','sid','iat','exp','iss','aud','typ']})
        if payload['typ'] != 'access':
            raise ValueError('Unexpected token type')
        uid = int(payload['sub'])
        if uid <= 0 or uid > 9223372036854775807:
            raise ValueError('Unexpected user id')
        return uid, uuid.UUID(payload['sid'])
    except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
        raise unauthorized() from None


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Register(StrictModel):
    email: EmailStr = Field(max_length=254)
    password: SecretStr = Field(min_length=12,max_length=128)
    full_name: str = Field(min_length=1,max_length=150)
    preferred_language: Literal['en','zh-TW'] = 'en'
    preferred_currency: Literal['TWD','USD','ZAR'] = 'TWD'


class Login(StrictModel):
    email: EmailStr = Field(max_length=254)
    password: SecretStr = Field(min_length=1,max_length=128)


class Refresh(StrictModel):
    refresh_token: SecretStr = Field(min_length=32,max_length=128)


class PasswordChange(StrictModel):
    current_password: SecretStr = Field(min_length=1,max_length=128)
    new_password: SecretStr = Field(min_length=12,max_length=128)


def resources(request: Request):
    if not getattr(request.app.state,'auth_engine',None):
        raise HTTPException(503,'Authentication unavailable')
    return request.app.state.auth_engine, request.app.state.auth_key


def profile(c, uid):
    user = q(c,'SELECT user_id,email,full_name,preferred_language,preferred_currency,status FROM users WHERE user_id=:u',u=uid).mappings().one_or_none()
    if user is None or user['status'] != 'active':
        raise unauthorized()
    roles = q(c,'SELECT role_name FROM roles JOIN user_roles USING(role_id) WHERE user_id=:u ORDER BY role_name',u=uid).scalars().all()
    return {**dict(user),'roles':roles}


def new_session(c, key, uid, expires=None):
    sid, token = uuid.uuid4(), secrets.token_urlsafe(48)
    if expires is None:
        expires = datetime.now(timezone.utc)+timedelta(days=7)
    q(c,'INSERT INTO refresh_sessions(session_id,user_id,token_hash,expires_at) VALUES (:s,:u,:h,:e)',s=sid,u=uid,h=digest(token),e=expires)
    return {'access_token':access_token(key,uid,sid),'refresh_token':token,'token_type':'bearer','expires_in':900}


def identity(creds: HTTPAuthorizationCredentials | None = Depends(bearer), res=Depends(resources)):
    if creds is None:
        raise unauthorized()
    engine,key = res
    uid,sid = decode_access(key,creds.credentials)
    with engine.connect() as c:
        if not q(c,'SELECT 1 FROM refresh_sessions WHERE session_id=:s AND user_id=:u AND revoked_at IS NULL AND expires_at>now()',s=sid,u=uid).first():
            raise unauthorized()
        return profile(c,uid),sid


@router.post('/register',status_code=201)
def register(body: Register,res=Depends(resources)):
    engine,_ = res
    name = body.full_name.strip()
    if not name:
        raise HTTPException(422,'Full name must not be blank')
    encoded = ph.hash(body.password.get_secret_value())
    with engine.begin() as c:
        uid = q(c,'SELECT public.mh_register_customer(:e,:h,:n,:l,:x)',e=str(body.email).strip().lower(),h=encoded,n=name,l=body.preferred_language,x=body.preferred_currency).scalar_one()
        if uid is None:
            raise HTTPException(409,'Email already registered')
        return profile(c,uid)


@router.post('/login')
def login(body: Login,res=Depends(resources)):
    engine,key = res
    with engine.begin() as c:
        user = q(c,'SELECT user_id,password_hash,status FROM users WHERE email=:e FOR UPDATE',e=str(body.email).strip().lower()).mappings().one_or_none()
        valid = verify_password(user['password_hash'] if user else DUMMY_HASH,body.password.get_secret_value())
        if not user or not valid or user['status']!='active':
            raise unauthorized()
        return new_session(c,key,user['user_id'])


@router.post('/refresh')
def refresh(body: Refresh,res=Depends(resources)):
    engine,key = res
    hashed = digest(body.refresh_token.get_secret_value())
    with engine.begin() as c:
        uid = q(c,'SELECT user_id FROM refresh_sessions WHERE token_hash=:h',h=hashed).scalar_one_or_none()
        if uid is None:
            raise unauthorized()
        status = q(c,'SELECT status FROM users WHERE user_id=:u FOR UPDATE',u=uid).scalar_one_or_none()
        if status != 'active':
            raise unauthorized()
        session = q(c,'SELECT session_id,expires_at FROM refresh_sessions WHERE token_hash=:h AND revoked_at IS NULL AND expires_at>now() FOR UPDATE',h=hashed).mappings().one_or_none()
        if session is None:
            raise unauthorized()
        q(c,'UPDATE refresh_sessions SET revoked_at=now() WHERE session_id=:s',s=session['session_id'])
        return new_session(c,key,uid,session['expires_at'])


@router.post('/logout',status_code=204)
def logout(body: Refresh,res=Depends(resources)):
    engine,_ = res
    with engine.begin() as c:
        q(c,'UPDATE refresh_sessions SET revoked_at=now() WHERE token_hash=:h AND revoked_at IS NULL',h=digest(body.refresh_token.get_secret_value()))


@router.get('/me')
def me(current=Depends(identity)):
    return current[0]


@router.post('/change-password',status_code=204)
def change_password(body: PasswordChange,current=Depends(identity),res=Depends(resources)):
    engine,_ = res
    uid,sid = current[0]['user_id'],current[1]
    with engine.begin() as c:
        user = q(c,'SELECT password_hash,status FROM users WHERE user_id=:u FOR UPDATE',u=uid).mappings().one_or_none()
        live = q(c,'SELECT 1 FROM refresh_sessions WHERE session_id=:s AND user_id=:u AND revoked_at IS NULL AND expires_at>now() FOR UPDATE',s=sid,u=uid).first()
        if not user or user['status']!='active' or not live or not verify_password(user['password_hash'],body.current_password.get_secret_value()):
            raise unauthorized()
        q(c,'UPDATE users SET password_hash=:h WHERE user_id=:u',h=ph.hash(body.new_password.get_secret_value()),u=uid)
        q(c,'UPDATE refresh_sessions SET revoked_at=now() WHERE user_id=:u AND revoked_at IS NULL',u=uid)
