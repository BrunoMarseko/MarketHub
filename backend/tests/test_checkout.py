import uuid
from contextlib import contextmanager
import pytest
from sqlalchemy import text,inspect
from app.db import make_engine
from app.checkout import checkout,CheckoutError
from test_catalogue import fixture_product

@pytest.fixture
def setup():
    e=make_engine()
    with e.connect() as c:
        tx=c.begin()
        try:
            def q(s,**p): return c.execute(text(s),p)
            u=q("INSERT INTO users(email,password_hash,full_name,preferred_currency) VALUES (:e,'test-only','Buyer','TWD') RETURNING user_id",e=uuid.uuid4().hex+'@example.invalid').scalar_one()
            q("INSERT INTO user_roles(user_id,role_id) SELECT :u,role_id FROM roles WHERE role_name='customer'",u=u)
            a=q("INSERT INTO addresses(user_id,recipient_name,phone_number,country_code,region,city,address_line) VALUES (:u,'Test','000','TW','Test','Test','Test') RETURNING address_id",u=u).scalar_one()
            cart=q('INSERT INTO carts(user_id) VALUES (:u) RETURNING cart_id',u=u).scalar_one()
            variants=[]
            for _ in range(2):
                _,v,_=fixture_product(c); variants.append(v)
                q("SELECT adjust_inventory(:v,2,'restock')",v=v)
                q('INSERT INTO cart_items(cart_id,variant_id,quantity) VALUES (:c,:v,1)',c=cart,v=v)
            class Adapter:
                @contextmanager
                def begin(self):
                    with c.begin_nested(): yield c
            yield c,Adapter(),u,a,cart,variants
        finally: tx.rollback()
    e.dispose()

def test_checkout_tables():
    e=make_engine()
    try: assert {'carts','cart_items','checkout_requests','orders','seller_orders','order_items','payments','refunds'} <= set(inspect(e).get_table_names())
    finally: e.dispose()

def test_multivendor_checkout(setup):
    c,e,u,a,cart,vs=setup
    oid=checkout(e,u,a,'TWD',uuid.uuid4())
    assert c.execute(text('SELECT count(*) FROM seller_orders WHERE order_id=:o'),{'o':oid}).scalar_one()==2
    assert c.execute(text('SELECT amount FROM payments WHERE order_id=:o'),{'o':oid}).scalar_one()==200
    assert c.execute(text('SELECT count(*) FROM cart_items WHERE cart_id=:c'),{'c':cart}).scalar_one()==0
    for v in vs: assert c.execute(text('SELECT quantity FROM inventory WHERE variant_id=:v'),{'v':v}).scalar_one()==1

def test_idempotency(setup):
    c,e,u,a,cart,vs=setup; k=uuid.uuid4()
    assert checkout(e,u,a,'TWD',k)==checkout(e,u,a,'TWD',k)

def test_payment_failure(setup):
    c,e,u,a,cart,vs=setup
    assert checkout(e,u,a,'TWD',uuid.uuid4(),False) is None
    assert c.execute(text('SELECT count(*) FROM orders WHERE customer_id=:u'),{'u':u}).scalar_one()==0
    assert c.execute(text('SELECT count(*) FROM cart_items WHERE cart_id=:c'),{'c':cart}).scalar_one()==2

def test_insufficient_stock(setup):
    c,e,u,a,cart,vs=setup
    c.execute(text('UPDATE cart_items SET quantity=3 WHERE cart_id=:c'),{'c':cart})
    with pytest.raises(CheckoutError): checkout(e,u,a,'TWD',uuid.uuid4())
    assert c.execute(text('SELECT count(*) FROM orders WHERE customer_id=:u'),{'u':u}).scalar_one()==0

def test_historical_price(setup):
    c,e,u,a,cart,vs=setup; oid=checkout(e,u,a,'TWD',uuid.uuid4())
    c.execute(text('UPDATE product_variants SET price=999 WHERE variant_id=:v'),{'v':vs[0]})
    assert c.execute(text('SELECT sum(line_total) FROM order_items JOIN seller_orders USING(seller_order_id) WHERE order_id=:o'),{'o':oid}).scalar_one()==200
