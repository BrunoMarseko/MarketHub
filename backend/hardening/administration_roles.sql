BEGIN;
DO $$ BEGIN
 IF current_database() NOT IN ('markethub','markethub_hardening') OR current_user <> 'markethub_user' THEN RAISE EXCEPTION 'Unexpected database or administrator'; END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='markethub_admin_owner') THEN CREATE ROLE markethub_admin_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT; END IF;
 IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='markethub_admin_owner' AND (rolcanlogin OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls OR rolinherit)) OR EXISTS (SELECT 1 FROM pg_auth_members WHERE roleid=(SELECT oid FROM pg_roles WHERE rolname='markethub_admin_owner') OR member=(SELECT oid FROM pg_roles WHERE rolname='markethub_admin_owner')) THEN RAISE EXCEPTION 'Unsafe owner'; END IF;
END $$;
GRANT USAGE ON SCHEMA public TO markethub_admin_owner;
GRANT SELECT (user_id,status,email,full_name,created_at) ON users TO markethub_admin_owner;
GRANT UPDATE(status) ON users TO markethub_admin_owner;
GRANT SELECT ON roles,user_roles TO markethub_admin_owner;
GRANT INSERT,DELETE ON user_roles TO markethub_admin_owner;
GRANT SELECT(user_id,revoked_at), UPDATE(revoked_at) ON refresh_sessions TO markethub_admin_owner;
GRANT INSERT ON audit_logs TO markethub_admin_owner;
DO $$ BEGIN EXECUTE format('GRANT USAGE ON SEQUENCE %s TO markethub_admin_owner',pg_get_serial_sequence('public.audit_logs','audit_id')::regclass); END $$;
CREATE OR REPLACE FUNCTION public.mh_admin_account(actor bigint,target bigint,operation text,value text,reason text) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE old_status text; rid smallint; before_value jsonb; after_value jsonb;
BEGIN
 PERFORM pg_advisory_xact_lock(81234003);
 IF NOT EXISTS (SELECT 1 FROM public.users u JOIN public.user_roles ur USING(user_id) JOIN public.roles r USING(role_id) WHERE u.user_id=actor AND u.status='active' AND r.role_name='admin') THEN RAISE EXCEPTION 'Administrator required' USING ERRCODE='42501'; END IF;
 IF reason IS NULL OR length(btrim(reason)) NOT BETWEEN 1 AND 500 THEN RAISE EXCEPTION 'Reason required' USING ERRCODE='23514'; END IF;
 SELECT status INTO old_status FROM public.users WHERE user_id=target FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Account missing' USING ERRCODE='P0002'; END IF;
 IF operation='status' THEN
  IF value NOT IN ('active','suspended') OR old_status='disabled' OR (actor=target AND value='suspended') THEN RAISE EXCEPTION 'Invalid status transition' USING ERRCODE='23514'; END IF;
  before_value=jsonb_build_object('status',old_status);
  UPDATE public.users SET status=value WHERE user_id=target;
  IF value='suspended' THEN UPDATE public.refresh_sessions SET revoked_at=clock_timestamp() WHERE user_id=target AND revoked_at IS NULL; END IF;
  after_value=jsonb_build_object('status',value);
 ELSIF operation IN ('assign','revoke') THEN
  SELECT role_id INTO rid FROM public.roles WHERE role_name=value AND role_name IN ('admin','customer','seller','logistics');
  IF NOT FOUND OR (operation='revoke' AND actor=target AND value='admin') THEN RAISE EXCEPTION 'Invalid role operation' USING ERRCODE='23514'; END IF;
  before_value=jsonb_build_object('role',value,'assigned',EXISTS(SELECT 1 FROM public.user_roles WHERE user_id=target AND role_id=rid));
  IF operation='assign' THEN INSERT INTO public.user_roles(user_id,role_id) VALUES(target,rid) ON CONFLICT DO NOTHING;
  ELSE DELETE FROM public.user_roles WHERE user_id=target AND role_id=rid; END IF;
  after_value=jsonb_build_object('role',value,'assigned',operation='assign');
 ELSE RAISE EXCEPTION 'Unknown operation' USING ERRCODE='23514'; END IF;
 IF NOT EXISTS (SELECT 1 FROM public.users u JOIN public.user_roles ur USING(user_id) JOIN public.roles r USING(role_id) WHERE u.status='active' AND r.role_name='admin') THEN RAISE EXCEPTION 'Last administrator' USING ERRCODE='23514'; END IF;
 INSERT INTO public.audit_logs(actor_id,action,entity_type,entity_id,old_values,new_values) VALUES(actor,'admin_'||operation,'user',target::text,before_value,after_value||jsonb_build_object('reason',reason));
 RETURN after_value;
END $$;
GRANT CREATE ON SCHEMA public TO markethub_admin_owner;
ALTER FUNCTION public.mh_admin_account(bigint,bigint,text,text,text) OWNER TO markethub_admin_owner;
REVOKE CREATE ON SCHEMA public FROM markethub_admin_owner;
REVOKE ALL ON FUNCTION public.mh_admin_account(bigint,bigint,text,text,text) FROM PUBLIC,markethub_app,markethub_report,markethub_auth;
GRANT EXECUTE ON FUNCTION public.mh_admin_account(bigint,bigint,text,text,text) TO markethub_app;
GRANT SELECT(user_id,email,full_name,status,created_at) ON users TO markethub_app;
COMMIT;
