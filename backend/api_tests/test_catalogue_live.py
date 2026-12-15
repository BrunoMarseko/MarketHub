"""Opt-in PostgreSQL lifecycle test; synthetic records remain in hardening DB."""
import os
import secrets
from pathlib import Path
import pytest
from dotenv import dotenv_values
from sqlalchemy import create_engine,text
from sqlalchemy.engine import make_url
from fastapi.testclient import TestClient
from app.main import create_app

@pytest.mark.skipif(os.environ.get('MARKETHUB_CATALOGUE_LIVE')!='1',reason='Opt-in isolated catalogue integration')
def test_live_catalogue_lifecycle():
    cfg=dotenv_values(Path(__file__).resolve().parents[2]/'.env')
    def url(key): return make_url(cfg[key]).set(database='markethub_hardening')
    admin_engine=create_engine(url('DATABASE_URL'),hide_parameters=True)
    app=create_app(lambda:create_engine(url('APP_DATABASE_URL'),hide_parameters=True),lambda:(create_engine(url('AUTH_DATABASE_URL'),hide_parameters=True),secrets.token_hex(48)))
    key=secrets.token_hex(8)
    try:
        with admin_engine.connect() as c:
            assert c.execute(text('SELECT current_database()')).scalar_one()=='markethub_hardening'
            cat=c.execute(text('SELECT category_id FROM categories WHERE is_active ORDER BY category_id LIMIT 1')).scalar_one()
        with TestClient(app) as client:
            def call(method,path,expected,headers=None,**kwargs):
                r=client.request(method,'/api/v1'+path,headers=headers,**kwargs)
                assert r.status_code==expected,(method,path,r.status_code,r.text if '/auth/' not in path else 'Authentication response omitted')
                return r.json() if r.content else None
            def seller(n):
                credentials={'email':f'catalogue-{key}-{n}@example.com','password':secrets.token_urlsafe(24)}
                profile=call('POST','/auth/register',201,json={**credentials,'full_name':'Synthetic Catalogue Seller'})
                with admin_engine.begin() as c:
                    c.execute(text("INSERT INTO user_roles(user_id,role_id) SELECT :uid,role_id FROM roles WHERE role_name='seller'"),{'uid':profile['user_id']})
                tok=call('POST','/auth/login',200,json=credentials)
                return {'Authorization':'Bearer '+tok['access_token']},profile['user_id']
            a,uid=seller(1); b,_=seller(2)
            store=call('POST','/seller/stores',201,a,json={'store_name':'Catalogue '+key,'slug':'catalogue-'+key})
            sid=store['store_id']; assert store['approval_status']=='pending'
            call('GET',f'/stores/{sid}',404)
            call('PATCH',f'/seller/stores/{sid}',404,b,json={'store_name':'Other'})
            call('PATCH',f'/seller/stores/{sid}',200,a,json={'description':'Updated'})
            body={'category_id':cat,'name':'Catalogue '+key,'description':'Synthetic test product'}
            call('POST',f'/seller/stores/{sid}/products',404,b,json=body)
            product=call('POST',f'/seller/stores/{sid}/products',201,a,json=body)
            pid=product['product_id']; assert product['status']=='draft'
            call('PATCH',f'/seller/products/{pid}',404,b,json={'name':'Other'})
            call('PATCH',f'/seller/products/{pid}',409,a,json={'status':'active'})
            call('GET',f'/products/{pid}',404)
            variant_body={'sku':'SKU-'+key,'variant_name':'Standard','price':'125.1234','attributes':{'color':'black'}}
            variant=call('POST',f'/seller/products/{pid}/variants',201,a,json=variant_body)
            vid=variant['variant_id']; assert variant['price']=='125.1234'
            call('POST',f'/seller/products/{pid}/variants',409,a,json=variant_body)
            assert call('GET',f'/seller/products/{pid}/variants',200,a)['items'][0]['stock']==0
            call('PATCH',f'/seller/variants/{vid}',404,b,json={'price':'1'})
            call('POST',f'/seller/variants/{vid}/stock',404,b,json={'delta':5,'reason':'Other'})
            assert call('POST',f'/seller/variants/{vid}/stock',200,a,json={'delta':10,'reason':'Initial stock'})['quantity']==10
            call('POST',f'/seller/variants/{vid}/stock',422,a,json={'delta':-11,'reason':'Oversell attempt'})
            movements=call('GET',f'/seller/variants/{vid}/movements',200,a)['items']; assert len(movements)==1 and movements[0]['quantity_after']==10
            call('GET',f'/seller/variants/{vid}/movements',404,b)
            with admin_engine.begin() as c:
                # Approval fixture only; seller runtime cannot approve stores.
                c.execute(text("UPDATE stores SET approval_status='approved' WHERE store_id=:sid"),{'sid':sid})
                assert c.execute(text('SELECT changed_by FROM inventory_movements WHERE variant_id=:vid'),{'vid':vid}).scalar_one()==uid
            call('GET',f'/stores/{sid}',200)
            call('PATCH',f'/seller/products/{pid}',200,a,json={'status':'active'})
            assert call('GET',f'/products/{pid}',200)['variants'][0]['stock']==10
            items=call('GET','/products',200,params={'q':key,'currency':'TWD','sort':'price_asc','in_stock':True})['items']
            assert len(items)==1 and items[0]['product_id']==pid
            call('PATCH',f'/seller/products/{pid}',200,a,json={'status':'archived'})
            call('GET',f'/products/{pid}',404)
            call('PATCH',f'/seller/products/{pid}',409,a,json={'status':'active'})
    finally:
        admin_engine.dispose()
