"""Run explicitly against a freshly migrated disposable database only."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from decimal import Decimal
import pytest
from sqlalchemy import text
from app.db import make_engine
from app.checkout import checkout, CheckoutError

@pytest.fixture
def engine():
    e=make_engine()
    try:
        assert e.url.database == 'markethub_hardening', 'Refusing to write outside disposable database'
        with e.connect() as c:
            assert c.execute(text('SELECT current_database()')).scalar_one() == 'markethub_hardening'
        yield e
    finally:
        e.dispose()

def q(conn, sql, **params):
    return conn.execute(text(sql), params)

def user(c):
    return q(c,"INSERT INTO users(email,password_hash,full_name,preferred_currency) VALUES (:e,'test-only','Concurrency test','TWD') RETURNING user_id",e=uuid.uuid4().hex+'@example.invalid').scalar_one()

def setup_purchase(e, buyers):
    with e.begin() as c:
        owner=user(c)
        tag=uuid.uuid4().hex
        s=q(c,"INSERT INTO stores(owner_id,store_name,slug,currency_code,approval_status) VALUES (:u,'Concurrency test',:tag,'TWD','approved') RETURNING store_id",u=owner,tag=tag).scalar_one()
        p=q(c,"INSERT INTO products(store_id,category_id,name,description,status) SELECT :s,category_id,'Concurrency test','Synthetic','active' FROM categories WHERE slug='gaming' RETURNING product_id",s=s).scalar_one()
        v=q(c,"INSERT INTO product_variants(product_id,sku,variant_name,price) VALUES (:p,:tag,'Default',100) RETURNING variant_id",p=p,tag=tag).scalar_one()
        q(c,"SELECT adjust_inventory(:v,1,'restock')",v=v)
        requests=[]
        for _ in range(buyers):
            u=user(c)
            q(c,"INSERT INTO user_roles(user_id,role_id) SELECT :u,role_id FROM roles WHERE role_name='customer'",u=u)
            a=q(c,"INSERT INTO addresses(user_id,recipient_name,phone_number,country_code,region,city,address_line) VALUES (:u,'Test','000','TW','Test','Test','Test') RETURNING address_id",u=u).scalar_one()
            cart=q(c,'INSERT INTO carts(user_id) VALUES (:u) RETURNING cart_id',u=u).scalar_one()
            q(c,'INSERT INTO cart_items(cart_id,variant_id,quantity) VALUES (:cart,:v,1)',cart=cart,v=v)
            requests.append((u,a,uuid.uuid4()))
    return v,requests

def race(e, requests):
    barrier=Barrier(2, timeout=10)
    def worker(req):
        u,a,key=req
        barrier.wait()
        try:
            return ('success',checkout(e,u,a,'TWD',key))
        except CheckoutError as err:
            return ('rejected',str(err))
    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(worker,requests))

def verify(e,v,oid):
    with e.connect() as c:
        assert q(c,'SELECT quantity FROM inventory WHERE variant_id=:v',v=v).scalar_one()==0
        assert q(c,'SELECT reconciled FROM v_inventory_reconciliation WHERE variant_id=:v',v=v).scalar_one()
        assert q(c,'SELECT count(*) FROM order_items WHERE variant_id=:v',v=v).scalar_one()==1
        assert q(c,'SELECT amount FROM payments WHERE order_id=:o',o=oid).scalar_one()==Decimal('100')

def test_two_buyers_last_unit(engine):
    v,requests=setup_purchase(engine,2)
    results=race(engine,requests)
    assert sorted(x[0] for x in results)==['rejected','success']
    assert 'insufficient stock' in next(x[1] for x in results if x[0]=='rejected')
    oid=next(x[1] for x in results if x[0]=='success')
    verify(engine,v,oid)
    with engine.connect() as c:
        assert q(c,'SELECT count(*) FROM orders WHERE customer_id IN (:a,:b)',a=requests[0][0],b=requests[1][0]).scalar_one()==1

def test_simultaneous_same_key(engine):
    v,requests=setup_purchase(engine,1)
    results=race(engine,requests*2)
    assert results[0]==results[1] and results[0][0]=='success'
    verify(engine,v,results[0][1])
    with engine.connect() as c:
        assert q(c,'SELECT count(*) FROM orders WHERE customer_id=:u',u=requests[0][0]).scalar_one()==1
