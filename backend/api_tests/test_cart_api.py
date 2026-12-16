import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app.cart_api import router
from app.auth import identity
from app.authorization import business_engine

@pytest.fixture
def app():
    app=FastAPI(); app.include_router(router)
    def no_db(): return None
    app.dependency_overrides[business_engine]=no_db
    return app

@pytest.mark.parametrize('method,path,body',[
 ('GET','/cart',None),('POST','/cart/items',{'variant_id':1,'quantity':1}),
 ('PATCH','/cart/items/1',{'quantity':1}),('DELETE','/cart/items/1',None),('DELETE','/cart/items',None),
 ('GET','/addresses',None),('POST','/addresses',{'recipient_name':'A','phone_number':'123','country_code':'TW','region':'R','city':'C','address_line':'L'}),
 ('PATCH','/addresses/1',{'city':'C'}),('POST','/checkout/preview',{'address_id':1}),
 ('POST','/checkout',{'address_id':1,'idempotency_key':'00000000-0000-0000-0000-000000000001'}),
 ('GET','/orders/1/items',None),('GET','/orders/1/payment',None)])
def test_protection(app,method,path,body):
    def guest(): raise HTTPException(401,'Unauthorized')
    app.dependency_overrides[identity]=guest
    with TestClient(app) as client:
        assert client.request(method,'/api/v1/customer'+path,json=body).status_code==401
        app.dependency_overrides[identity]=lambda:({'user_id':1,'roles':['seller']},None)
        assert client.request(method,'/api/v1/customer'+path,json=body).status_code==403

@pytest.mark.parametrize('method,path,body',[
 ('POST','/cart/items',{'variant_id':1,'quantity':0}),('POST','/cart/items',{'variant_id':1,'quantity':True}),
 ('POST','/cart/items',{'variant_id':1,'quantity':1,'user_id':2}),('PATCH','/cart/items/1',{'quantity':-1}),
 ('PATCH','/addresses/1',{}),('PATCH','/addresses/1',{'city':None}),('PATCH','/addresses/1',{'user_id':2}),
 ('POST','/checkout/preview',{'address_id':1,'currency':'EUR'}),('POST','/checkout/preview',{'address_id':1,'coupons':{'0':'TEST'}}),
 ('POST','/checkout',{'address_id':1,'idempotency_key':'bad'}),('POST','/checkout/preview',{'address_id':1,'total_amount':0})])
def test_validation(app,method,path,body):
    app.dependency_overrides[identity]=lambda:({'user_id':1,'roles':['customer']},None)
    with TestClient(app) as client: assert client.request(method,'/api/v1/customer'+path,json=body).status_code==422

def test_checkout_mapping(app,monkeypatch):
    import app.cart_api as module
    app.dependency_overrides[identity]=lambda:({'user_id':42,'roles':['customer']},None)
    def fake(engine,uid,aid,currency,key,success,*,coupons):
        assert uid==42 and aid==3 and currency=='TWD' and coupons=={5:'TEST'}
        return 77 if success else None
    monkeypatch.setattr(module,'checkout',fake)
    body={'address_id':3,'idempotency_key':'00000000-0000-0000-0000-000000000001','coupons':{'5':'TEST'}}
    with TestClient(app) as client:
        assert client.post('/api/v1/customer/checkout',json=body).json()=={'order_id':77,'status':'succeeded'}
        assert client.post('/api/v1/customer/checkout',json={**body,'simulate_success':False}).status_code==402
