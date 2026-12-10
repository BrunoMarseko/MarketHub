import uuid
import pytest
from sqlalchemy import text, inspect
from sqlalchemy.exc import IntegrityError
from app.db import make_engine

@pytest.fixture(scope='module')
def engine():
    e=make_engine(); yield e; e.dispose()

@pytest.fixture
def conn(engine):
    with engine.connect() as c:
        tx=c.begin()
        try: yield c
        finally: tx.rollback()

def fixture_product(c):
    tag=uuid.uuid4().hex
    u=c.execute(text("INSERT INTO users(email,password_hash,full_name,preferred_currency) VALUES (:email,'test-only','Test','TWD') RETURNING user_id"),{'email':tag+'@example.invalid'}).scalar_one()
    s=c.execute(text("INSERT INTO stores(owner_id,store_name,slug,currency_code,approval_status) VALUES (:u,'Test',:tag,'TWD','approved') RETURNING store_id"),{'u':u,'tag':tag}).scalar_one()
    p=c.execute(text("INSERT INTO products(store_id,category_id,name,description,status) SELECT :s,category_id,'Test','Synthetic','active' FROM categories WHERE slug='gaming' RETURNING product_id"),{'s':s}).scalar_one()
    v=c.execute(text("INSERT INTO product_variants(product_id,sku,variant_name,price) VALUES (:p,:tag,'Default',100) RETURNING variant_id"),{'p':p,'tag':tag}).scalar_one()
    return p,v,tag

def test_catalogue_tables(engine):
    assert {'categories','products','product_variants','product_images','inventory','inventory_movements'} <= set(inspect(engine).get_table_names())

def test_category_seed(conn):
    assert conn.execute(text("SELECT p.slug FROM categories c JOIN categories p ON p.category_id=c.parent_id WHERE c.slug='gaming'")).scalar_one()=='electronics'

def test_category_cycle(conn):
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(text("UPDATE categories SET parent_id=(SELECT category_id FROM categories WHERE slug='gaming') WHERE slug='electronics'"))

def test_variant_and_initial_inventory(conn):
    p,v,tag=fixture_product(conn)
    assert conn.execute(text('SELECT quantity FROM inventory WHERE variant_id=:v'),{'v':v}).scalar_one()==0
    assert conn.execute(text('SELECT sku FROM v_product_catalogue WHERE variant_id=:v'),{'v':v}).scalar_one()==tag

def test_duplicate_sku(conn):
    p,v,tag=fixture_product(conn)
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(text("INSERT INTO product_variants(product_id,sku,variant_name,price) VALUES (:p,:tag,'Duplicate',100)"),{'p':p,'tag':tag})

def test_invalid_price(conn):
    p,v,tag=fixture_product(conn)
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(text("UPDATE product_variants SET price=-1 WHERE variant_id=:v"),{'v':v})

def test_stock_and_reconciliation(conn):
    p,v,tag=fixture_product(conn)
    for delta,kind,expected in [(10,'restock',10),(-3,'sale',7),(2,'cancellation',9)]:
        assert conn.execute(text('SELECT adjust_inventory(:v,:d,:k)'),{'v':v,'d':delta,'k':kind}).scalar_one()==expected
    assert conn.execute(text('SELECT reconciled FROM v_inventory_reconciliation WHERE variant_id=:v'),{'v':v}).scalar_one() is True

def test_oversell_rollback(conn):
    p,v,tag=fixture_product(conn)
    conn.execute(text("SELECT adjust_inventory(:v,2,'restock')"),{'v':v})
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(text("SELECT adjust_inventory(:v,-3,'sale')"),{'v':v})
    assert conn.execute(text('SELECT quantity FROM inventory WHERE variant_id=:v'),{'v':v}).scalar_one()==2
    assert conn.execute(text('SELECT count(*) FROM inventory_movements WHERE variant_id=:v'),{'v':v}).scalar_one()==1

def test_invalid_movement_rollback(conn):
    p,v,tag=fixture_product(conn)
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(text("SELECT adjust_inventory(:v,3,'sale')"),{'v':v})
    assert conn.execute(text('SELECT quantity FROM inventory WHERE variant_id=:v'),{'v':v}).scalar_one()==0

def test_image_position(conn):
    p,v,tag=fixture_product(conn)
    sql=text("INSERT INTO product_images(product_id,image_url,display_order) VALUES (:p,'https://example.invalid/image',0)")
    conn.execute(sql,{'p':p})
    with pytest.raises(IntegrityError):
        with conn.begin_nested(): conn.execute(sql,{'p':p})
