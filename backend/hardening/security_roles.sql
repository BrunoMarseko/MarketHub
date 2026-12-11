-- Run as existing migration owner, never as the runtime account.
BEGIN;
DO $$
BEGIN
 IF current_database() NOT IN ('markethub_hardening','markethub','markethub_benchmark','markethub_recovery') OR current_user <> 'markethub_user' THEN
  RAISE EXCEPTION 'Unexpected database or administrator';
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='markethub_app') THEN
  CREATE ROLE markethub_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='markethub_report') THEN
  CREATE ROLE markethub_report LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
 END IF;
 IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('markethub_app','markethub_report') AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls OR NOT rolcanlogin)) OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member IN (SELECT oid FROM pg_roles WHERE rolname IN ('markethub_app','markethub_report'))) THEN
  RAISE EXCEPTION 'Unexpected pre-existing role attributes or memberships';
 END IF;
 EXECUTE format('REVOKE CONNECT, TEMPORARY ON DATABASE %I FROM PUBLIC',current_database());
 EXECUTE format('GRANT CONNECT ON DATABASE %I TO markethub_app, markethub_report',current_database());
END $$;
REVOKE CREATE ON SCHEMA public FROM PUBLIC, markethub_app, markethub_report;
GRANT USAGE ON SCHEMA public TO markethub_app, markethub_report;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, markethub_app, markethub_report;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, markethub_app, markethub_report;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC, markethub_app, markethub_report;
-- Current checkout and fulfillment only. Future API endpoints require reviewed grants.
GRANT SELECT (user_id,status) ON users TO markethub_app;
GRANT SELECT ON roles,user_roles,addresses,currencies,exchange_rates,carts,cart_items,products,product_variants,stores,categories,inventory,inventory_movements,coupons,coupon_redemptions,checkout_requests,orders,seller_orders,order_items,payments,refunds,shipments,order_status_history TO markethub_app;
GRANT INSERT ON checkout_requests,orders,seller_orders,order_items,payments,coupon_redemptions,inventory_movements,refunds,shipments,order_status_history,audit_logs TO markethub_app;
GRANT UPDATE (status,error_code,completed_at) ON checkout_requests TO markethub_app;
GRANT UPDATE (status) ON seller_orders TO markethub_app;
GRANT UPDATE (status,delivered_at) ON shipments TO markethub_app;
GRANT UPDATE (quantity) ON inventory TO markethub_app;
GRANT UPDATE (order_item_id) ON inventory_movements TO markethub_app;
GRANT INSERT,DELETE ON cart_items TO markethub_app;
-- SELECT FOR UPDATE requires UPDATE privilege on at least one column per locked table.
GRANT UPDATE (updated_at) ON carts,products,product_variants,stores TO markethub_app;
GRANT UPDATE (quantity) ON cart_items TO markethub_app;
GRANT UPDATE (name_en) ON categories TO markethub_app;
GRANT UPDATE (is_active) ON coupons TO markethub_app;
GRANT UPDATE (status) ON payments TO markethub_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO markethub_app;
GRANT EXECUTE ON FUNCTION adjust_inventory(bigint,integer,text,bigint,text) TO markethub_app;
GRANT SELECT ON v_product_catalogue,v_inventory_reconciliation,v_low_stock,v_product_ratings,v_seller_revenue,v_marketplace_revenue,v_daily_sales TO markethub_report;
COMMIT;

