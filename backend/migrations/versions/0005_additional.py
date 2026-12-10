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
from sqlalchemy import ForeignKeyConstraint
from sqlalchemy.dialects.postgresql import UUID

def money(name):
    return col(name,Numeric(20,4),server_default=text('0'))
def amounts():
    return [money(n) for n in ('subtotal','discount_amount','shipping_fee','total_amount')]
def total_checks():
    return [ck('amounts',"subtotal >= 0 AND discount_amount BETWEEN 0 AND subtotal AND shipping_fee >= 0 AND total_amount = subtotal-discount_amount+shipping_fee AND total_amount <> 'NaN'::numeric")]
carts=Table('carts',metadata,ident('cart_id'),fk('user_id','users.user_id',unique=True),ts('created_at'),ts('updated_at'))
cart_items=Table('cart_items',metadata,ident('cart_item_id'),col('cart_id',BigInteger,ForeignKey('carts.cart_id',ondelete='CASCADE')),fk('variant_id','product_variants.variant_id'),col('quantity',Integer),ts('added_at'),UniqueConstraint('cart_id','variant_id'),ck('quantity','quantity>0'))
checkout_requests=Table('checkout_requests',metadata,ident('checkout_request_id'),fk('user_id','users.user_id'),col('idempotency_key',UUID(as_uuid=True)),col('request_hash',String(64)),col('status',String(20),server_default='pending'),col('error_code',String(50),nullable=True),ts('created_at'),col('completed_at',DateTime(timezone=True),nullable=True),UniqueConstraint('user_id','idempotency_key'),UniqueConstraint('checkout_request_id','user_id'),ck('status',"status IN ('pending','succeeded','failed')"))
orders=Table('orders',metadata,ident('order_id'),col('order_number',String(40),unique=True),fk('customer_id','users.user_id'),col('checkout_request_id',BigInteger,unique=True),fk('currency_code','currencies.currency_code',String(3)),*amounts(),col('delivery_address',JSONB),ts('created_at'),ForeignKeyConstraint(['checkout_request_id','customer_id'],['checkout_requests.checkout_request_id','checkout_requests.user_id']),*total_checks(),ck('address',"jsonb_typeof(delivery_address)='object'"))
seller_orders=Table('seller_orders',metadata,ident('seller_order_id'),fk('order_id','orders.order_id'),fk('store_id','stores.store_id'),fk('source_currency','currencies.currency_code',String(3)),fk('exchange_rate_id','exchange_rates.exchange_rate_id',nullable=True),col('exchange_rate_snapshot',Numeric(24,12)),*amounts(),col('commission_rate',Numeric(5,4)),money('commission_amount'),col('status',String(20),server_default='paid'),ts('created_at'),ts('updated_at'),UniqueConstraint('order_id','store_id'),UniqueConstraint('seller_order_id','order_id'),*total_checks(),ck('rate',"exchange_rate_snapshot>0 AND exchange_rate_snapshot<>'NaN'::numeric"),ck('commission','commission_rate BETWEEN 0 AND 1 AND commission_amount BETWEEN 0 AND subtotal-discount_amount'),ck('status',"status IN ('paid','processing','packed','shipped','delivered','completed','cancelled')"))
order_items=Table('order_items',metadata,ident('order_item_id'),fk('seller_order_id','seller_orders.seller_order_id'),fk('variant_id','product_variants.variant_id'),col('product_name_snapshot',String(200)),col('sku_snapshot',String(100)),col('variant_snapshot',JSONB),col('quantity',Integer),col('source_unit_price',Numeric(20,4)),col('unit_price',Numeric(20,4)),col('line_total',Numeric(20,4)),UniqueConstraint('seller_order_id','variant_id'),UniqueConstraint('order_item_id','variant_id'),ck('amount',"quantity>0 AND source_unit_price>0 AND source_unit_price<>'NaN'::numeric AND unit_price>=0 AND unit_price<>'NaN'::numeric AND line_total=quantity*unit_price"))
payments=Table('payments',metadata,ident('payment_id'),fk('order_id','orders.order_id',unique=True),col('payment_reference',String(100),unique=True),money('amount'),col('payment_method',String(30),server_default='simulated'),col('status',String(20),server_default='succeeded'),ts('paid_at'),UniqueConstraint('payment_id','order_id'),ck('payment',"amount>=0 AND amount<>'NaN'::numeric AND payment_method='simulated' AND status='succeeded'"))
refunds=Table('refunds',metadata,ident('refund_id'),col('payment_id',BigInteger),col('seller_order_id',BigInteger,unique=True),col('order_id',BigInteger),col('refund_reference',String(100),unique=True),col('amount',Numeric(20,4)),col('reason',Text),col('status',String(20),server_default='succeeded'),ts('created_at'),ts('completed_at'),ForeignKeyConstraint(['payment_id','order_id'],['payments.payment_id','payments.order_id']),ForeignKeyConstraint(['seller_order_id','order_id'],['seller_orders.seller_order_id','seller_orders.order_id']),ck('refund',"amount>=0 AND amount<>'NaN'::numeric AND status='succeeded'"))
inventory_movements.append_column(col('order_item_id',BigInteger,nullable=True))
movement_fk=ForeignKeyConstraint(['order_item_id','variant_id'],['order_items.order_item_id','order_items.variant_id'],name='fk_movements_order_variant')
inventory_movements.append_constraint(movement_fk)
movement_idx=Index('uq_movements_order_type',inventory_movements.c.order_item_id,inventory_movements.c.movement_type,unique=True,postgresql_where=text("order_item_id IS NOT NULL AND movement_type IN ('sale','cancellation')"))
Index('ix_orders_customer_time',orders.c.customer_id,orders.c.created_at)
Index('ix_seller_orders_store_status',seller_orders.c.store_id,seller_orders.c.status)
Index('ix_order_items_variant',order_items.c.variant_id)
order_status_history=Table('order_status_history',metadata,ident('history_id'),fk('seller_order_id','seller_orders.seller_order_id'),col('previous_status',String(20),nullable=True),col('new_status',String(20)),fk('changed_by','users.user_id',nullable=True),col('notes',Text,nullable=True),ts('created_at'))
shipments=Table('shipments',metadata,ident('shipment_id'),fk('seller_order_id','seller_orders.seller_order_id',unique=True),col('carrier',String(100)),col('tracking_number',String(150)),col('status',String(20),server_default='shipped'),ts('shipped_at'),col('delivered_at',DateTime(timezone=True),nullable=True),UniqueConstraint('carrier','tracking_number'),ck('status',"(status='shipped' AND delivered_at IS NULL) OR (status='delivered' AND delivered_at IS NOT NULL AND delivered_at >= shipped_at)"))
refresh_sessions=Table('refresh_sessions',metadata,Column('session_id',UUID(as_uuid=True),primary_key=True),fk('user_id','users.user_id'),col('token_hash',String(64),unique=True),ts('created_at'),col('expires_at',DateTime(timezone=True)),col('revoked_at',DateTime(timezone=True),nullable=True),ck('expiry','expires_at > created_at'),ck('hash',"token_hash ~ '^[0-9a-f]{64}$'"),ck('revocation','revoked_at IS NULL OR revoked_at >= created_at'))
audit_logs=Table('audit_logs',metadata,ident('audit_id'),fk('actor_id','users.user_id',nullable=True),col('action',String(50)),col('entity_type',String(50)),col('entity_id',String(100)),col('old_values',JSONB,nullable=True),col('new_values',JSONB,nullable=True),ts('created_at'))
Index('ix_order_status_history_order_time',order_status_history.c.seller_order_id,order_status_history.c.created_at)
Index('ix_refresh_sessions_user',refresh_sessions.c.user_id)
Index('ix_audit_logs_entity',audit_logs.c.entity_type,audit_logs.c.entity_id)
wishlists=Table('wishlists',metadata,fk('user_id','users.user_id',primary_key=True),fk('product_id','products.product_id',primary_key=True),ts('created_at'))
reviews=Table('reviews',metadata,ident('review_id'),fk('order_item_id','order_items.order_item_id',unique=True),col('rating',SmallInteger),col('comment',Text,nullable=True),col('is_visible',Boolean,server_default=text('true')),ts('created_at'),ts('updated_at'),ck('rating','rating BETWEEN 1 AND 5'))
coupons=Table('coupons',metadata,ident('coupon_id'),fk('store_id','stores.store_id'),col('code',String(50)),col('discount_type',String(20)),col('discount_value',Numeric(20,4)),money('minimum_amount'),col('maximum_discount',Numeric(20,4),nullable=True),col('usage_limit',Integer,nullable=True),col('per_user_limit',Integer,server_default=text('1')),col('starts_at',DateTime(timezone=True)),col('ends_at',DateTime(timezone=True)),col('is_active',Boolean,server_default=text('true')),ts('created_at'),UniqueConstraint('store_id','code'),ck('code',"code ~ '^[A-Z0-9_-]+$'"),ck('value',"discount_value > 0 AND discount_value <> 'NaN'::numeric AND (discount_type='fixed' OR (discount_type='percentage' AND discount_value <= 100))"),ck('limits',"minimum_amount >= 0 AND minimum_amount <> 'NaN'::numeric AND (maximum_discount IS NULL OR (maximum_discount > 0 AND maximum_discount <> 'NaN'::numeric)) AND (usage_limit IS NULL OR usage_limit > 0) AND per_user_limit > 0 AND ends_at > starts_at"))
coupon_redemptions=Table('coupon_redemptions',metadata,ident('redemption_id'),fk('coupon_id','coupons.coupon_id'),fk('seller_order_id','seller_orders.seller_order_id',unique=True),col('discount_amount',Numeric(20,4)),ts('created_at'),ck('discount',"discount_amount > 0 AND discount_amount <> 'NaN'::numeric"))
notifications=Table('notifications',metadata,ident('notification_id'),fk('user_id','users.user_id'),col('notification_type',String(50)),col('message_key',String(100)),col('params',JSONB,server_default=text("'{}'::jsonb")),col('read_at',DateTime(timezone=True),nullable=True),ts('created_at'),ck('params',"jsonb_typeof(params)='object'"),ck('read','read_at IS NULL OR read_at >= created_at'))
Index('ix_wishlists_product',wishlists.c.product_id)
Index('ix_coupon_redemptions_coupon',coupon_redemptions.c.coupon_id)
Index('ix_notifications_unread',notifications.c.user_id,notifications.c.created_at,postgresql_where=notifications.c.read_at.is_(None))

