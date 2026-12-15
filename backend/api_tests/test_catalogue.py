from fastapi.testclient import TestClient
import pytest
from app.main import create_app
from app.auth import identity, resources
from test_api import Engine

@pytest.fixture
def client():
    app=create_app(Engine)
    app.dependency_overrides[resources]=lambda:(None,"unused-test-key")
    with TestClient(app) as c: yield c,app

@pytest.mark.parametrize('method,path,body',[
    ('post','/seller/stores',{'store_name':'Demo','slug':'demo'}),
    ('patch','/seller/stores/1',{'store_name':'Demo'}),
    ('get','/seller/stores/1/products',None),
    ('post','/seller/stores/1/products',{'category_id':1,'name':'Demo','description':'Demo'}),
    ('patch','/seller/products/1',{'status':'archived'}),
    ('post','/seller/products/1/variants',{'sku':'D','variant_name':'Demo','price':'1'}),
    ('get','/seller/products/1/variants',None),
    ('patch','/seller/variants/1',{'price':'1'}),
    ('post','/seller/variants/1/stock',{'delta':1,'reason':'Demo'}),
    ('get','/seller/variants/1/movements',None),
])
def test_protected_routes(client,method,path,body):
    c,app=client
    kwargs={'json':body} if body is not None else {}
    assert c.request(method,'/api/v1'+path,**kwargs).status_code==401
    app.dependency_overrides[identity]=lambda:({'user_id':1,'roles':['customer']},None)
    assert c.request(method,'/api/v1'+path,**kwargs).status_code==403

@pytest.mark.parametrize('method,path,body',[
    ('post','/seller/stores',{'store_name':'Demo','slug':'demo','owner_id':2}),
    ('post','/seller/stores',{'store_name':'Demo','slug':'demo','approval_status':'approved'}),
    ('patch','/seller/stores/1',{'commission_rate':'0'}),
    ('patch','/seller/stores/1',{'currency_code':'USD'}),
    ('patch','/seller/products/1',{'status':'suspended'}),
    ('patch','/seller/products/1',{}),
    ('post','/seller/products/1/variants',{'sku':'D','variant_name':'Demo','price':'0'}),
    ('post','/seller/products/1/variants',{'sku':'D','variant_name':'Demo','price':'1.00001'}),
    ('post','/seller/products/1/variants',{'sku':'D','variant_name':'Demo','price':'1','attributes':[]}),
    ('post','/seller/variants/1/stock',{'delta':0,'reason':'Demo'}),
    ('post','/seller/variants/1/stock',{'delta':1,'reason':'Demo','movement_type':'sale'}),
])
def test_reject_bad_input(client,method,path,body):
    c,app=client
    app.dependency_overrides[identity]=lambda:({'user_id':1,'roles':['seller']},None)
    assert c.request(method,'/api/v1'+path,json=body).status_code==422

@pytest.mark.parametrize('params',['?sort=price_asc','?min_price=2','?currency=TWD&min_price=9&max_price=2','?sort=bad','?limit=0'])
def test_public_filters(client,params):
    c,_=client
    assert c.get('/api/v1/products'+params).status_code==422

def test_public_price_sort(client):
    c,_=client
    assert c.get('/api/v1/products?currency=TWD&sort=price_desc&in_stock=true').json()=={'items':[],'limit':20,'offset':0}
