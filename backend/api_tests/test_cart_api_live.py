"""Opt-in hardening database lifecycle. Synthetic records retained."""
import os, secrets, uuid
from decimal import Decimal
from pathlib import Path
import pytest
from dotenv import dotenv_values
from sqlalchemy import create_engine,text
from sqlalchemy.engine import make_url
from fastapi.testclient import TestClient
from app.main import create_app

@pytest.mark.skipif(os.environ.get('MARKETHUB_CART_LIVE')!='1',reason='Opt-in isolated cart integration')
def test_live_cart_checkout():
    cfg=dotenv_values(Path(__file__).resolve().parents[2]/'.env')
    def url(key): return make_url(cfg[key]).set(database='markethub_hardening')
    db=create_engine(url('DATABASE_URL'),hide_parameters=True)
    app=create_app(lambda:create_engine(url('APP_DATABASE_URL'),hide_parameters=True),lambda:(create_engine(url('AUTH_DATABASE_URL'),hide_parameters=True),secrets.token_hex(48)))
    key=secrets.token_hex(8)
    try:
        with TestClient(app) as client:
            def call(method,path,status,headers=None,**kwargs):
                r=client.request(method,'/api/v1'+path,headers=headers,**kwargs)
                assert r.status_code==status,(method,path,r.status_code,r.text if '/auth/' not in path else 'Authentication response omitted')
                return r.json() if r.content else None
            def register(n):
                creds={'email':f'cart-{key}-{n}@example.com','password':secrets.token_urlsafe(24)}
                u=call('POST','/auth/register',201,json={**creds,'full_name':'Synthetic Cart User'})['user_id']
                tok=call('POST','/auth/login',200,json=creds)
                return u,{'Authorization':'Bearer '+tok['access_token']}
            uid,h=register(1); other,h2=register(2)
            with db.begin() as c:
                assert c.execute(text('SELECT current_database()')).scalar_one()=='markethub_hardening'
                cat=c.execute(text('SELECT category_id FROM categories WHERE is_active ORDER BY category_id LIMIT 1')).scalar_one()
                vs=[]; stores=[]
                for n in range(2):
                    sid=c.execute(text("INSERT INTO stores(owner_id,store_name,slug,currency_code,approval_status) VALUES (:u,:name,:name,'TWD','approved') RETURNING store_id"),{'u':other,'name':f'cart-{key}-{n}'}).scalar_one(); stores.append(sid)
                    pid=c.execute(text("INSERT INTO products(store_id,category_id,name,description,status) VALUES (:s,:cat,'Test','Synthetic','active') RETURNING product_id"),{'s':sid,'cat':cat}).scalar_one()
                    vid=c.execute(text("INSERT INTO product_variants(product_id,sku,variant_name,price) VALUES (:p,:sku,'Standard',100) RETURNING variant_id"),{'p':pid,'sku':f'cart-{key}-{n}'}).scalar_one(); vs.append(vid)
                    c.execute(text("SELECT adjust_inventory(:v,5,'restock')"),{'v':vid})
                c.execute(text("INSERT INTO coupons(store_id,code,discount_type,discount_value,starts_at,ends_at) VALUES (:s,:code,'percentage',10,now()-interval '1 day',now()+interval '1 day')"),{'s':stores[0],'code':'CART-'+key.upper()})
            address={'recipient_name':'Test','phone_number':'000','country_code':'TW','region':'Test','city':'Test','address_line':'Test','is_default':True}
            a=call('POST','/customer/addresses',201,h,json=address)['address_id']
            b=call('POST','/customer/addresses',201,h,json=address)['address_id']
            assert sum(x['is_default'] for x in call('GET','/customer/addresses',200,h))==1
            call('PATCH',f'/customer/addresses/{a}',404,h2,json={'city':'Other'})
            call('PATCH',f'/customer/addresses/{a}',200,h,json={'is_default':True})
            assert call('GET','/customer/addresses',200,h)[0]['address_id']==a
            for v in vs: call('POST','/customer/cart/items',200,h,json={'variant_id':v,'quantity':1})
            call('POST','/customer/cart/items',409,h,json={'variant_id':vs[0],'quantity':5})
            call('PATCH',f'/customer/cart/items/{vs[0]}',404,h2,json={'quantity':1})
            call('PATCH',f'/customer/cart/items/{vs[0]}',200,h,json={'quantity':2})
            call('DELETE',f'/customer/cart/items/{vs[1]}',204,h)
            call('POST','/customer/cart/items',200,h,json={'variant_id':vs[1],'quantity':1})
            body={'address_id':a,'currency':'TWD','coupons':{str(stores[0]):'CART-'+key.upper()}}
            quote=call('POST','/customer/checkout/preview',200,h,json=body)
            assert Decimal(quote['total_amount'])==280
            call('POST','/customer/checkout/preview',409,h2,json=body)
            call('POST','/customer/checkout',402,h,json={**body,'idempotency_key':str(uuid.uuid4()),'simulate_success':False})
            assert len(call('GET','/customer/cart',200,h)['items'])==2
            purchase={**body,'idempotency_key':str(uuid.uuid4())}
            oid=call('POST','/customer/checkout',200,h,json=purchase)['order_id']
            assert call('POST','/customer/checkout',200,h,json=purchase)['order_id']==oid
            assert call('GET','/customer/cart',200,h)['items']==[]
            assert len(call('GET',f'/customer/orders/{oid}/items',200,h))==2
            assert Decimal(call('GET',f'/customer/orders/{oid}/payment',200,h)['amount'])==280
            call('GET',f'/customer/orders/{oid}/items',404,h2)
            call('GET',f'/customer/orders/{oid}/payment',404,h2)
            call('DELETE','/customer/cart/items',204,h2)
            with db.connect() as c:
                assert c.execute(text('SELECT count(*) FROM seller_orders WHERE order_id=:o'),{'o':oid}).scalar_one()==2
                for v,qty in zip(vs,[3,4]): assert c.execute(text('SELECT quantity FROM inventory WHERE variant_id=:v'),{'v':v}).scalar_one()==qty
    finally: db.dispose()
