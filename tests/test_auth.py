import pytest

from app.services.auth_service import (
    create_access_token,
    decode_token,
    hash_password,
    verify_password,
)


def test_password_hashing_and_verification():
    hashed = hash_password("my-secret-123")
    assert hashed != "my-secret-123"
    assert verify_password("my-secret-123", hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_jwt_valid_tampered_and_expired():
    token = create_access_token(user_id=42, email="user@teste.com", expires_in_seconds=60)
    payload = decode_token(token)
    assert payload["sub"] == "42"
    assert payload["email"] == "user@teste.com"

    with pytest.raises(ValueError, match="signature"):
        decode_token(token + "x")

    expired = create_access_token(user_id=42, email="user@teste.com", expires_in_seconds=-1)
    with pytest.raises(ValueError, match="expired"):
        decode_token(expired)


async def test_auth_endpoints_and_user_isolation(client):
    assert (await client.get("/purchases")).status_code == 401

    user_a = {"email": "alice@teste.com", "password": "password-alice"}
    user_b = {"email": "bob@teste.com", "password": "password-bob"}

    assert (await client.post("/auth/register", json=user_a)).status_code == 201
    assert (await client.post("/auth/register", json=user_a)).status_code == 409
    assert (
        await client.post(
            "/auth/register", json={"email": "invalid-no-at", "password": "password-123"}
        )
    ).status_code == 422
    assert (await client.post("/auth/register", json=user_b)).status_code == 201

    assert (
        await client.post(
            "/auth/login", json={"email": "alice@teste.com", "password": "wrong-password"}
        )
    ).status_code == 401

    token_a = (await client.post("/auth/login", json=user_a)).json()["access_token"]
    token_b = (await client.post("/auth/login", json=user_b)).json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    created = await client.post(
        "/receipts",
        json={
            "store": "Mercado Alice",
            "purchase_date": "2026-12-09",
            "items": [{"product_name": "Arroz", "quantity": 1, "unit_price": 20.0}],
        },
        headers=headers_a,
    )
    assert created.status_code == 201
    purchase_id = created.json()["id"]

    assert (await client.get("/purchases", headers=headers_b)).json() == []
    assert (await client.get(f"/purchases/{purchase_id}", headers=headers_b)).status_code == 404
    assert (await client.delete(f"/purchases/{purchase_id}", headers=headers_b)).status_code == 404


async def test_change_password(client, auth_headers):
    assert (
        await client.post(
            "/auth/change-password",
            json={"current_password": "senha-segura-123", "new_password": "new-password-456"},
        )
    ).status_code == 401

    assert (
        await client.post(
            "/auth/change-password",
            json={"current_password": "wrong", "new_password": "new-password-456"},
            headers=auth_headers,
        )
    ).status_code == 401

    assert (
        await client.post(
            "/auth/change-password",
            json={"current_password": "senha-segura-123", "new_password": "senha-segura-123"},
            headers=auth_headers,
        )
    ).status_code == 400

    resp = await client.post(
        "/auth/change-password",
        json={"current_password": "senha-segura-123", "new_password": "new-password-456"},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    assert (
        await client.post(
            "/auth/login",
            json={"email": "usuario@teste.com", "password": "senha-segura-123"},
        )
    ).status_code == 401
    assert (
        await client.post(
            "/auth/login",
            json={"email": "usuario@teste.com", "password": "new-password-456"},
        )
    ).status_code == 200


async def test_auth_rate_limiting(client):
    for i in range(5):
        resp = await client.post(
            "/auth/register",
            json={"email": f"rate{i}@teste.com", "password": "password-123"},
        )
        assert resp.status_code == 201

    blocked = await client.post(
        "/auth/register",
        json={"email": "rate5@teste.com", "password": "password-123"},
    )
    assert blocked.status_code == 429


async def test_get_and_delete_me(client, auth_headers):
    me = await client.get("/auth/me", headers=auth_headers)
    assert me.status_code == 200
    assert me.json()["email"] == "usuario@teste.com"

    # Cria compra vinculada
    await client.post(
        "/receipts",
        json={
            "store": "Mercado Me",
            "purchase_date": "2026-12-10",
            "items": [{"product_name": "Arroz", "quantity": 1, "unit_price": 20.0}],
        },
        headers=auth_headers,
    )

    assert (await client.delete("/auth/me", headers=auth_headers)).status_code == 204
    # Token antigo não funciona mais após exclusão
    assert (await client.get("/auth/me", headers=auth_headers)).status_code == 401
