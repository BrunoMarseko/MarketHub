-- Reference only; apply through Alembic.
CREATE INDEX ix_products_name ON products(name);
CREATE INDEX ix_seller_orders_store_time_cover ON seller_orders(store_id,created_at DESC) INCLUDE (seller_order_id,total_amount);
CREATE INDEX ix_product_variants_attributes_gin ON product_variants USING gin(attributes jsonb_path_ops);
