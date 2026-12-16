BEGIN;
DO $$ BEGIN
IF current_database() NOT IN ('markethub','markethub_hardening') OR current_user <> 'markethub_user' THEN RAISE EXCEPTION 'Unexpected database or administrator'; END IF;
END $$;
GRANT SELECT ON public.v_daily_sales,public.v_inventory_reconciliation,public.v_low_stock,public.v_marketplace_revenue,public.v_product_catalogue,public.v_product_ratings,public.v_seller_revenue TO markethub_app;
COMMIT;
