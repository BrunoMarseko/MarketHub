import pytest
from decimal import Decimal
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app.auth import identity
from app.authorization import business_engine
from app import analytics as a

PATHS=[('admin',p) for p in ['revenue','daily-sales','sellers','inventory','low-stock','order-status','refunds']]+[('seller',p) for p in ['revenue','daily-sales','low-stock','order-status','product-ratings']]
@pytest.fixture
def app():
    app=FastAPI(); app.include_router(a.router)
    app.dependency_overrides[business_engine]=lambda:None
    return app

@pytest.mark.parametrize('role,path',PATHS)
def test_guest(app,role,path):
    def deny(): raise HTTPException(401)
    app.dependency_overrides[identity]=deny
    assert TestClient(app).get(f'/api/v1/{role}/analytics/{path}').status_code==401

@pytest.mark.parametrize('role,path',PATHS)
def test_wrong_role(app,role,path):
    app.dependency_overrides[identity]=lambda:({'user_id':1,'roles':['customer']},None)
    assert TestClient(app).get(f'/api/v1/{role}/analytics/{path}').status_code==403

@pytest.mark.parametrize('path',[p for r,p in PATHS if r=='seller'])
def test_seller_scope(app,monkeypatch,path):
    app.dependency_overrides[identity]=lambda:({'user_id':17,'roles':['seller']},None)
    def fake(engine,sql,**params):
        assert 's.owner_id=:uid' in sql and params['uid']==17
        return [{'amount':Decimal('1.2345')}]
    monkeypatch.setattr(a,'rows',fake)
    assert TestClient(app).get('/api/v1/seller/analytics/'+path).json()==[{'amount':'1.2345'}]

def test_dates(app):
    app.dependency_overrides[identity]=lambda:({'user_id':1,'roles':['admin']},None)
    assert TestClient(app).get('/api/v1/admin/analytics/daily-sales?start=2026-02-01&end=2026-01-01').status_code==422

def test_hidden_product(app,monkeypatch):
    monkeypatch.setattr(a,'rows',lambda *args,**kwargs:[])
    assert TestClient(app).get('/api/v1/products/1/ratings').status_code==404
