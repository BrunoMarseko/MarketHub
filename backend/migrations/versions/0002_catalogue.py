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
from sqlalchemy import Integer
from sqlalchemy.dialects.postgresql import JSONB

categories = Table('categories', metadata,
    ident('category_id'), fk('parent_id','categories.category_id',nullable=True),
    col('name_en',String(100)), col('name_zh_tw',String(100)), col('slug',String(150),unique=True),
    col('is_active',Boolean,server_default=text('true')), ck('not_self','parent_id <> category_id'))
products = Table('products', metadata,
    ident('product_id'), fk('store_id','stores.store_id'), fk('category_id','categories.category_id'),
    col('name',String(200)), col('description',Text), col('name_zh_tw',String(200),nullable=True),
    col('description_zh_tw',Text,nullable=True), col('brand',String(100),nullable=True),
    col('status',String(20),server_default='draft'), ts('created_at'), ts('updated_at'),
    ck('status',"status IN ('draft','active','archived','suspended')"))
product_variants = Table('product_variants', metadata,
    ident('variant_id'), fk('product_id','products.product_id'), col('sku',String(100),unique=True),
    col('variant_name',String(150)), col('attributes',JSONB,server_default=text("'{}'::jsonb")),
    col('price',Numeric(20,4)), col('is_active',Boolean,server_default=text('true')), ts('created_at'), ts('updated_at'),
    ck('price',"price > 0 AND price <> 'NaN'::numeric"), ck('attributes',"jsonb_typeof(attributes) = 'object'"))
product_images = Table('product_images', metadata,
    ident('image_id'), fk('product_id','products.product_id'), col('image_url',Text),
    col('alt_text',String(200),nullable=True), col('display_order',Integer),
    ck('display_order','display_order >= 0'), UniqueConstraint('product_id','display_order',name='uq_product_images_position'))
inventory = Table('inventory', metadata,
    fk('variant_id','product_variants.variant_id',primary_key=True), col('quantity',Integer,server_default=text('0')),
    col('low_stock_threshold',Integer,server_default=text('5')), ts('updated_at'),
    ck('quantity','quantity >= 0'), ck('threshold','low_stock_threshold >= 0'))
inventory_movements = Table('inventory_movements', metadata,
    ident('movement_id'), fk('variant_id','product_variants.variant_id'),
    fk('changed_by','users.user_id',nullable=True), col('movement_type',String(30)),
    col('quantity_change',Integer), col('quantity_before',Integer), col('quantity_after',Integer),
    col('reason',Text,nullable=True), ts('created_at'),
    ck('type',"movement_type IN ('restock','sale','cancellation','adjustment')"),
    ck('balance','quantity_before >= 0 AND quantity_after >= 0 AND quantity_change <> 0 AND quantity_after::bigint = quantity_before::bigint + quantity_change'),
    ck('direction',"(movement_type IN ('restock','cancellation') AND quantity_change > 0) OR (movement_type = 'sale' AND quantity_change < 0) OR movement_type = 'adjustment'"))
Index('ix_categories_parent_id',categories.c.parent_id)
Index('ix_products_category_status',products.c.category_id,products.c.status)
Index('ix_products_store_status',products.c.store_id,products.c.status)
Index('ix_product_variants_product_price',product_variants.c.product_id,product_variants.c.price)
Index('ix_inventory_movements_variant_time',inventory_movements.c.variant_id,inventory_movements.c.created_at)

from alembic import op
revision = '0002_catalogue'
down_revision = '0001_foundation'
branch_labels = None
depends_on = None
new_tables = [categories,products,product_variants,product_images,inventory,inventory_movements]

