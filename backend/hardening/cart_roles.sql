BEGIN;
DO $$ BEGIN
 IF current_database() NOT IN ('markethub','markethub_hardening') OR current_user <> 'markethub_user' THEN RAISE EXCEPTION 'Unexpected database or administrator'; END IF;
END $$;
GRANT INSERT (user_id) ON public.carts TO markethub_app;
GRANT INSERT (user_id,recipient_name,phone_number,country_code,region,city,district,address_line,postal_code,is_default) ON public.addresses TO markethub_app;
GRANT UPDATE (recipient_name,phone_number,country_code,region,city,district,address_line,postal_code,is_default) ON public.addresses TO markethub_app;
COMMIT;
