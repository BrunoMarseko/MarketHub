"""Admin creates rollback-only fixtures; runtime operations execute with SET LOCAL ROLE."""
import sys
from pathlib import Path
import uuid
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from app.db import make_engine
from app.checkout import checkout
from app.fulfillment import change_status
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
from test_checkout import setup
from test_coupon_checkout import coupon

@pytest.fixture
def admin_conn():
    engine = make_engine()
    try:
        with engine.connect() as conn, conn.begin():
            assert conn.execute(text('SELECT current_database()')).scalar_one() in ('markethub_hardening','markethub','markethub_recovery')
            yield conn
    finally:
        engine.dispose()

def deny(conn, statement):
    with pytest.raises(DBAPIError) as exc:
        with conn.begin_nested():
            conn.execute(text(statement))
    assert exc.value.orig.sqlstate == '42501'

def test_role_flags(admin_conn):
    rows = admin_conn.execute(text("SELECT rolname,rolcanlogin,rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls FROM pg_roles WHERE rolname IN ('markethub_app','markethub_report')")).all()
    assert len(rows)==2
    assert all(r[1] and not any(r[2:]) for r in rows)

def test_app_denials(admin_conn):
    c=admin_conn
    c.execute(text('SET LOCAL ROLE markethub_app'))
    for statement in ['CREATE TABLE public.mh_security_probe(id int)', 'SELECT password_hash FROM users LIMIT 1', 'SELECT token_hash FROM refresh_sessions LIMIT 1', 'UPDATE user_roles SET role_id=role_id WHERE false', 'UPDATE orders SET total_amount=total_amount WHERE false', 'DELETE FROM coupon_redemptions WHERE false', 'UPDATE alembic_version SET version_num=version_num WHERE false']:
        deny(c,statement)

def test_reporting_views_and_denials(admin_conn):
    c=admin_conn
    c.execute(text('SET LOCAL ROLE markethub_report'))
    for view in ('v_product_catalogue','v_inventory_reconciliation','v_low_stock','v_product_ratings','v_seller_revenue','v_marketplace_revenue','v_daily_sales'):
        c.execute(text('SELECT * FROM '+view+' LIMIT 1')).all()
    for statement in ['SELECT * FROM users LIMIT 1','SELECT * FROM orders LIMIT 1','DELETE FROM products WHERE false','CREATE TABLE public.mh_security_probe(id int)',"SELECT adjust_inventory(1,1,'restock')"]:
        deny(c,statement)

def test_runtime_coupon_and_refund(setup):
    c,e,u,a,cart,vs=setup
    assert c.execute(text('SELECT current_database()')).scalar_one() in ('markethub_hardening','markethub','markethub_recovery')
    sid,code,cid=coupon(setup)
    c.execute(text('SET LOCAL ROLE markethub_app'))
    key=uuid.uuid4()
    oid=checkout(e,u,a,'TWD',key,coupons={sid:code})
    assert checkout(e,u,a,'TWD',key,coupons={sid:code})==oid
    assert c.execute(text('SELECT total_amount FROM orders WHERE order_id=:o'),{'o':oid}).scalar_one()==190
    so=c.execute(text('SELECT seller_order_id FROM seller_orders WHERE order_id=:o AND store_id=:s'),{'o':oid,'s':sid}).scalar_one()
    assert change_status(e,so,u,'cancelled')=='cancelled'
    assert c.execute(text('SELECT amount FROM refunds WHERE seller_order_id=:s'),{'s':so}).scalar_one()==90
    c.execute(text('RESET ROLE'))

