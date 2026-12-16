import secrets
from pathlib import Path
from datetime import datetime, timedelta, timezone

from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.main import create_app


def test_administration_market_live():
    cfg = dotenv_values(Path(__file__).resolve().parents[2] / ".env")

    def engine(key):
        return create_engine(
            make_url(cfg[key]).set(database="markethub_hardening"),
            hide_parameters=True
        )

    owner = engine("DATABASE_URL")
    app = create_app(
        lambda: engine("APP_DATABASE_URL"),
        lambda: (
            engine("AUTH_DATABASE_URL"),
            secrets.token_hex(48)
        )
    )

    tag = secrets.token_hex(8)
    password = "Synthetic test password 123!"
    base = "/api/v1/admin"

    try:
        with TestClient(app) as client:

            def account(label, administrator=False):
                email = f"{label}-{tag}@example.com"

                r = client.post(
                    "/api/v1/auth/register",
                    json={
                        "email": email,
                        "password": password,
                        "full_name": "Marketplace Administration Test"
                    }
                )
                assert r.status_code == 201, r.text
                uid = r.json()["user_id"]

                if administrator:
                    with owner.begin() as c:
                        c.execute(text("""
                            INSERT INTO user_roles(user_id,role_id)
                            SELECT :uid,role_id FROM roles
                            WHERE role_name='admin'
                        """), {"uid": uid})

                r = client.post(
                    "/api/v1/auth/login",
                    json={"email": email, "password": password}
                )
                assert r.status_code == 200, r.text

                return {
                    "Authorization":
                        "Bearer " + r.json()["access_token"]
                }

            ah = account("market-admin", True)
            uh = account("market-customer")

            for path in [
                "/dashboard",
                "/stores",
                "/products",
                "/categories",
                "/coupons",
                "/exchange-rates",
                "/audit-logs"
            ]:
                assert client.get(base + path).status_code == 401
                assert client.get(
                    base + path, headers=uh
                ).status_code == 403

                r = client.get(base + path, headers=ah)
                assert r.status_code == 200, r.text

                if path != "/dashboard":
                    assert isinstance(r.json()["items"], list)

                print(f"PASS: Protected GET {path}")

            with owner.begin() as c:
                uid = c.execute(text("""
                    SELECT user_id FROM users
                    WHERE email=:email
                """), {
                    "email": f"market-customer-{tag}@example.com"
                }).scalar_one()

                sid = c.execute(text("""
                    INSERT INTO stores(
                        owner_id,store_name,slug,currency_code
                    )
                    VALUES(:uid,:name,:slug,'TWD')
                    RETURNING store_id
                """), {
                    "uid": uid,
                    "name": "Administration Test Store",
                    "slug": "admin-store-" + tag
                }).scalar_one()

            r = client.patch(
                f"{base}/stores/{sid}/status",
                headers=ah,
                json={
                    "approval_status": "approved",
                    "reason": "Marketplace integration test"
                }
            )
            assert r.status_code == 200, r.text
            assert r.json()["approval_status"] == "approved"
            print("PASS: Store approval")

            category = {
                "name_en": "Administration Test Category",
                "name_zh_tw": "Test Category",
                "slug": "admin-category-" + tag,
                "reason": "Marketplace integration test"
            }

            assert client.post(
                base + "/categories",
                headers=uh,
                json=category
            ).status_code == 403

            r = client.post(
                base + "/categories",
                headers=ah,
                json=category
            )
            assert r.status_code == 201, r.text
            cid = r.json()["category_id"]
            print("PASS: Category creation")

            r = client.patch(
                f"{base}/categories/{cid}",
                headers=ah,
                json={
                    "name_en": "Updated Test Category",
                    "reason": "Marketplace integration test"
                }
            )
            assert r.status_code == 200, r.text
            assert r.json()["name_en"] == "Updated Test Category"
            print("PASS: Category modification")

            with owner.begin() as c:
                pid = c.execute(text("""
                    INSERT INTO products(
                        store_id,category_id,name,description
                    )
                    VALUES(:sid,:cid,:name,:description)
                    RETURNING product_id
                """), {
                    "sid": sid,
                    "cid": cid,
                    "name": "Administration Test Product",
                    "description": "Synthetic integration fixture"
                }).scalar_one()

            for status in ["suspended", "draft"]:
                r = client.patch(
                    f"{base}/products/{pid}/status",
                    headers=ah,
                    json={
                        "status": status,
                        "reason": "Marketplace integration test"
                    }
                )
                assert r.status_code == 200, r.text
                assert r.json()["status"] == status
                print(f"PASS: Product status {status}")

            now = datetime.now(timezone.utc)

            r = client.post(
                base + "/coupons",
                headers=ah,
                json={
                    "store_id": sid,
                    "code": "TEST_" + tag.upper(),
                    "discount_type": "percentage",
                    "discount_value": 10,
                    "minimum_amount": 100,
                    "usage_limit": 20,
                    "per_user_limit": 1,
                    "starts_at": now.isoformat(),
                    "ends_at": (now + timedelta(days=7)).isoformat(),
                    "reason": "Marketplace integration test"
                }
            )
            assert r.status_code == 201, r.text
            coupon_id = r.json()["coupon_id"]
            print("PASS: Coupon creation")

            for active in [False, True]:
                r = client.patch(
                    f"{base}/coupons/{coupon_id}",
                    headers=ah,
                    json={
                        "is_active": active,
                        "reason": "Marketplace integration test"
                    }
                )
                assert r.status_code == 200, r.text
                assert r.json()["is_active"] == active
                print(f"PASS: Coupon active={active}")

            r = client.post(
                base + "/exchange-rates",
                headers=ah,
                json={
                    "source_currency": "USD",
                    "target_currency": "TWD",
                    "rate": "32.50",
                    "effective_at": (
                        now + timedelta(days=3650)
                    ).isoformat(),
                    "rate_source": "Integration test " + tag,
                    "reason": "Marketplace integration test"
                }
            )
            assert r.status_code == 201, r.text
            assert r.json()["exchange_rate_id"] > 0
            print("PASS: Exchange rate creation")

            r = client.get(
                base + "/audit-logs",
                headers=ah
            )
            assert r.status_code == 200, r.text
            assert r.json()["items"]

            audit_id = r.json()["items"][0]["audit_id"]

            r = client.get(
                f"{base}/audit-logs/{audit_id}",
                headers=ah
            )
            assert r.status_code == 200, r.text
            assert r.json()["audit_id"] == audit_id
            print("PASS: Audit record retrieval")

    finally:
        owner.dispose()
