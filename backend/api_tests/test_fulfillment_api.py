import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.auth import identity
from app.authorization import business_engine
from app import fulfillment_api as f

@pytest.fixture
def app():
    a=FastAPI(); a.include_router(f.router); return a

@pytest.mark.parametrize('role',['customer','seller','logistics','admin'])
@pytest.mark.parametrize('suffix,method',[('','GET'),('/1','GET'),('/1/history','GET'),('/1/shipment','GET'),('/1/status','PATCH')])
def test_guest(app,role,suffix,method):
    # Identity itself is covered by existing auth tests; override resources to avoid database setup.
    from fastapi import HTTPException
    def deny(): raise HTTPException(401)
    app.dependency_overrides[identity]=deny
    assert TestClient(app).request(method,'/api/v1/'+role+'/seller-orders'+suffix,json={'status':'cancelled'} if method=='PATCH' else None).status_code==401

@pytest.mark.parametrize('role,target',[('customer','processing'),('seller','delivered'),('logistics','cancelled')])
def test_role_transition(app,role,target):
    app.dependency_overrides[identity]=lambda:({'user_id':1,'roles':[role]},None)
    app.dependency_overrides[business_engine]=lambda:None
    assert TestClient(app).patch('/api/v1/'+role+'/seller-orders/1/status',json={'status':target}).status_code==403

@pytest.mark.parametrize('body',[{'status':'shipped'},{'status':'paid'},{'status':'cancelled','actor_id':2},{'status':'packed','carrier':'x'}])
def test_validation(app,body):
    app.dependency_overrides[identity]=lambda:({'user_id':1,'roles':['seller']},None)
    app.dependency_overrides[business_engine]=lambda:None
    assert TestClient(app).patch('/api/v1/seller/seller-orders/1/status',json=body).status_code==422
