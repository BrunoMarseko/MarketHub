import os
import secrets
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from fastapi.testclient import TestClient
from app.main import create_app


@pytest.mark.skipif(
    os.environ.get("MARKETHUB_FULFILLMENT_LIVE") != "1",
    reason="Opt-in fulfillment integration"
)
def test_live_fulfillment():
    cfg = dotenv_values(Path(__file__).resolve().parents[2] / ".env")

    def url(key):
        return make_url(cfg[key]).set(database="markethub_hardening")

    db = create_engine(url("DATABASE_URL"), hide_parameters=True)
    app = create_app(
        lambda: create_engine(url("APP_DATABASE_URL"), hide_parameters=True),
        lambda: (
            create_engine(url("AUTH_DATABASE_URL"), hide_parameters=True),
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
                    r.text if "/auth/" not in path else "Auth response omitted"
                )
                return r.json() if r.content else None

            def register(name, role):
                credentials = {
                    "email": f"fulfillment-{key}-{name}@example.com",
                    "password": secrets.token_urlsafe(24)
                }
                uid = call("POST", "/auth/register", 201, json={
                    **credentials, "full_name": "Synthetic Fulfillment User"
                })["user_id"]

                if role != "customer":
                    with db.begin() as c:
                        c.execute(text("""
                            INSERT INTO user_roles(user_id, role_id)
                            SELECT :u, role_id FROM roles
                            WHERE role_name=:r
                        """), {"u": uid, "r": role})

                token = call(
                    "POST", "/auth/login", 200, json=credentials
                )["access_token"]

                return uid, {"Authorization": "Bearer " + token}

            buyer, bh = register("buyer", "customer")
            seller, sh = register("seller", "seller")
            other, oh = register("other", "seller")
            logistics, lh = register("logistics", "logistics")
            admin, ah = register("admin", "admin")

            with db.begin() as c:
                assert c.execute(text(
                    "SELECT current_database()"
                )).scalar_one() == "markethub_hardening"

                category = c.execute(text("""
                    SELECT category_id FROM categories
                    WHERE is_active ORDER BY category_id LIMIT 1
                """)).scalar_one()

                store = c.execute(text("""
                    INSERT INTO stores(
                        owner_id, store_name, slug,
                        currency_code, approval_status
                    )
                    VALUES (:u,:n,:n,'TWD','approved')
                    RETURNING store_id
                """), {
                    "u": seller, "n": "fulfillment-" + key
                }).scalar_one()

                product = c.execute(text("""
                    INSERT INTO products(
                        store_id,category_id,name,description,status
                    )
                    VALUES (:s,:c,'Test','Synthetic','active')
                    RETURNING product_id
                """), {"s": store, "c": category}).scalar_one()

                variant = c.execute(text("""
                    INSERT INTO product_variants(
                        product_id,sku,variant_name,price
                    )
                    VALUES (:p,:sku,'Standard',100)
                    RETURNING variant_id
                """), {
                    "p": product, "sku": "FUL-" + key
                }).scalar_one()

                c.execute(text("""
                    SELECT adjust_inventory(:v,10,'restock')
                """), {"v": variant})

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

            def purchase():
                call("POST", "/customer/cart/items", 200, bh, json={
                    "variant_id": variant, "quantity": 2
                })

                oid = call("POST", "/customer/checkout", 200, bh, json={
                    "address_id": address,
                    "currency": "TWD",
                    "idempotency_key": str(uuid.uuid4())
                })["order_id"]

                with db.connect() as c:
                    return c.execute(text("""
                        SELECT seller_order_id FROM seller_orders
                        WHERE order_id=:o
                    """), {"o": oid}).scalar_one()

            sid = purchase()

            def path(role, suffix=""):
                return f"/{role}/seller-orders/{sid}{suffix}"

            def transition(role, headers, status, expected=200, **extra):
                return call(
                    "PATCH", path(role, "/status"), expected, headers,
                    json={"status": status, **extra}
                )

            assert call("GET", path("customer"), 200, bh)["status"] == "paid"
            call("GET", path("seller"), 404, oh)
            call("GET", path("admin"), 200, ah)
            call("GET", path("logistics"), 404, lh)

            transition("customer", bh, "processing", 403)
            transition("seller", oh, "processing", 404)
            transition("seller", sh, "packed", 409)

            transition("seller", sh, "processing")
            transition("seller", sh, "packed")
            transition("customer", bh, "cancelled", 409)

            transition(
                "seller", sh, "shipped",
                carrier="Test Carrier",
                tracking_number="MH-" + key
            )

            shipment = call(
                "GET", path("customer", "/shipment"), 200, bh
            )
            assert shipment["tracking_number"] == "MH-" + key

            transition("logistics", lh, "delivered")
            transition("customer", bh, "completed")

            history = call(
                "GET", path("customer", "/history"), 200, bh
            )

            assert [h["new_status"] for h in history] == [
                "paid", "processing", "packed",
                "shipped", "delivered", "completed"
            ]

            sid = purchase()

            transition("customer", bh, "cancelled")
            transition("customer", bh, "cancelled")

            with db.connect() as c:
                refund = c.execute(text("""
                    SELECT count(*), sum(amount)
                    FROM refunds WHERE seller_order_id=:s
                """), {"s": sid}).one()

                assert refund[0] == 1
                assert refund[1] == Decimal("200")

                quantity = c.execute(text("""
                    SELECT quantity FROM inventory
                    WHERE variant_id=:v
                """), {"v": variant}).scalar_one()

                assert quantity == 8

                cancelled = c.execute(text("""
                    SELECT count(*) FROM order_status_history
                    WHERE seller_order_id=:s
                    AND new_status='cancelled'
                """), {"s": sid}).scalar_one()

                assert cancelled == 1

    finally:
        db.dispose()
