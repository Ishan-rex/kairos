from tests.conftest import register_and_get_headers


def test_register_login_and_me(client):
    headers = register_and_get_headers(client, "alice@example.com", "Alice")

    me_resp = client.get("/api/auth/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "alice@example.com"

    dup_resp = client.post(
        "/api/auth/register",
        json={"name": "Alice", "email": "alice@example.com", "password": "strongpassword123"},
    )
    assert dup_resp.status_code == 409

    bad_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401

    ok_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "strongpassword123"},
    )
    assert ok_login.status_code == 200
    assert "access_token" in ok_login.json()


def test_demo_account_seeds_once_and_exposes_showcase_data(client):
    r1 = client.post("/api/auth/demo")
    assert r1.status_code == 200
    token = r1.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert len(client.get("/api/notes", headers=headers).json()) >= 3
    assert len(client.get("/api/calendar", headers=headers).json()) >= 2
    assert len(client.get("/api/artifacts", headers=headers).json()) >= 3

    summary = client.get("/api/analytics/summary", headers=headers).json()
    assert summary["validation_errors_caught"] >= 1
    assert summary["cache_hits"] >= 1

    # Second call should be idempotent (no duplicate seeded notes)
    notes_before = len(client.get("/api/notes", headers=headers).json())
    client.post("/api/auth/demo")
    notes_after = len(client.get("/api/notes", headers=headers).json())
    assert notes_before == notes_after


def test_protected_routes_require_jwt(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/notes").status_code == 401
    assert client.get("/api/calendar").status_code == 401
    assert client.get("/api/artifacts").status_code == 401
    assert client.get("/api/approvals").status_code == 401
    assert client.get("/api/analytics/summary").status_code == 401
    assert client.get("/api/conversations").status_code == 401
    assert client.get("/api/tool-logs").status_code == 401