from alembic import op
revision='0005_additional'
down_revision='0004_fulfillment'
branch_labels=None
depends_on=None
new_tables=[wishlists,reviews,coupons,coupon_redemptions,notifications]
STATEMENTS=[
"""CREATE FUNCTION mh_review_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
IF NOT EXISTS (SELECT 1 FROM order_items oi JOIN seller_orders so USING(seller_order_id) WHERE oi.order_item_id=NEW.order_item_id AND so.status IN ('delivered','completed')) THEN RAISE EXCEPTION 'Review requires delivered purchase' USING ERRCODE='23514'; END IF; RETURN NEW; END; $$""",
"CREATE TRIGGER mh_review_guard BEFORE INSERT OR UPDATE ON reviews FOR EACH ROW EXECUTE FUNCTION mh_review_guard()",
"""CREATE FUNCTION mh_coupon_guard() RETURNS trigger LANGUAGE plpgsql AS $$ DECLARE cp coupons%ROWTYPE; so seller_orders%ROWTYPE; buyer bigint; currency text; places integer; used bigint; user_used bigint; expected numeric; BEGIN
SELECT * INTO cp FROM coupons WHERE coupon_id=NEW.coupon_id FOR UPDATE;
SELECT * INTO so FROM seller_orders WHERE seller_order_id=NEW.seller_order_id;
SELECT customer_id,currency_code INTO buyer,currency FROM orders WHERE order_id=so.order_id;
IF cp.coupon_id IS NULL OR so.seller_order_id IS NULL OR cp.store_id<>so.store_id OR NOT cp.is_active OR now()<cp.starts_at OR now()>=cp.ends_at OR so.status<>'paid' OR so.source_currency<>currency OR so.subtotal<cp.minimum_amount THEN RAISE EXCEPTION 'Coupon not eligible' USING ERRCODE='23514'; END IF;
SELECT decimal_places INTO places FROM currencies WHERE currency_code=currency;
expected:=CASE WHEN cp.discount_type='fixed' THEN cp.discount_value ELSE so.subtotal*cp.discount_value/100 END;
expected:=round(least(expected,so.subtotal,coalesce(cp.maximum_discount,so.subtotal)),places);
SELECT count(*) INTO used FROM coupon_redemptions WHERE coupon_id=cp.coupon_id;
SELECT count(*) INTO user_used FROM coupon_redemptions cr JOIN seller_orders s USING(seller_order_id) JOIN orders o USING(order_id) WHERE cr.coupon_id=cp.coupon_id AND o.customer_id=buyer;
IF (cp.usage_limit IS NOT NULL AND used>=cp.usage_limit) OR user_used>=cp.per_user_limit OR NEW.discount_amount<>expected OR NEW.discount_amount<>so.discount_amount THEN RAISE EXCEPTION 'Coupon limit or amount invalid' USING ERRCODE='23514'; END IF;
RETURN NEW; END; $$""",
"CREATE TRIGGER mh_coupon_guard BEFORE INSERT ON coupon_redemptions FOR EACH ROW EXECUTE FUNCTION mh_coupon_guard()",
"""CREATE FUNCTION mh_redemption_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Coupon redemption is immutable' USING ERRCODE='23514'; END; $$""",
"CREATE TRIGGER mh_redemption_immutable BEFORE UPDATE OR DELETE ON coupon_redemptions FOR EACH ROW EXECUTE FUNCTION mh_redemption_immutable()",
"""CREATE VIEW v_product_ratings AS SELECT p.product_id,count(r.review_id) AS review_count,avg(r.rating)::numeric(4,2) AS average_rating FROM products p LEFT JOIN product_variants v USING(product_id) LEFT JOIN order_items oi USING(variant_id) LEFT JOIN reviews r ON r.order_item_id=oi.order_item_id AND r.is_visible GROUP BY p.product_id""",
"""CREATE VIEW v_seller_revenue AS SELECT so.store_id,o.currency_code,count(*) AS seller_order_count,sum(so.total_amount) AS gross_amount,sum(coalesce(r.amount,0)) AS refunded_amount,sum(so.total_amount-coalesce(r.amount,0)) AS net_amount,sum(CASE WHEN r.refund_id IS NULL THEN so.commission_amount ELSE 0 END) AS net_commission FROM seller_orders so JOIN orders o USING(order_id) LEFT JOIN refunds r USING(seller_order_id) GROUP BY so.store_id,o.currency_code""",
"""CREATE VIEW v_marketplace_revenue AS SELECT currency_code,sum(gross_amount) AS gross_amount,sum(refunded_amount) AS refunded_amount,sum(net_amount) AS net_amount,sum(net_commission) AS net_commission FROM v_seller_revenue GROUP BY currency_code""",
"""CREATE VIEW v_daily_sales AS SELECT (o.created_at AT TIME ZONE 'UTC')::date AS sales_day,o.currency_code,count(DISTINCT o.order_id) AS order_count,sum(so.total_amount) AS gross_amount,sum(coalesce(r.amount,0)) AS refunded_amount,sum(so.total_amount-coalesce(r.amount,0)) AS net_amount FROM orders o JOIN seller_orders so USING(order_id) LEFT JOIN refunds r USING(seller_order_id) GROUP BY 1,2"""
]
def upgrade():
    metadata.create_all(op.get_bind(),tables=new_tables,checkfirst=False)
    for sql in STATEMENTS: op.execute(sql)
def downgrade():
    for view in ('v_daily_sales','v_marketplace_revenue','v_seller_revenue','v_product_ratings'): op.execute('DROP VIEW '+view)
    for table,trigger in [('coupon_redemptions','mh_redemption_immutable'),('coupon_redemptions','mh_coupon_guard'),('reviews','mh_review_guard')]:
        op.execute(f'DROP TRIGGER {trigger} ON {table}')
        op.execute(f'DROP FUNCTION {trigger}()')
    metadata.drop_all(op.get_bind(),tables=new_tables,checkfirst=False)
