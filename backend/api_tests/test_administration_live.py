import secrets
from pathlib import Path

from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.main import create_app


def test_administration_live():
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

    with TestClient(app) as client:

        def register():
            email = f"admin-test-{secrets.token_hex(10)}@example.com"
            password = "Synthetic test password 123!"
            response = client.post(
                "/api/v1/auth/register",
                json={
                    "email": email,
                    "password": password,
                    "full_name": "Administration Test"
                }
            )
            assert response.status_code == 201, response.text
            return response.json()["user_id"], email, password

        def login(email, password):
            response = client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": password}
            )
            assert response.status_code == 200, response.text
            return response.json()

        def header(tokens):
            return {"Authorization": "Bearer " + tokens["access_token"]}

        aid, ae, ap = register()
        uid, ue, up = register()

        with owner.begin() as c:
            c.execute(text("""
                INSERT INTO user_roles(user_id, role_id)
                SELECT :uid, role_id FROM roles
                WHERE role_name='admin'
            """), {"uid": aid})

        at = login(ae, ap)
        ut = login(ue, up)

        ah = header(at)
        uh = header(ut)

        base = "/api/v1/admin/users"
        target = f"{base}/{uid}"

        assert client.get(base).status_code == 401
        print("PASS: Guest access rejected")

        assert client.get(base, headers=uh).status_code == 403
        print("PASS: Customer access rejected")

        r = client.get(base, headers=ah, params={"search": ue})
        assert r.status_code == 200, r.text
        assert any(x["user_id"] == uid for x in r.json()["items"])
        print("PASS: Administrator user search")

        r = client.get(target, headers=ah)
        assert r.status_code == 200, r.text
        assert r.json()["user_id"] == uid
        assert "password_hash" not in r.json()
        assert "token_hash" not in r.json()
        print("PASS: Safe account details")

        r = client.post(
            target + "/roles",
            headers=ah,
            json={"role": "seller", "reason": "Live test"}
        )
        assert r.status_code == 200, r.text
        assert "seller" in client.get(
            "/api/v1/auth/me", headers=uh
        ).json()["roles"]
        print("PASS: Role assignment")

        r = client.request(
            "DELETE",
            target + "/roles/seller",
            headers=ah,
            json={"reason": "Live test"}
        )
        assert r.status_code == 200, r.text
        assert "seller" not in client.get(
            "/api/v1/auth/me", headers=uh
        ).json()["roles"]
        print("PASS: Role revocation")

        r = client.patch(
            f"{base}/{aid}/status",
            headers=ah,
            json={"status": "suspended", "reason": "Live test"}
        )
        assert r.status_code == 409, r.text
        print("PASS: Self-suspension rejected")

        r = client.request(
            "DELETE",
            f"{base}/{aid}/roles/admin",
            headers=ah,
            json={"reason": "Live test"}
        )
        assert r.status_code == 409, r.text
        print("PASS: Self-demotion rejected")

        assert client.get(
            "/api/v1/auth/me", headers=uh
        ).status_code == 200

        r = client.patch(
            target + "/status",
            headers=ah,
            json={"status": "suspended", "reason": "Live test"}
        )
        assert r.status_code == 200, r.text
        print("PASS: Account suspension")

        assert client.get(
            "/api/v1/auth/me", headers=uh
        ).status_code == 401
        print("PASS: Access token invalidated")

        assert client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": ut["refresh_token"]}
        ).status_code == 401
        print("PASS: Refresh token invalidated")

        r = client.patch(
            target + "/status",
            headers=ah,
            json={"status": "active", "reason": "Live test"}
        )
        assert r.status_code == 200, r.text
        print("PASS: Account reactivation")

        assert client.get(
            "/api/v1/auth/me", headers=uh
        ).status_code == 401
        print("PASS: Old session remains invalid")

        new_tokens = login(ue, up)
        assert client.get(
            "/api/v1/auth/me", headers=header(new_tokens)
        ).status_code == 200
        print("PASS: Fresh login after reactivation")

        with owner.connect() as c:
            count = c.execute(text("""
                SELECT COUNT(*) FROM audit_logs
                WHERE actor_id=:aid
                  AND entity_type='user'
                  AND entity_id=:uid
                  AND new_values->>'reason'='Live test'
            """), {"aid": aid, "uid": str(uid)}).scalar_one()

            assert count == 4, count

        print("PASS: Four administrative audit records")

    owner.dispose()
