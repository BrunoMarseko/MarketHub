import uuid
import pytest
from sqlalchemy import text, inspect
from sqlalchemy.exc import IntegrityError
from app.db import make_engine
from app.checkout import checkout
from app.fulfillment import change_status
from test_checkout import setup

def q(conn,sql,**params): return conn.execute(text(sql),params)
def test_additional_tables():
    e=make_engine()
    try:
        assert {'wishlists','reviews','coupons','coupon_redemptions','notifications'} <= set(inspect(e).get_table_names())
        assert {'v_product_ratings','v_seller_revenue','v_marketplace_revenue','v_daily_sales'} <= set(inspect(e).get_view_names())
    finally: e.dispose()
def test_wishlist_unique(setup):
    c,e,u,a,cart,vs=setup
    p=q(c,'SELECT product_id FROM product_variants WHERE variant_id=:v',v=vs[0]).scalar_one()
    q(c,'INSERT INTO wishlists(user_id,product_id) VALUES (:u,:p)',u=u,p=p)
    with pytest.raises(IntegrityError):
        with c.begin_nested(): q(c,'INSERT INTO wishlists(user_id,product_id) VALUES (:u,:p)',u=u,p=p)
def purchase(setup):
    c,e,u,a,cart,vs=setup
    oid=checkout(e,u,a,'TWD',uuid.uuid4())
    sid,item=q(c,'SELECT seller_order_id,order_item_id FROM seller_orders JOIN order_items USING(seller_order_id) WHERE order_id=:o ORDER BY seller_order_id LIMIT 1',o=oid).one()
    return c,e,u,oid,sid,item

def test_review_requires_delivery(setup):
    c,e,u,o,s,i=purchase(setup)
    with pytest.raises(IntegrityError):
        with c.begin_nested(): q(c,'INSERT INTO reviews(order_item_id,rating) VALUES (:i,5)',i=i)
    q(c,"INSERT INTO user_roles(user_id,role_id) SELECT :u,role_id FROM roles WHERE role_name='admin'",u=u)
    for state in ('processing','packed'): change_status(e,s,u,state)
    change_status(e,s,u,'shipped',carrier='Test',tracking_number=uuid.uuid4().hex)
    change_status(e,s,u,'delivered')
    q(c,'INSERT INTO reviews(order_item_id,rating) VALUES (:i,5)',i=i)
    assert q(c,'SELECT average_rating FROM v_product_ratings JOIN product_variants USING(product_id) JOIN order_items USING(variant_id) WHERE order_item_id=:i',i=i).scalar_one()==5
    with pytest.raises(IntegrityError):
        with c.begin_nested(): q(c,'INSERT INTO reviews(order_item_id,rating) VALUES (:i,4)',i=i)
def test_coupon_constraints(setup):
    c,e,u,a,cart,vs=setup
    store=q(c,'SELECT store_id FROM products JOIN product_variants USING(product_id) WHERE variant_id=:v',v=vs[0]).scalar_one()
    sql="INSERT INTO coupons(store_id,code,discount_type,discount_value,starts_at,ends_at) VALUES (:s,'TEST','percentage',:d,now()-interval '1 day',now()+interval '1 day')"
    with pytest.raises(IntegrityError):
        with c.begin_nested(): q(c,sql,s=store,d=101)
    q(c,sql,s=store,d=10)
    with pytest.raises(IntegrityError):
        with c.begin_nested(): q(c,sql,s=store,d=20)
def test_coupon_wrong_store(setup):
    c,e,u,o,s,i=purchase(setup)
    other=q(c,'SELECT store_id FROM seller_orders WHERE order_id=:o AND seller_order_id<>:s',o=o,s=s).scalar_one()
    coupon=q(c,"INSERT INTO coupons(store_id,code,discount_type,discount_value,starts_at,ends_at) VALUES (:s,'TEST','fixed',10,now()-interval '1 day',now()+interval '1 day') RETURNING coupon_id",s=other).scalar_one()
    with pytest.raises(IntegrityError):
        with c.begin_nested(): q(c,'INSERT INTO coupon_redemptions(coupon_id,seller_order_id,discount_amount) VALUES (:c,:s,10)',c=coupon,s=s)
def test_notifications(setup):
    c,e,u,a,cart,vs=setup
    n=q(c,"INSERT INTO notifications(user_id,notification_type,message_key) VALUES (:u,'order','order.paid') RETURNING notification_id",u=u).scalar_one()
    assert q(c,'SELECT read_at FROM notifications WHERE notification_id=:n',n=n).scalar_one() is None
    q(c,'UPDATE notifications SET read_at=now() WHERE notification_id=:n',n=n)
    assert q(c,'SELECT read_at FROM notifications WHERE notification_id=:n',n=n).scalar_one() is not None
def test_revenue_after_refund(setup):
    c,e,u,o,s,i=purchase(setup)
    store=q(c,'SELECT store_id FROM seller_orders WHERE seller_order_id=:s',s=s).scalar_one()
    assert q(c,"SELECT net_amount FROM v_seller_revenue WHERE store_id=:s AND currency_code='TWD'",s=store).scalar_one()==100
    change_status(e,s,u,'cancelled')
    row=q(c,"SELECT gross_amount,refunded_amount,net_amount,net_commission FROM v_seller_revenue WHERE store_id=:s AND currency_code='TWD'",s=store).one()
    assert tuple(row)==(100,100,0,0)
