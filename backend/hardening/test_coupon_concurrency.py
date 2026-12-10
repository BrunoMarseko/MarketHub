"""Committed concurrency experiment; run only on markethub_hardening."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from app.checkout import checkout, CheckoutError
from test_concurrency import engine, q, setup_purchase


def test_last_coupon_redemption(engine):
    v,requests=setup_purchase(engine,2)
    with engine.begin() as c:
        q(c,"SELECT adjust_inventory(:v,1,'restock')",v=v)
        sid=q(c,'SELECT store_id FROM products JOIN product_variants USING(product_id) WHERE variant_id=:v',v=v).scalar_one()
        cid=q(c,"INSERT INTO coupons(store_id,code,discount_type,discount_value,usage_limit,starts_at,ends_at) VALUES (:s,'LAST','fixed',10,1,now()-interval '1 day',now()+interval '1 day') RETURNING coupon_id",s=sid).scalar_one()
    barrier=Barrier(2,timeout=10)
    def worker(req):
        u,a,key=req
        barrier.wait()
        try: return ('success',checkout(engine,u,a,'TWD',key,coupons={sid:'LAST'}))
        except CheckoutError as err: return ('rejected',str(err))
    with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(worker,requests))
    assert sorted(x[0] for x in results)==['rejected','success']
    assert 'usage limit' in next(x[1] for x in results if x[0]=='rejected')
    oid=next(x[1] for x in results if x[0]=='success')
    with engine.connect() as c:
        assert q(c,'SELECT count(*) FROM coupon_redemptions WHERE coupon_id=:id',id=cid).scalar_one()==1
        assert q(c,'SELECT quantity FROM inventory WHERE variant_id=:v',v=v).scalar_one()==1
        assert q(c,'SELECT amount FROM payments WHERE order_id=:o',o=oid).scalar_one()==90
        assert q(c,'SELECT count(*) FROM orders WHERE customer_id IN (:a,:b)',a=requests[0][0],b=requests[1][0]).scalar_one()==1
