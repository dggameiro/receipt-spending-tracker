def test_health_check(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_create_receipt_and_classify_spending(client, auth_headers):
    payload = {
        "store": "Supermercado Alfa",
        "cnpj": "11.111.111/0001-11",
        "purchase_date": "2026-12-01",
        "access_key": "CHAVE-001",
        "source": "receipt",
        "items": [
            {"product_name": "Arroz Tipo 1", "quantity": 2, "unit_price": 25.0},
            {"product_name": "Detergente Neutro", "quantity": 3, "unit_price": 3.0},
        ],
    }

    resp = client.post("/receipts", json=payload, headers=auth_headers)
    assert resp.status_code == 201
    data = resp.json()
    assert data["store"] == "Supermercado Alfa"
    assert data["total"] == 59.0
    assert data["items"][0]["category"] == "Mercearia"
    assert data["items"][1]["category"] == "Limpeza"

    # Duplicate access_key for the same user -> 409
    dup = client.post("/receipts", json=payload, headers=auth_headers)
    assert dup.status_code == 409


def test_import_receipt_text_and_validation_errors(client, auth_headers):
    text = """
    MERCADO: Mercado Beta
    DATA: 2026-12-05
    ITENS:
    Leite Integral | 4 | 5.00
    Pão Francês | 2 | 4.50
    """
    resp = client.post(
        "/receipts/import-text",
        json={"text": text, "source": "cpf"},
        headers=auth_headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["source"] == "cpf"
    assert data["total"] == 29.0
    assert [i["category"] for i in data["items"]] == ["Laticínios", "Padaria"]

    invalid = client.post(
        "/receipts/import-text",
        json={"text": "unstructured text"},
        headers=auth_headers,
    )
    assert invalid.status_code == 422

    too_large = client.post(
        "/receipts/import-text",
        json={"text": "a" * 20001},
        headers=auth_headers,
    )
    assert too_large.status_code == 422


def test_spending_summary_and_price_comparison(client, auth_headers):
    client.post(
        "/receipts",
        json={
            "store": "Mercado Caro",
            "purchase_date": "2026-12-01",
            "items": [
                {"product_name": "Arroz Tipo 1", "quantity": 1, "unit_price": 30.0},
                {"product_name": "Leite Integral", "quantity": 2, "unit_price": 6.0},
            ],
        },
        headers=auth_headers,
    )
    client.post(
        "/receipts",
        json={
            "store": "Mercado Barato",
            "purchase_date": "2026-12-08",
            "items": [
                {"product_name": "Arroz Tipo 1", "quantity": 1, "unit_price": 22.0},
            ],
        },
        headers=auth_headers,
    )

    summary = client.get("/spending/summary", headers=auth_headers).json()
    assert summary["grand_total"] == 64.0
    assert summary["by_category"][0]["category"] == "Mercearia"
    assert summary["by_category"][0]["total_spent"] == 52.0
    assert len(summary["by_store"]) == 2

    comparison = client.get(
        "/products/comparison", params={"name": "Arroz"}, headers=auth_headers
    ).json()
    assert comparison["cheapest_store"] == "Mercado Barato"
    assert comparison["results"][0]["avg_price"] == 22.0
    assert comparison["results"][1]["avg_price"] == 30.0


def test_get_and_delete_purchase(client, auth_headers):
    created = client.post(
        "/receipts",
        json={
            "store": "Mercado Teste",
            "purchase_date": "2026-12-09",
            "items": [{"product_name": "Café", "quantity": 1, "unit_price": 15.0}],
        },
        headers=auth_headers,
    ).json()
    purchase_id = created["id"]

    assert client.get(f"/purchases/{purchase_id}", headers=auth_headers).status_code == 200
    assert client.delete(f"/purchases/{purchase_id}", headers=auth_headers).status_code == 204
    assert client.get(f"/purchases/{purchase_id}", headers=auth_headers).status_code == 404
    assert client.delete(f"/purchases/{purchase_id}", headers=auth_headers).status_code == 404
