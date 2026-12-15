
-- MarketHub authentication database security configuration.
-- Run separately in markethub and markethub_hardening
-- as markethub_user, after the base schema is installed.

BEGIN;

-- 1. Validate the database and provision restricted roles.
DO $$
DECLARE
    registration_oid oid;
BEGIN
    IF current_database() NOT IN ('markethub','markethub_hardening')
       OR current_user <> 'markethub_user' THEN
        RAISE EXCEPTION 'Unexpected database or administrator';
    END IF;

    -- Authentication runtime role.
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'markethub_auth'
    ) THEN
        CREATE ROLE markethub_auth
            LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'markethub_auth'
          AND (
              rolsuper OR rolcreatedb OR rolcreaterole
              OR rolreplication OR rolbypassrls OR NOT rolcanlogin
          )
    ) OR EXISTS (
        SELECT 1 FROM pg_auth_members
        WHERE member = (
            SELECT oid FROM pg_roles
            WHERE rolname = 'markethub_auth'
        )
    ) THEN
        RAISE EXCEPTION 'Unsafe authentication role';
    END IF;

    -- Dedicated SECURITY DEFINER function owner.
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'markethub_registration_owner'
    ) THEN
        CREATE ROLE markethub_registration_owner
            NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
            NOREPLICATION NOBYPASSRLS NOINHERIT;
    END IF;

    SELECT oid INTO registration_oid
    FROM pg_roles
    WHERE rolname = 'markethub_registration_owner';

    IF EXISTS (
        SELECT 1 FROM pg_roles
        WHERE oid = registration_oid
          AND (
              rolsuper OR rolcreatedb OR rolcreaterole
              OR rolreplication OR rolbypassrls
              OR rolcanlogin OR rolinherit
          )
    ) OR EXISTS (
        SELECT 1 FROM pg_auth_members
        WHERE roleid = registration_oid
           OR member = registration_oid
    ) THEN
        RAISE EXCEPTION 'Unsafe registration owner role';
    END IF;

    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO markethub_auth',
        current_database()
    );

    EXECUTE format(
        'REVOKE TEMPORARY ON DATABASE %I FROM markethub_auth',
        current_database()
    );
END $$;

-- 2. Configure authentication runtime privileges.
REVOKE CREATE ON SCHEMA public FROM markethub_auth;
GRANT USAGE ON SCHEMA public TO markethub_auth;

REVOKE ALL ON ALL TABLES IN SCHEMA public
FROM markethub_auth;

REVOKE ALL ON ALL SEQUENCES IN SCHEMA public
FROM markethub_auth;

REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public
FROM markethub_auth;

GRANT SELECT (
    user_id, email, password_hash, full_name,
    preferred_language, preferred_currency, status
) ON users TO markethub_auth;

GRANT UPDATE (password_hash)
ON users TO markethub_auth;

GRANT SELECT ON roles, user_roles
TO markethub_auth;

GRANT SELECT, INSERT ON refresh_sessions
TO markethub_auth;

GRANT UPDATE (revoked_at)
ON refresh_sessions TO markethub_auth;

-- 3. Configure dedicated registration-owner privileges.
REVOKE CREATE ON SCHEMA public
FROM markethub_registration_owner;

REVOKE ALL ON ALL TABLES IN SCHEMA public
FROM markethub_registration_owner;

REVOKE ALL ON ALL SEQUENCES IN SCHEMA public
FROM markethub_registration_owner;

GRANT USAGE ON SCHEMA public
TO markethub_registration_owner;

GRANT SELECT (user_id, email),
      INSERT (
          email, password_hash, full_name,
          preferred_language, preferred_currency
      )
ON users TO markethub_registration_owner;

GRANT SELECT (role_id, role_name)
ON roles TO markethub_registration_owner;

GRANT INSERT (user_id, role_id)
ON user_roles TO markethub_registration_owner;

-- Grant access to the users identity/serial sequence.
DO $$
DECLARE
    seq_name text;
BEGIN
    seq_name := pg_get_serial_sequence(
        'public.users',
        'user_id'
    );

    IF seq_name IS NOT NULL THEN
        EXECUTE format(
            'GRANT USAGE ON SEQUENCE %s TO markethub_registration_owner',
            seq_name::regclass
        );
    END IF;
END $$;

-- 4. Create the restricted customer-registration function.
CREATE OR REPLACE FUNCTION public.mh_register_customer(
    p_email text,
    p_hash text,
    p_name text,
    p_language text,
    p_currency text
)
RETURNS bigint
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
DECLARE
    uid bigint;
BEGIN
    IF p_hash NOT LIKE '$argon2id$%' THEN
        RAISE EXCEPTION 'Invalid password hash';
    END IF;

    INSERT INTO public.users(
        email,
        password_hash,
        full_name,
        preferred_language,
        preferred_currency
    )
    VALUES (
        p_email,
        p_hash,
        p_name,
        p_language,
        p_currency
    )
    ON CONFLICT (email) DO NOTHING
    RETURNING user_id INTO uid;

    IF uid IS NOT NULL THEN
        INSERT INTO public.user_roles(user_id, role_id)
        SELECT uid, role_id
        FROM public.roles
        WHERE role_name = 'customer';

        IF NOT FOUND THEN
            RAISE EXCEPTION 'Customer role missing';
        END IF;
    END IF;

    RETURN uid;
END;
$$;

-- 5. Transfer function ownership.
-- PostgreSQL requires the new owner to have CREATE on its schema
-- when ownership is transferred.

GRANT CREATE ON SCHEMA public
TO markethub_registration_owner;

ALTER FUNCTION public.mh_register_customer(
    text, text, text, text, text
)
OWNER TO markethub_registration_owner;

-- Remove temporary schema creation permission.
REVOKE CREATE ON SCHEMA public
FROM markethub_registration_owner;

-- 6. Restrict execution to the authentication runtime.
REVOKE ALL ON FUNCTION public.mh_register_customer(
    text, text, text, text, text
) FROM PUBLIC, markethub_app, markethub_report;

GRANT EXECUTE ON FUNCTION public.mh_register_customer(
    text, text, text, text, text
) TO markethub_auth;

COMMIT;
