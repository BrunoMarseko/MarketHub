from sqlalchemy import (MetaData, Table, Column, BigInteger, SmallInteger, String, Text, Boolean, Numeric, DateTime, Identity, ForeignKey, CheckConstraint, UniqueConstraint, Index, text, func)

metadata = MetaData(naming_convention={"ix":"ix_%(table_name)s_%(column_0_name)s", "uq":"uq_%(table_name)s_%(column_0_name)s", "ck":"ck_%(table_name)s_%(constraint_name)s", "fk":"fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s", "pk":"pk_%(table_name)s"})

def ident(name, typ=BigInteger):
    return Column(name, typ, Identity(), primary_key=True)

def col(name, typ, *args, **kw):
    kw.setdefault('nullable', False)
    return Column(name, typ, *args, **kw)

def fk(name, target, typ=BigInteger, **kw):
    return col(name, typ, ForeignKey(target, ondelete='RESTRICT'), **kw)

def ts(name):
    return col(name, DateTime(timezone=True), server_default=func.now())

def ck(name, expr):
    return CheckConstraint(expr, name=name)

currencies = Table('currencies', metadata,
    Column('currency_code', String(3), primary_key=True), col('currency_name', String(100)), col('symbol', String(10)),
    col('decimal_places', SmallInteger), col('is_active', Boolean, server_default=text('true')),
    ck('code', "currency_code ~ '^[A-Z]{3}$'"), ck('decimal_places', 'decimal_places BETWEEN 0 AND 4'))
users = Table('users', metadata,
    ident('user_id'), col('email', String(254), unique=True), col('password_hash', Text), col('full_name', String(150)),
    col('phone_number', String(30), nullable=True), col('preferred_language', String(10), server_default='en'),
    fk('preferred_currency','currencies.currency_code',String(3)), col('status', String(20), server_default='active'), ts('created_at'), ts('updated_at'),
    ck('email_normalized', "email = lower(btrim(email)) AND email <> ''"), ck('language', "preferred_language IN ('en','zh-TW')"), ck('status', "status IN ('active','suspended','disabled')"))
roles = Table('roles', metadata, ident('role_id', SmallInteger), col('role_name', String(30), unique=True), col('description', Text, nullable=True))
user_roles = Table('user_roles', metadata, fk('user_id','users.user_id',primary_key=True), fk('role_id','roles.role_id',SmallInteger,primary_key=True), ts('assigned_at'))
stores = Table('stores', metadata,
    ident('store_id'), fk('owner_id','users.user_id'), col('store_name', String(150)), col('slug', String(180), unique=True),
    col('description', Text, nullable=True), col('logo_url', Text, nullable=True), fk('currency_code','currencies.currency_code',String(3)),
    col('commission_rate', Numeric(5,4), server_default=text('0.05')), col('approval_status', String(20), server_default='pending'), ts('created_at'), ts('updated_at'),
    ck('commission', 'commission_rate BETWEEN 0 AND 1'), ck('approval', "approval_status IN ('pending','approved','rejected','suspended')"))
addresses = Table('addresses', metadata,
    ident('address_id'), fk('user_id','users.user_id'), col('recipient_name', String(150)), col('phone_number', String(30)),
    col('country_code', String(2)), col('region', String(100)), col('city', String(100)), col('district', String(100), nullable=True),
    col('address_line', Text), col('postal_code', String(20), nullable=True), col('is_default', Boolean, server_default=text('false')),
    ck('country_code', "country_code ~ '^[A-Z]{2}$'"))
Index('uq_addresses_default_user', addresses.c.user_id, unique=True, postgresql_where=addresses.c.is_default)
exchange_rates = Table('exchange_rates', metadata,
    ident('exchange_rate_id'), fk('source_currency','currencies.currency_code',String(3)), fk('target_currency','currencies.currency_code',String(3)),
    col('rate', Numeric(24,12)), col('effective_at', DateTime(timezone=True)), col('rate_source', String(100)), ts('created_at'),
    UniqueConstraint('source_currency','target_currency','effective_at',name='uq_exchange_rates_pair_time'),
    ck('positive_rate', "rate > 0 AND rate <> 'NaN'::numeric"), ck('distinct_currencies', 'source_currency <> target_currency'))
Index('ix_stores_owner_id', stores.c.owner_id)
Index('ix_addresses_user_id', addresses.c.user_id)
Index('ix_user_roles_role_id', user_roles.c.role_id)

from alembic import op
revision = '0001_foundation'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)
    op.execute("INSERT INTO currencies (currency_code,currency_name,symbol,decimal_places) VALUES ('TWD','New Taiwan dollar','NT$',2),('USD','US dollar','$',2),('ZAR','South African rand','R',2)")
    op.execute("INSERT INTO roles (role_name) VALUES ('customer'),('seller'),('admin'),('logistics')")
    op.execute("CREATE FUNCTION mh_touch_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN NEW.updated_at = now(); RETURN NEW; END; $$")
    for table in ('users','stores'):
        op.execute(f'CREATE TRIGGER touch_updated_at BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION mh_touch_updated_at()')

def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
    op.execute('DROP FUNCTION mh_touch_updated_at()')