STATEMENTS = [
"""CREATE FUNCTION mh_category_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  -- Serialize hierarchy mutations under READ COMMITTED. Stronger isolation may require retry.
  PERFORM pg_advisory_xact_lock(81234002);
  IF NEW.parent_id IS NOT NULL AND EXISTS (
    WITH RECURSIVE ancestors AS (
      SELECT category_id,parent_id FROM categories WHERE category_id=NEW.parent_id
      UNION SELECT c.category_id,c.parent_id FROM categories c JOIN ancestors a ON c.category_id=a.parent_id
    ) SELECT 1 FROM ancestors WHERE category_id=NEW.category_id
  ) THEN RAISE EXCEPTION 'Category cycle' USING ERRCODE='23514'; END IF;
  RETURN NEW;
END; $$""",
"CREATE TRIGGER category_guard BEFORE INSERT OR UPDATE OF parent_id ON categories FOR EACH ROW EXECUTE FUNCTION mh_category_guard()",
"""CREATE FUNCTION mh_init_inventory() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN INSERT INTO inventory(variant_id) VALUES (NEW.variant_id); RETURN NEW; END; $$""",
"CREATE TRIGGER init_inventory AFTER INSERT ON product_variants FOR EACH ROW EXECUTE FUNCTION mh_init_inventory()",
"""CREATE FUNCTION adjust_inventory(p_variant bigint,p_delta integer,p_type text,p_actor bigint DEFAULT NULL,p_reason text DEFAULT NULL) RETURNS integer LANGUAGE plpgsql AS $$
DECLARE old_qty integer; new_qty bigint;
BEGIN
  SELECT quantity INTO old_qty FROM inventory WHERE variant_id=p_variant FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Unknown inventory variant' USING ERRCODE='23503'; END IF;
  IF p_delta IS NULL OR p_delta=0 THEN RAISE EXCEPTION 'Invalid stock delta' USING ERRCODE='23514'; END IF;
  new_qty := old_qty::bigint + p_delta;
  IF new_qty < 0 OR new_qty > 2147483647 THEN RAISE EXCEPTION 'Stock outside permitted range' USING ERRCODE='23514'; END IF;
  UPDATE inventory SET quantity=new_qty WHERE variant_id=p_variant;
  INSERT INTO inventory_movements(variant_id,changed_by,movement_type,quantity_change,quantity_before,quantity_after,reason)
    VALUES(p_variant,p_actor,p_type,p_delta,old_qty,new_qty,p_reason);
  RETURN new_qty::integer;
END; $$""",
"""CREATE VIEW v_product_catalogue AS SELECT p.product_id,p.name,p.name_zh_tw,p.category_id,p.store_id,s.store_name,s.currency_code,v.variant_id,v.sku,v.price,i.quantity
FROM products p JOIN stores s USING(store_id) JOIN categories c USING(category_id)
JOIN product_variants v USING(product_id) JOIN inventory i USING(variant_id)
WHERE p.status='active' AND s.approval_status='approved' AND c.is_active AND v.is_active""",
"""CREATE VIEW v_inventory_reconciliation AS SELECT i.variant_id,i.quantity,COALESCE(m.net_change,0) AS recorded_quantity,i.quantity=COALESCE(m.net_change,0) AS reconciled
FROM inventory i LEFT JOIN (SELECT variant_id,SUM(quantity_change) AS net_change FROM inventory_movements GROUP BY variant_id) m USING(variant_id)""",
"""CREATE VIEW v_low_stock AS SELECT i.variant_id,v.sku,i.quantity,i.low_stock_threshold FROM inventory i JOIN product_variants v USING(variant_id) WHERE i.quantity <= i.low_stock_threshold""",
]

def upgrade():
    metadata.create_all(op.get_bind(),tables=new_tables,checkfirst=False)
    for table in ('products','product_variants','inventory'):
        op.execute(f'CREATE TRIGGER touch_updated_at BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION mh_touch_updated_at()')
    for sql in STATEMENTS: op.execute(sql)
    op.execute("INSERT INTO categories(name_en,name_zh_tw,slug) VALUES ('Electronics','電子產品','electronics'),('Fashion','時尚','fashion'),('Home','居家','home'),('Sports','運動','sports'),('Books','書籍','books')")
    op.execute("INSERT INTO categories(parent_id,name_en,name_zh_tw,slug) SELECT category_id,'Gaming','電競','gaming' FROM categories WHERE slug='electronics'")

def downgrade():
    for view in ('v_low_stock','v_inventory_reconciliation','v_product_catalogue'): op.execute(f'DROP VIEW {view}')
    op.execute('DROP FUNCTION adjust_inventory(bigint,integer,text,bigint,text)')
    metadata.drop_all(op.get_bind(),tables=new_tables,checkfirst=False)
    op.execute('DROP FUNCTION mh_init_inventory()')
    op.execute('DROP FUNCTION mh_category_guard()')
