import secrets
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError


@pytest.mark.parametrize("operation,value", [
    ("status", "suspended"),
    ("revoke", "admin"),
])
def test_administration_concurrency(operation, value):
    cfg = dotenv_values(
        Path(__file__).resolve().parents[2] / ".env"
    )

    def engine(key):
        return create_engine(
            make_url(cfg[key]).set(
                database="markethub_hardening"
            ),
            hide_parameters=True
        )

    owner = engine("DATABASE_URL")
    runtime = engine("APP_DATABASE_URL")

    tag = secrets.token_hex(8)
    reason = "Concurrency test " + tag
    ids = []

    try:
        with owner.begin() as c:
            for label in ["a", "b"]:
                uid = c.execute(text("""
                    INSERT INTO users(
                        email,password_hash,full_name,
                        preferred_language,preferred_currency
                    )
                    VALUES(
                        :email,'!disabled-test-password!',
                        :name,'en','TWD'
                    )
                    RETURNING user_id
                """), {
                    "email": f"concurrency-{label}-{tag}@example.com",
                    "name": f"Concurrency Test {label}"
                }).scalar_one()

                c.execute(text("""
                    INSERT INTO user_roles(user_id,role_id)
                    SELECT :uid,role_id FROM roles
                    WHERE role_name='admin'
                """), {"uid": uid})

                ids.append(uid)

        a, b = ids
        barrier = Barrier(2, timeout=10)

        def attempt(actor, target):
            try:
                with runtime.begin() as c:
                    c.execute(text(
                        "SET LOCAL statement_timeout='15s'"
                    ))
                    c.execute(text(
                        "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"
                    ))

                    barrier.wait()

                    c.execute(text("""
                        SELECT public.mh_admin_account(
                            :actor,:target,:operation,
                            :value,:reason
                        )
                    """), {
                        "actor": actor,
                        "target": target,
                        "operation": operation,
                        "value": value,
                        "reason": reason
                    }).scalar_one()

                return "success"

            except DBAPIError as exc:
                return getattr(exc.orig, "sqlstate", None)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(attempt, a, b)
            second = pool.submit(attempt, b, a)

            results = [
                first.result(timeout=30),
                second.result(timeout=30)
            ]

        assert sorted(results) == ["42501", "success"], results

        print(f"PASS: Concurrent {operation}")
        print("PASS: Exactly one transaction succeeded")
        print("PASS: Competing administrator rejected")

        with owner.connect() as c:
            remaining = c.execute(text("""
                SELECT COUNT(*)
                FROM users u
                JOIN user_roles ur USING(user_id)
                JOIN roles r USING(role_id)
                WHERE u.user_id IN (:a,:b)
                  AND u.status='active'
                  AND r.role_name='admin'
            """), {"a": a, "b": b}).scalar_one()

            assert remaining == 1
            print("PASS: One active test administrator remains")

            audits = c.execute(text("""
                SELECT COUNT(*)
                FROM audit_logs
                WHERE actor_id IN (:a,:b)
                  AND new_values->>'reason'=:reason
            """), {
                "a": a,
                "b": b,
                "reason": reason
            }).scalar_one()

            assert audits == 1
            print("PASS: Exactly one committed audit record")

    finally:
        try:
            with owner.begin() as c:
                for uid in ids:
                    c.execute(text("""
                        UPDATE users
                        SET status='suspended'
                        WHERE user_id=:uid
                    """), {"uid": uid})

                    c.execute(text("""
                        DELETE FROM user_roles
                        WHERE user_id=:uid
                    """), {"uid": uid})
        finally:
            runtime.dispose()
            owner.dispose()
