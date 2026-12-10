import uuid
import pytest
from sqlalchemy import text,inspect
from sqlalchemy.exc import IntegrityError
from app.db import make_engine
from app.checkout import checkout
from app.fulfillment import change_status,FulfillmentError
from test_checkout import setup

def q(c,sql,**params): return c.execute(text(sql),params)
def purchased(setup):
    c,e,u,a,cart,vs=setup
    oid=checkout(e,u,a,'TWD',uuid.uuid4())
    sid=q(c,'SELECT seller_order_id FROM seller_orders WHERE order_id=:o ORDER BY seller_order_id LIMIT 1',o=oid).scalar_one()
    return c,e,u,oid,sid

def test_fulfillment_tables():
    e=make_engine()
    try: assert {'order_status_history','shipments','refresh_sessions','audit_logs'} <= set(inspect(e).get_table_names())
    finally: e.dispose()

def test_cancel_and_restore(setup):
    c,e,u,oid,sid=purchased(setup)
    v=q(c,'SELECT variant_id FROM order_items WHERE seller_order_id=:s',s=sid).scalar_one()
    assert change_status(e,sid,u,'cancelled')=='cancelled'
    assert change_status(e,sid,u,'cancelled')=='cancelled'
    assert q(c,'SELECT quantity FROM inventory WHERE variant_id=:v',v=v).scalar_one()==2
    assert q(c,'SELECT count(*) FROM refunds WHERE seller_order_id=:s AND amount=100',s=sid).scalar_one()==1
    assert q(c,'SELECT count(*) FROM order_status_history WHERE seller_order_id=:s AND new_status=\'cancelled\' AND changed_by=:u',s=sid,u=u).scalar_one()==1
    assert q(c,'SELECT count(*) FROM audit_logs WHERE actor_id=:u AND entity_id=:s',u=u,s=str(sid)).scalar_one()==1
    assert q(c,'SELECT count(*) FROM seller_orders WHERE order_id=:o AND status=\'paid\'',o=oid).scalar_one()==1

def test_unauthorized_transition(setup):
    c,e,u,oid,sid=purchased(setup)
    with pytest.raises(FulfillmentError): change_status(e,sid,u,'processing')
    assert q(c,'SELECT status FROM seller_orders WHERE seller_order_id=:s',s=sid).scalar_one()=='paid'

def test_lifecycle(setup):
    c,e,u,oid,sid=purchased(setup)
    q(c,"INSERT INTO user_roles(user_id,role_id) SELECT :u,role_id FROM roles WHERE role_name='admin'",u=u)
    for state in ('processing','packed'): assert change_status(e,sid,u,state)==state
    with pytest.raises(FulfillmentError): change_status(e,sid,u,'cancelled')
    assert change_status(e,sid,u,'shipped',carrier='Test',tracking_number=uuid.uuid4().hex)=='shipped'
    assert change_status(e,sid,u,'delivered')=='delivered'
    assert change_status(e,sid,u,'completed')=='completed'
    assert q(c,'SELECT count(*) FROM order_status_history WHERE seller_order_id=:s',s=sid).scalar_one()==6
    assert q(c,'SELECT status FROM shipments WHERE seller_order_id=:s',s=sid).scalar_one()=='delivered'

def test_direct_invalid_transition(setup):
    c,e,u,oid,sid=purchased(setup)
    with pytest.raises(IntegrityError):
        with c.begin_nested(): q(c,"UPDATE seller_orders SET status='completed' WHERE seller_order_id=:s",s=sid)

def test_refund_cap(setup):
    c,e,u,oid,sid=purchased(setup)
    with pytest.raises(IntegrityError):
        with c.begin_nested(): q(c,"INSERT INTO refunds(payment_id,seller_order_id,order_id,refund_reference,amount,reason) SELECT payment_id,:s,order_id,:r,999,'Test' FROM payments WHERE order_id=:o",s=sid,r=uuid.uuid4().hex,o=oid)

def test_session_hash_constraint(setup):
    c,e,u,a,cart,vs=setup
    with pytest.raises(IntegrityError):
        with c.begin_nested(): q(c,"INSERT INTO refresh_sessions(session_id,user_id,token_hash,expires_at) VALUES (:s,:u,'raw-token',now()+interval '1 day')",s=uuid.uuid4(),u=u)
    q(c,"INSERT INTO refresh_sessions(session_id,user_id,token_hash,expires_at) VALUES (:s,:u,:h,now()+interval '1 day')",s=uuid.uuid4(),u=u,h='a'*64)
