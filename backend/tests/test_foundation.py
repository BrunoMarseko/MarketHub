import pytest
from sqlalchemy import text, inspect
from sqlalchemy.exc import IntegrityError
from app.db import make_engine

@pytest.fixture(scope='module')
def engine():
    e = make_engine()
    yield e
    e.dispose()

@pytest.fixture
def conn(engine):
    with engine.connect() as c:
        tx = c.begin()
        try:
            yield c
        finally:
            tx.rollback()

def test_tables(engine):
    assert {'currencies','users','roles','user_roles','stores','addresses','exchange_rates'} <= set(inspect(engine).get_table_names())

def test_seed(conn):
    assert {'TWD','USD','ZAR'} <= set(conn.execute(text('SELECT currency_code FROM currencies')).scalars())
    assert {'customer','seller','admin','logistics'} <= set(conn.execute(text('SELECT role_name FROM roles')).scalars())

def test_invalid_rate(conn):
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(text("INSERT INTO exchange_rates(source_currency,target_currency,rate,effective_at,rate_source) VALUES ('USD','TWD',-1,now(),'test')"))

def test_user_and_default_address(conn):
    uid = conn.execute(text("INSERT INTO users(email,password_hash,full_name,preferred_currency) VALUES ('foundation-test@example.invalid','test-only-not-a-password-hash','Test','TWD') RETURNING user_id")).scalar_one()
    sql = text("INSERT INTO addresses(user_id,recipient_name,phone_number,country_code,region,city,address_line,is_default) VALUES (:uid,'Test','000','TW','Hualien','Hualien','Synthetic address',true)")
    conn.execute(sql, {'uid':uid})
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(sql, {'uid':uid})
    with pytest.raises(IntegrityError):
        with conn.begin_nested():
            conn.execute(text("INSERT INTO users(email,password_hash,full_name,preferred_currency) VALUES ('foundation-test@example.invalid','test','Test','TWD')"))
