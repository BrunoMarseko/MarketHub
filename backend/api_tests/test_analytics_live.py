import os
import secrets
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from fastapi.testclient import TestClient
from app.main import create_app


@pytest.mark.skipif(
    os.environ.get("MARKETHUB_ANALYTICS_LIVE") != "1",
    reason="Opt-in analytics integration"
)
def test_live_analytics():
    cfg = dotenv_values(Path(__file__).resolve().parents[2] / ".env")

    def url(key):
        return make_url(cfg[key]).set(database="markethub_hardening")

    db = create_engine(url("DATABASE_URL"), hide_parameters=True)
    app = create_app(
        lambda: create_engine(
            url("APP_DATABASE_URL"), hide_parameters=True
        ),
        lambda: (
            create_engine(
                url("AUTH_DATABASE_URL"), hide_parameters=True
            ),
            secrets.token_hex(48)
        )
    )

    key = secrets.token_hex(8)

    try:
        with TestClient(app) as client:

            def call(method, path, expected, headers=None, **kwargs):
                r = client.request(
                    method, "/api/v1" + path,
                    headers=headers, **kwargs
                )
                assert r.status_code == expected, (
                    method, path, r.status_code,
                    r.text if "/auth/" not in path else "Auth omitted"
                )
                return r.json() if r.content else None

            def register(name, role):
                creds = {
                    "email": f"analytics-{key}-{name}@example.com",
                    "password": secrets.token_urlsafe(24)
                }

                uid = call("POST", "/auth/register", 201, json={
                    **creds, "full_name": "Synthetic Analytics User"
                })["user_id"]

                if role != "customer":
                    with db.begin() as c:
                        c.execute(text("""
                            INSERT INTO user_roles(user_id,role_id)
                            SELECT :u,role_id FROM roles
                            WHERE role_name=:r
                        """), {"u": uid, "r": role})

                token = call(
                    "POST", "/auth/login", 200, json=creds
                )["access_token"]

                return uid, {"Authorization": "Bearer " + token}

            buyer, bh = register("buyer", "customer")
            seller_a, ah = register("seller-a", "seller")
            seller_b, sh = register("seller-b", "seller")
            admin, mh = register("admin", "admin")

            def marketplace():
                rows = call(
                    "GET", "/admin/analytics/revenue", 200, mh
                )
                row = next(
                    (r for r in rows if r["currency_code"] == "TWD"),
                    {}
                )
                return {
                    k: Decimal(row.get(k, "0"))
                    for k in (
                        "gross_amount", "refunded_amount",
                        "net_amount", "net_commission"
                    )
                }

            before = marketplace()

            stores, products, variants = [], [], []

            with db.begin() as c:
                assert c.execute(text(
                    "SELECT current_database()"
                )).scalar_one() == "markethub_hardening"

                cat = c.execute(text("""
                    SELECT category_id FROM categories
                    WHERE is_active
                    ORDER BY category_id LIMIT 1
                """)).scalar_one()

                for n, owner in enumerate((seller_a, seller_b)):
                    name = f"analytics-{key}-{n}"

                    sid = c.execute(text("""
                        INSERT INTO stores(
                            owner_id,store_name,slug,currency_code,
                            approval_status,commission_rate
                        )
                        VALUES (:u,:n,:n,'TWD','approved',0.05)
                        RETURNING store_id
                    """), {"u": owner, "n": name}).scalar_one()

                    pid = c.execute(text("""
                        INSERT INTO products(
                            store_id,category_id,name,
                            description,status
                        )
                        VALUES (:s,:c,:n,'Synthetic','active')
                        RETURNING product_id
                    """), {
                        "s": sid, "c": cat, "n": name
                    }).scalar_one()

                    vid = c.execute(text("""
                        INSERT INTO product_variants(
                            product_id,sku,variant_name,price
                        )
                        VALUES (:p,:sku,'Standard',100)
                        RETURNING variant_id
                    """), {
                        "p": pid, "sku": name
                    }).scalar_one()

                    c.execute(text("""
                        SELECT adjust_inventory(:v,5,'restock')
                    """), {"v": vid})

                    stores.append(sid)
                    products.append(pid)
                    variants.append(vid)

                code = "ANA-" + key.upper()

                c.execute(text("""
                    INSERT INTO coupons(
                        store_id,code,discount_type,
                        discount_value,starts_at,ends_at
                    )
                    VALUES (
                        :s,:code,'percentage',10,
                        now()-interval '1 day',
                        now()+interval '1 day'
                    )
                """), {"s": stores[0], "code": code})

            address = call(
                "POST", "/customer/addresses", 201, bh,
                json={
                    "recipient_name": "Test",
                    "phone_number": "000",
                    "country_code": "TW",
                    "region": "Test",
                    "city": "Test",
                    "address_line": "Test",
                    "is_default": True
                }
            )["address_id"]

            for v, qty in zip(variants, (2, 1)):
                call("POST", "/customer/cart/items", 200, bh, json={
                    "variant_id": v, "quantity": qty
                })

            oid = call("POST", "/customer/checkout", 200, bh, json={
                "address_id": address,
                "currency": "TWD",
                "coupons": {str(stores[0]): code},
                "idempotency_key": str(uuid.uuid4())
            })["order_id"]

            def seller_revenue(headers, store):
                result = call(
                    "GET", "/seller/analytics/revenue", 200, headers
                )
                assert {r["store_id"] for r in result} == {store}
                assert len(result) == 1
                assert result[0]["currency_code"] == "TWD"
                return result[0]

            def amounts(row):
                return tuple(Decimal(row[k]) for k in (
                    "gross_amount", "refunded_amount",
                    "net_amount", "net_commission",
                    "seller_net_amount"
                ))

            assert amounts(seller_revenue(ah, stores[0])) == (
                180, 0, 180, 9, 171
            )
            assert amounts(seller_revenue(sh, stores[1])) == (
                100, 0, 100, 5, 95
            )

            with db.connect() as c:
                sid = c.execute(text("""
                    SELECT seller_order_id FROM seller_orders
                    WHERE order_id=:o AND store_id=:s
                """), {
                    "o": oid, "s": stores[1]
                }).scalar_one()

                day = c.execute(text("""
                    SELECT (created_at AT TIME ZONE 'UTC')::date
                    FROM orders WHERE order_id=:o
                """), {"o": oid}).scalar_one().isoformat()

            call(
                "PATCH",
                f"/customer/seller-orders/{sid}/status",
                200, bh, json={"status": "cancelled"}
            )

            assert amounts(seller_revenue(ah, stores[0])) == (
                180, 0, 180, 9, 171
            )
            assert amounts(seller_revenue(sh, stores[1])) == (
                100, 100, 0, 0, 0
            )

            after = marketplace()

            assert {
                k: after[k] - before[k] for k in before
            } == {
                "gross_amount": Decimal("280"),
                "refunded_amount": Decimal("100"),
                "net_amount": Decimal("180"),
                "net_commission": Decimal("9")
            }

            for headers, store, product, variant, qty, status in (
                (ah, stores[0], products[0], variants[0], 3, "paid"),
                (sh, stores[1], products[1], variants[1], 5, "cancelled")
            ):
                low = call(
                    "GET", "/seller/analytics/low-stock", 200, headers
                )

                assert len(low) == 1
                assert low[0]["store_id"] == store
                assert low[0]["variant_id"] == variant
                assert low[0]["quantity"] == qty

                ratings = call(
                    "GET",
                    "/seller/analytics/product-ratings",
                    200, headers
                )

                assert len(ratings) == 1
                assert ratings[0]["product_id"] == product
                assert ratings[0]["review_count"] == 0

                statuses = call(
                    "GET",
                    "/seller/analytics/order-status",
                    200, headers
                )

                assert statuses == [{
                    "status": status, "seller_order_count": 1
                }]

                daily = call(
                    "GET", "/seller/analytics/daily-sales",
                    200, headers,
                    params={"start": day, "end": day}
                )

                assert len(daily) == 1
                assert daily[0]["order_count"] == 1
                assert daily[0]["currency_code"] == "TWD"
                assert Decimal(daily[0]["net_amount"]) == (
                    180 if store == stores[0] else 0
                )

            call("GET", "/admin/analytics/revenue", 403, ah)
            call("GET", "/seller/analytics/revenue", 403, bh)

            mismatches = call(
                "GET", "/admin/analytics/inventory",
                200, mh, params={"mismatches_only": True}
            )

            assert mismatches == []

            public = call(
                "GET", f"/products/{products[0]}/ratings", 200
            )

            assert public["review_count"] == 0
            assert public["average_rating"] is None

            with db.begin() as c:
                c.execute(text("""
                    UPDATE products SET status='archived'
                    WHERE product_id=:p
                """), {"p": products[0]})

            call(
                "GET", f"/products/{products[0]}/ratings", 404
            )

    finally:
        db.dispose()
