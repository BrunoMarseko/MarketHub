BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT version_num FROM alembic_version;
SELECT count(*) AS business_tables FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' AND table_name<>'alembic_version';
SELECT count(*) AS views FROM information_schema.views WHERE table_schema='public';
SELECT current_user, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname=current_user;
SELECT 'inventory mismatch' AS check_name, count(*) AS violations FROM v_inventory_reconciliation WHERE NOT reconciled
UNION ALL SELECT 'missing inventory',count(*) FROM product_variants v LEFT JOIN inventory i USING(variant_id) WHERE i.variant_id IS NULL
UNION ALL SELECT 'order total mismatch',count(*) FROM orders o LEFT JOIN (SELECT order_id,sum(total_amount) AS total FROM seller_orders GROUP BY order_id) s USING(order_id) WHERE s.total IS DISTINCT FROM o.total_amount
UNION ALL SELECT 'seller subtotal mismatch',count(*) FROM seller_orders s LEFT JOIN (SELECT seller_order_id,sum(line_total) AS total FROM order_items GROUP BY seller_order_id) i USING(seller_order_id) WHERE i.total IS DISTINCT FROM s.subtotal
UNION ALL SELECT 'payment mismatch',count(*) FROM orders o LEFT JOIN payments p USING(order_id) WHERE p.amount IS DISTINCT FROM o.total_amount
UNION ALL SELECT 'refund exceeds payment',count(*) FROM payments p JOIN (SELECT payment_id,sum(amount) AS total FROM refunds GROUP BY payment_id) r USING(payment_id) WHERE r.total>p.amount
UNION ALL SELECT 'cancelled without full refund',count(*) FROM seller_orders s LEFT JOIN (SELECT seller_order_id,sum(amount) AS total FROM refunds GROUP BY seller_order_id) r USING(seller_order_id) WHERE s.status='cancelled' AND r.total IS DISTINCT FROM s.total_amount;
SELECT 'orders' AS entity,count(*) FROM orders UNION ALL SELECT 'variants',count(*) FROM product_variants UNION ALL SELECT 'payments',count(*) FROM payments;
COMMIT;
