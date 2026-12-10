import uuid
import pytest
from sqlalchemy import text
from app.checkout import checkout, CheckoutError
from app.fulfillment import change_status
from test_checkout import setup

def q(connection, statement, /, **params): return connection.execute(text(statement), params)

def coupon(setup, index=0, kind='percentage', value=10, minimum=0, cap=None, limit=None, per_user=1, active=True, expired=False):
    c,e,u,a,cart,vs=setup
    sid=q(c,'SELECT store_id FROM products JOIN product_variants USING(product_id) WHERE variant_id=:v',v=vs[index]).scalar_one()
    code=uuid.uuid4().hex.upper()
    cid=q(c,"""INSERT INTO coupons(store_id,code,discount_type,discount_value,minimum_amount,maximum_discount,usage_limit,per_user_limit,is_active,starts_at,ends_at) VALUES (:s,:code,:kind,:v,:m,:cap,:lim,:pu,:active,now()-interval '2 days',CASE WHEN :expired THEN now()-interval '1 day' ELSE now()+interval '1 day' END) RETURNING coupon_id""",s=sid,code=code,kind=kind,v=value,m=minimum,cap=cap,lim=limit,pu=per_user,active=active,expired=expired).scalar_one()
    return sid,code,cid

def buy(setup, selection, key=None, success=True):
    c,e,u,a,cart,vs=setup
    return checkout(e,u,a,'TWD',key or uuid.uuid4(),success,coupons=selection)

@pytest.mark.parametrize('kind,value,cap,expected',[('percentage',10,None,10),('fixed',25,None,25),('percentage',50,15,15),('fixed',150,None,100)])
def test_discount(setup,kind,value,cap,expected):
    c,e,u,a,cart,vs=setup; sid,code,cid=coupon(setup,kind=kind,value=value,cap=cap)
    oid=buy(setup,{sid:code})
    assert tuple(q(c,'SELECT subtotal,discount_amount,total_amount FROM orders WHERE order_id=:o',o=oid).one())==(200,expected,200-expected)
    assert q(c,'SELECT amount FROM payments WHERE order_id=:o',o=oid).scalar_one()==200-expected
    assert q(c,'SELECT discount_amount FROM coupon_redemptions WHERE coupon_id=:id',id=cid).scalar_one()==expected

@pytest.mark.parametrize('kwargs',[{'minimum':101},{'active':False},{'expired':True}])
def test_ineligible(setup,kwargs):
    c,e,u,a,cart,vs=setup; sid,code,cid=coupon(setup,**kwargs)
    with pytest.raises(CheckoutError): buy(setup,{sid:code})
    assert q(c,'SELECT count(*) FROM orders WHERE customer_id=:u',u=u).scalar_one()==0
    assert q(c,'SELECT count(*) FROM cart_items WHERE cart_id=:c',c=cart).scalar_one()==2

def test_wrong_store(setup):
    s1,code,_=coupon(setup); s2,_,_=coupon(setup,index=1)
    with pytest.raises(CheckoutError): buy(setup,{s2:code})

def test_idempotency(setup):
    c,e,u,a,cart,vs=setup; sid,code,cid=coupon(setup); key=uuid.uuid4()
    oid=buy(setup,{sid:code},key)
    assert buy(setup,{sid:code.lower()},key)==oid
    with pytest.raises(CheckoutError): buy(setup,{},key)
    assert q(c,'SELECT count(*) FROM coupon_redemptions WHERE coupon_id=:id',id=cid).scalar_one()==1

def test_failed_payment(setup):
    c,e,u,a,cart,vs=setup; sid,code,cid=coupon(setup)
    assert buy(setup,{sid:code},success=False) is None
    assert q(c,'SELECT count(*) FROM coupon_redemptions WHERE coupon_id=:id',id=cid).scalar_one()==0
    assert q(c,'SELECT count(*) FROM orders WHERE customer_id=:u',u=u).scalar_one()==0
    assert q(c,'SELECT count(*) FROM cart_items WHERE cart_id=:c',c=cart).scalar_one()==2

@pytest.mark.parametrize('limit,per_user',[(1,2),(None,1)])
def test_usage_limits(setup,limit,per_user):
    c,e,u,a,cart,vs=setup; sid,code,cid=coupon(setup,limit=limit,per_user=per_user)
    buy(setup,{sid:code})
    q(c,'INSERT INTO cart_items(cart_id,variant_id,quantity) VALUES (:c,:v,1)',c=cart,v=vs[0])
    with pytest.raises(CheckoutError,match='usage limit'): buy(setup,{sid:code})
    assert q(c,'SELECT count(*) FROM coupon_redemptions WHERE coupon_id=:id',id=cid).scalar_one()==1

def test_multivendor_and_refund(setup):
    c,e,u,a,cart,vs=setup; s1,code1,cid1=coupon(setup); s2,code2,cid2=coupon(setup,index=1,kind='fixed',value=25)
    oid=buy(setup,{s1:code1,s2:code2})
    assert q(c,'SELECT total_amount FROM orders WHERE order_id=:o',o=oid).scalar_one()==165
    so=q(c,'SELECT seller_order_id FROM seller_orders WHERE order_id=:o AND store_id=:s',o=oid,s=s1).scalar_one()
    change_status(e,so,u,'cancelled')
    assert q(c,'SELECT amount FROM refunds WHERE seller_order_id=:s',s=so).scalar_one()==90
    assert q(c,'SELECT count(*) FROM coupon_redemptions WHERE coupon_id=:id',id=cid1).scalar_one()==1

def test_coupon_store_not_in_cart(setup):
    with pytest.raises(CheckoutError,match='not in cart'): buy(setup,{9223372036854775807:'TEST'})

