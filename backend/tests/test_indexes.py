from sqlalchemy import text
from app.db import make_engine


def test_optimized_index_definitions():
    engine = make_engine()
    try:
        with engine.connect() as c:
            rows = c.execute(text("""SELECT ci.relname AS name, am.amname AS method,
                pg_get_indexdef(i.indexrelid) AS definition, i.indisvalid AS valid,
                i.indisready AS ready
                FROM pg_index i JOIN pg_class ci ON ci.oid=i.indexrelid
                JOIN pg_class ct ON ct.oid=i.indrelid
                JOIN pg_namespace ns ON ns.oid=ct.relnamespace
                JOIN pg_am am ON am.oid=ci.relam
                WHERE ns.nspname='public' AND ci.relname IN
                ('ix_products_name','ix_seller_orders_store_time_cover',
                 'ix_product_variants_attributes_gin')""")).mappings().all()
        found = {r['name']: r for r in rows}
        expected = {
            'ix_products_name': ('btree', 'ON public.products USING btree (name)'),
            'ix_seller_orders_store_time_cover': ('btree', 'ON public.seller_orders USING btree (store_id, created_at DESC) INCLUDE (seller_order_id, total_amount)'),
            'ix_product_variants_attributes_gin': ('gin', 'ON public.product_variants USING gin (attributes jsonb_path_ops)'),
        }
        assert set(found) == set(expected)
        for name, (method, definition) in expected.items():
            row = found[name]
            assert row['valid'] and row['ready']
            assert row['method'] == method
            assert definition in row['definition']
    finally:
        engine.dispose()
