"""Install three measured candidate indexes; reversible, no data changes."""
from alembic import op

revision = '0006_indexes'
down_revision = '0005_additional'
branch_labels = None
depends_on = None

def upgrade():
    op.execute('CREATE INDEX ix_products_name ON products(name)')
    op.execute('CREATE INDEX ix_seller_orders_store_time_cover ON seller_orders(store_id,created_at DESC) INCLUDE (seller_order_id,total_amount)')
    op.execute('CREATE INDEX ix_product_variants_attributes_gin ON product_variants USING gin(attributes jsonb_path_ops)')

def downgrade():
    op.execute('DROP INDEX ix_product_variants_attributes_gin')
    op.execute('DROP INDEX ix_seller_orders_store_time_cover')
    op.execute('DROP INDEX ix_products_name')
