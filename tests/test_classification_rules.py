from app.services.classifier import classify_product


def test_classifier_prioritizes_user_and_more_specific_rules():
    rules = [
        ("cafe", "Mercearia"),
        ("racao", "Pet"),
        ("cafe especial", "Gourmet"),
    ]
    assert classify_product("Café Torrado 500g", user_rules=rules) == "Mercearia"
    assert classify_product("Café Especial Moído", user_rules=rules) == "Gourmet"
    assert classify_product("Ração Golden 15kg", user_rules=rules) == "Pet"
    assert classify_product("Leite Integral 1L", user_rules=rules) == "Laticínios"


async def test_classification_rules_crud_and_purchase_usage(client, auth_headers):
    initial = await client.get("/classification-rules", headers=auth_headers)
    assert initial.status_code == 200
    assert initial.json()["custom"] == []
    assert "Mercearia" in initial.json()["defaults"]

    created = await client.post(
        "/classification-rules",
        json={"keyword": "Ração", "category": "Pet"},
        headers=auth_headers,
    )
    assert created.status_code == 201
    rule_id = created.json()["id"]
    assert created.json()["keyword"] == "racao"

    assert (
        await client.post(
            "/classification-rules",
            json={"keyword": "racao", "category": "Pet"},
            headers=auth_headers,
        )
    ).status_code == 409

    receipt = await client.post(
        "/receipts",
        json={
            "store": "Petz",
            "purchase_date": "2026-12-09",
            "items": [{"product_name": "Ração Premium 10kg", "quantity": 1, "unit_price": 150.0}],
        },
        headers=auth_headers,
    )
    assert receipt.status_code == 201
    assert receipt.json()["items"][0]["category"] == "Pet"

    other_user = {"email": "outro@teste.com", "password": "password-other-123"}
    await client.post("/auth/register", json=other_user)
    other_token = (await client.post("/auth/login", json=other_user)).json()["access_token"]
    other_headers = {"Authorization": f"Bearer {other_token}"}
    assert (await client.get("/classification-rules", headers=other_headers)).json()["custom"] == []

    assert (
        await client.delete(f"/classification-rules/{rule_id}", headers=auth_headers)
    ).status_code == 204
    assert (
        await client.delete(f"/classification-rules/{rule_id}", headers=auth_headers)
    ).status_code == 404
